"""Data-provider plugin interface + reference plugins (6.1).

A provider implements the :class:`DataProvider` contract (or any object with
the same attributes/methods):

* ``name`` -- unique string identifier
* ``priority`` -- integer; lower numbers are tried first
* ``capabilities()`` -- dict of boolean feature flags (``daily``, ``history``,
  ``quote``, ``intraday``, ``eod`` are the conventional keys)
* ``fetch_daily(symbol_currency, period="2y")`` -- ``{symbol: [OHLCV rows]}``
* ``fetch_history(symbol, days=30, currency=None)`` -- list of OHLCV rows,
  oldest first, at most ``days`` rows
* ``fetch_quote(symbol, currency=None)`` -- ``{"symbol", "price", "provider"}``

Each OHLCV row is ``{"date": "YYYY-MM-DD", "open": float, "high": float,
"low": float, "close": float, "volume": int}``.

Third-party plugins are discovered from:

* the ``stock_tracker.providers`` entry-point group, and
* the ``STOCK_PROVIDER_PLUGINS`` env var (comma-separated module or
  ``module:attribute`` specs).

A plugin entry may be a provider instance/class, a zero-arg factory returning
one, a module exposing ``register(registry)``, or a module exposing
``PROVIDERS``/``PROVIDER``.  Every plugin is loaded inside its own try/except:
a broken plugin is logged and skipped and can never prevent startup.
"""

from __future__ import annotations

import importlib
import logging
import os
import types
from abc import ABC, abstractmethod
from importlib import metadata
from typing import Any, Protocol, runtime_checkable

LOG = logging.getLogger("providers")
ENTRY_POINT_GROUP = "stock_tracker.providers"
ENV_PLUGIN_MODULES = "STOCK_PROVIDER_PLUGINS"
CAPABILITY_KEYS = ("daily", "history", "quote")


class ProviderError(RuntimeError):
    """Raised when a provider cannot satisfy a request."""


@runtime_checkable
class ProviderProtocol(Protocol):
    """Structural protocol every data-provider plugin must satisfy."""

    name: str
    priority: int

    def capabilities(self) -> dict[str, bool]: ...

    def fetch_daily(self, symbol_currency: dict[str, str],
                    period: str = "2y") -> dict[str, list[dict[str, Any]]]: ...

    def fetch_history(self, symbol: str, days: int = 30,
                      currency: str | None = None) -> list[dict[str, Any]]: ...

    def fetch_quote(self, symbol: str,
                    currency: str | None = None) -> dict[str, Any]: ...


class DataProvider(ABC):
    """Base class implementing the provider contract."""

    name = "base"
    priority = 100

    @abstractmethod
    def capabilities(self) -> dict[str, bool]:
        raise NotImplementedError

    @abstractmethod
    def fetch_daily(self, symbol_currency, period="2y"):
        raise NotImplementedError

    @abstractmethod
    def fetch_history(self, symbol, days=30, currency=None):
        raise NotImplementedError

    @abstractmethod
    def fetch_quote(self, symbol, currency=None):
        raise NotImplementedError


def _normalize_row(row):
    close = float(row["close"])
    return {
        "date": str(row.get("date") or ""),
        "open": float(row.get("open") if row.get("open") is not None else close),
        "high": float(row.get("high") if row.get("high") is not None else close),
        "low": float(row.get("low") if row.get("low") is not None else close),
        "close": close,
        "volume": int(row.get("volume") or 0),
    }


def _normalize_rows(rows):
    out = []
    for row in rows or []:
        try:
            out.append(_normalize_row(row))
        except (KeyError, TypeError, ValueError):
            continue
    out.sort(key=lambda r: r["date"])
    return out


def _period_for_days(days):
    days = max(1, int(days or 1))
    if days <= 5:
        return "5d"
    if days <= 30:
        return "1mo"
    if days <= 90:
        return "3mo"
    if days <= 180:
        return "6mo"
    if days <= 365:
        return "1y"
    return "2y"


class UpstoxProvider(DataProvider):
    """Reference plugin wrapping realdata's Upstox API fetch."""

    name = "upstox"
    priority = 10

    def __init__(self, daily_fetcher=None):
        # daily_fetcher is injectable for tests; default reuses realdata.
        self._daily_fetcher = daily_fetcher

    def capabilities(self):
        return {"daily": True, "history": True, "quote": True,
                "intraday": True, "eod": False}

    def _fetch_daily_call(self, symbol_currency, period):
        fetcher = self._daily_fetcher
        if fetcher is None:
            from backend import realdata

            fetcher = realdata.fetch_all_daily
        sc = {str(s).upper(): c for s, c in symbol_currency.items()}
        try:
            data = fetcher(sc, period=period) or {}
        except TypeError:
            try:
                data = fetcher(sc) or {}
            except Exception as exc:  # network/provider failure -> empty result
                raise ProviderError(str(exc)) from exc
        except Exception as exc:
            raise ProviderError(str(exc)) from exc
        return {str(s).upper(): _normalize_rows(rows)
                for s, rows in (data or {}).items() if rows}

    def fetch_daily(self, symbol_currency, period="2y"):
        return self._fetch_daily_call(symbol_currency, period)

    def fetch_history(self, symbol, days=30, currency=None):
        symbol = str(symbol).upper()
        try:
            data = self._fetch_daily_call(
                {symbol: currency or "INR"}, _period_for_days(days))
        except ProviderError:
            return []
        rows = data.get(symbol, [])
        return rows[-int(days):] if days else rows

    def fetch_quote(self, symbol, currency=None):
        symbol = str(symbol).upper()
        try:
            rows = self.fetch_history(symbol, days=5, currency=currency)
        except ProviderError as exc:
            raise ProviderError(str(exc)) from exc
        if not rows:
            raise ProviderError(f"no quote available for {symbol}")
        last = rows[-1]
        return {"symbol": symbol, "price": float(last["close"]),
                "provider": self.name, "as_of": last["date"],
                "currency": currency}


def validate_provider(provider):
    """Raise ProviderError unless ``provider`` satisfies the contract."""
    name = getattr(provider, "name", None)
    if not isinstance(name, str) or not name.strip():
        raise ProviderError("provider must have a non-empty string name")
    for method in ("fetch_daily", "fetch_history", "fetch_quote",
                   "capabilities"):
        if not callable(getattr(provider, method, None)):
            raise ProviderError(
                f"provider {name!r} is missing callable {method}()")
    try:
        float(getattr(provider, "priority", 100))
    except (TypeError, ValueError) as exc:
        raise ProviderError(
            f"provider {name!r} has non-numeric priority") from exc
    caps = provider.capabilities()
    if not isinstance(caps, dict):
        raise ProviderError(
            f"provider {name!r} capabilities() must return a dict")
    return True


class ProviderRegistry:
    """Ordered registry of provider plugins with isolated loading."""

    def __init__(self, logger=None):
        self._providers = {}
        self.errors = []
        self.log = logger or LOG

    def register(self, provider, name=None):
        if isinstance(provider, type):
            provider = provider()
        elif callable(provider) and not hasattr(provider, "fetch_daily"):
            provider = provider()
        validate_provider(provider)
        key = name or provider.name
        self._providers[key] = provider
        return provider

    def register_safe(self, target, source="plugin"):
        ok = True
        try:
            if isinstance(target, str):
                target = _resolve_spec(target)
        except Exception as exc:  # one bad plugin must never break startup
            msg = (f"provider plugin {source} skipped: "
                   f"{type(exc).__name__}: {exc}")
            self.log.warning(msg)
            self.errors.append(msg)
            return False
        items = target if isinstance(target, (list, tuple)) else [target]
        for item in items:
            try:
                self.register(item)
            except Exception as exc:  # isolate each provider entry
                label = getattr(item, "name", None) or getattr(
                    item, "__name__", type(item).__name__)
                msg = (f"provider plugin {source} ({label}) skipped: "
                       f"{type(exc).__name__}: {exc}")
                self.log.warning(msg)
                self.errors.append(msg)
                ok = False
        return ok

    def _load_module(self, module):
        handled = False
        reg = getattr(module, "register", None)
        if callable(reg):
            handled = True
            try:
                reg(self)
            except Exception as exc:
                msg = (f"provider plugin {module.__name__} register() failed: "
                       f"{type(exc).__name__}: {exc}")
                self.log.warning(msg)
                self.errors.append(msg)
        for attr in ("PROVIDERS", "PROVIDER"):
            if hasattr(module, attr):
                handled = True
                self.register_safe(getattr(module, attr),
                                   source=f"{module.__name__}.{attr}")
        if not handled:
            found = [
                obj for obj in vars(module).values()
                if isinstance(obj, type) and issubclass(obj, DataProvider)
                and obj is not DataProvider
            ]
            if not found:
                msg = (f"provider plugin {module.__name__} skipped: "
                       "no provider entry found")
                self.log.warning(msg)
                self.errors.append(msg)
                return
            for cls in found:
                self.register_safe(cls, source=f"{module.__name__}.{cls.__name__}")

    def discover(self, entry_points=True, extra_modules=None):
        """Discover plugins; failures are logged, skipped, and recorded."""
        specs = []
        env = os.environ.get(ENV_PLUGIN_MODULES, "")
        specs.extend(s.strip() for s in env.split(",") if s.strip())
        specs.extend(extra_modules or [])
        for spec in specs:
            try:
                resolved = _resolve_spec(spec)
                if isinstance(resolved, types.ModuleType):
                    self._load_module(resolved)
                else:
                    self.register_safe(resolved, source=spec)
            except Exception as exc:
                msg = (f"provider plugin {spec} skipped: "
                       f"{type(exc).__name__}: {exc}")
                self.log.warning(msg)
                self.errors.append(msg)
        if entry_points:
            try:
                eps = metadata.entry_points(group=ENTRY_POINT_GROUP)
            except TypeError:  # older importlib.metadata API
                eps = metadata.entry_points().get(ENTRY_POINT_GROUP, [])
            except Exception as exc:
                msg = f"provider entry-point discovery skipped: {exc}"
                self.log.warning(msg)
                self.errors.append(msg)
                eps = []
            for ep in eps:
                try:
                    target = ep.load()
                except Exception as exc:
                    msg = (f"provider plugin {getattr(ep, 'name', ep)} skipped: "
                           f"{type(exc).__name__}: {exc}")
                    self.log.warning(msg)
                    self.errors.append(msg)
                    continue
                if isinstance(target, types.ModuleType):
                    self._load_module(target)
                else:
                    self.register_safe(
                        target, source=getattr(ep, "name", str(ep)))
        return self

    def all(self):
        return sorted(self._providers.values(),
                      key=lambda p: (float(getattr(p, "priority", 100)),
                                     p.name))

    def names(self):
        return [p.name for p in self.all()]

    def get(self, name):
        return self._providers.get(name)

    def capable(self, capability):
        return [p for p in self.all()
                if (p.capabilities() or {}).get(capability)]

    def default(self, capability="daily"):
        found = self.capable(capability)
        return found[0] if found else None


def _resolve_spec(spec):
    """Resolve ``module`` or ``module:attribute`` to an object."""
    if not isinstance(spec, str):
        return spec
    mod_name, _, attr = spec.partition(":")
    module = importlib.import_module(mod_name.strip())
    if attr:
        return getattr(module, attr.strip())
    return module


_REGISTRY = None


def discover_providers(entry_points=True, extra_modules=None):
    """Fresh registry with built-in reference plugins + discovered plugins."""
    registry = ProviderRegistry()
    registry.register(UpstoxProvider())
    registry.discover(entry_points=entry_points, extra_modules=extra_modules)
    return registry


def get_registry(refresh=False):
    global _REGISTRY
    if _REGISTRY is None or refresh:
        _REGISTRY = discover_providers()
    return _REGISTRY


def reset_registry():
    global _REGISTRY
    _REGISTRY = None

