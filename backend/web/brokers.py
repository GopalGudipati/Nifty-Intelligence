"""BYOK broker credential, quote, and Upstox routes."""

import hmac
import os
import secrets
import threading
import time
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, g, jsonify, redirect, request, session, url_for

from backend.web.helpers import current_user_id


def create_brokers_blueprint(*, store, market, broker_fetcher, broker_creds,
                             broker_list, stop_stream, stream_states,
                             publish_event):
    """Build the broker API blueprint with app-owned storage and transports."""
    bp = Blueprint("brokers", __name__)

    def invalidate_previous_session(state):
        current = datetime.now(UTC).astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()
        if state.get("coverage_session") not in (None, current):
            state["coverage_by_interval"] = {}
            state["coverage_session"] = None
            state["reconcile_pending"] = True

    def _oauth_config():
        return (
            current_app.config.get("UPSTOX_CLIENT_ID") or os.environ.get("UPSTOX_CLIENT_ID"),
            current_app.config.get("UPSTOX_CLIENT_SECRET") or os.environ.get("UPSTOX_CLIENT_SECRET"),
            current_app.config.get("UPSTOX_REDIRECT_URI") or os.environ.get("UPSTOX_REDIRECT_URI")
            or url_for("brokers.api_upstox_callback", _external=True),
        )

    def _upstox_error(exc):
        from backend.brokerdata import BrokerAuthError, BrokerInputError

        status = 400 if isinstance(exc, BrokerInputError) else (
            401 if isinstance(exc, BrokerAuthError) else 502)
        return jsonify(error=str(exc)), status

    def _upstox_call_json(fn):
        from backend.brokerdata import BrokerError

        try:
            creds = broker_creds(current_user_id(), "upstox")
            return jsonify(**fn(creds))
        except BrokerError as exc:
            return _upstox_error(exc)
        except Exception:
            return jsonify(error="Upstox request failed"), 502

    @bp.get("/api/broker-credentials")
    def api_broker_credentials():
        return jsonify(broker_list(current_user_id()))

    @bp.put("/api/broker-credentials")
    def api_broker_credential_save():
        from backend.brokerdata import PROVIDERS, encrypt_secret

        data = request.get_json(silent=True) or {}
        provider = str(data.get("provider", "")).lower()
        if provider not in PROVIDERS:
            return jsonify(error="provider must be one of " + ", ".join(PROVIDERS)), 400
        sec_ids = data.get("security_ids")
        if sec_ids is not None and not isinstance(sec_ids, dict):
            return jsonify(error="security_ids must be an object map"), 400
        if provider == "upstox":
            if not isinstance(data.get("access_token"), str) or not data["access_token"].strip():
                return jsonify(error="Upstox access token is required"), 400
            stop_stream(current_user_id())
        row = store.save_broker_cred(
            current_user_id(), provider,
            encrypt_secret(data.get("api_key") or "", current_app.secret_key),
            encrypt_secret(data.get("access_token") or "", current_app.secret_key),
            client_id=str(data.get("client_id") or ""),
            extra={"security_ids": sec_ids or {}})
        return jsonify(provider=row["provider"], configured=True)

    @bp.delete("/api/broker-credentials/<provider>")
    def api_broker_credential_delete(provider):
        if provider.lower() == "upstox":
            stop_stream(current_user_id())
        store.delete_broker_cred(current_user_id(), provider.lower())
        return jsonify(provider=provider.lower(), removed=True)

    @bp.get("/api/broker-quote")
    def api_broker_quote():
        from backend.brokerdata import DEFAULT_TEST_SYMBOL, BrokerError, fetch_quote

        provider = (request.args.get("provider") or "").lower()
        symbol = (request.args.get("symbol") or "").upper()
        if not provider:
            configured = [r["provider"] for r in broker_list(current_user_id())
                          if r["configured"]]
            if not configured:
                return jsonify(configured=False)
            provider = configured[0]
        if not symbol:
            symbol = DEFAULT_TEST_SYMBOL.get(provider, "AAPL")
        if not market.has(symbol):
            return jsonify(error="Unknown symbol"), 404
        try:
            creds = broker_creds(current_user_id(), provider)
            fetcher = broker_fetcher or fetch_quote
            q = fetcher(provider, symbol, creds,
                        currency=market.get(symbol)["currency"])
        except BrokerError as exc:
            return jsonify(error=str(exc)), 502
        except Exception:
            return jsonify(error="Broker quote request failed"), 502
        return jsonify(configured=True, **q)

    @bp.post("/api/broker-credentials/test")
    def api_broker_credential_test():
        from backend.brokerdata import DEFAULT_TEST_SYMBOL, BrokerError, fetch_quote

        data = request.get_json(silent=True) or {}
        provider = str(data.get("provider", "")).lower()
        symbol = str(data.get("symbol", "")).upper() or DEFAULT_TEST_SYMBOL.get(provider, "AAPL")
        if not market.has(symbol):
            return jsonify(error="Unknown symbol"), 400
        try:
            creds = broker_creds(current_user_id(), provider)
            fetcher = broker_fetcher or fetch_quote
            q = fetcher(provider, symbol, creds,
                        currency=market.get(symbol)["currency"])
        except BrokerError as exc:
            return jsonify(error=str(exc)), 502
        except Exception:
            return jsonify(error="Broker quote request failed"), 502
        return jsonify(ok=True, **q)

    @bp.get("/api/brokers/upstox/connect")
    def api_upstox_connect():
        from backend.brokerdata import BrokerError, upstox_authorization_url

        client_id, client_secret, redirect_uri = _oauth_config()
        if not client_id or not client_secret:
            return jsonify(error="Upstox OAuth is not configured on the server"), 503
        if getattr(g, "api_key_id", None):
            return jsonify(error="Use a signed-in browser session for OAuth"), 400
        state = secrets.token_urlsafe(24)
        session["upstox_oauth_state"] = {"nonce": state, "uid": current_user_id(),
                                         "created": time.time(), "redirect_uri": redirect_uri}
        try:
            return jsonify(url=upstox_authorization_url(client_id, redirect_uri, state))
        except BrokerError as exc:
            return jsonify(error=str(exc)), 503

    @bp.get("/api/brokers/upstox/callback")
    def api_upstox_callback():
        from backend.brokerdata import BrokerError, encrypt_secret, exchange_upstox_code, upstox_token_expiry

        state = request.args.get("state")
        saved = session.pop("upstox_oauth_state", None)
        if (not isinstance(saved, dict) or not state
                or not hmac.compare_digest(state, saved["nonce"])
                or saved["uid"] != current_user_id()
                or not 0 <= time.time() - saved["created"] <= 600):
            return jsonify(error="invalid or expired OAuth state; reconnect in Settings"), 400
        if request.args.get("error") or not request.args.get("code"):
            return redirect("/settings?upstox=cancelled")
        client_id, client_secret, _ = _oauth_config()
        try:
            token = exchange_upstox_code(request.args["code"], client_id, client_secret,
                                         saved["redirect_uri"])
            stop_stream(current_user_id())
            store.save_broker_cred(current_user_id(), "upstox", "",
                                   encrypt_secret(token["access_token"], current_app.secret_key),
                                   extra={"expires_at": upstox_token_expiry()})
        except BrokerError:
            return redirect("/settings?upstox=failed")
        return redirect("/settings?upstox=connected")

    @bp.get("/api/brokers/upstox/status")
    def api_upstox_status():
        from backend.brokerdata import decrypt_secret

        row = store.broker_cred(current_user_id(), "upstox")
        expires = ((row or {}).get("extra") or {}).get("expires_at")
        expired = False
        if expires:
            try:
                from zoneinfo import ZoneInfo
                expired = datetime.fromisoformat(expires) <= datetime.now(ZoneInfo("Asia/Kolkata"))
            except (TypeError, ValueError):
                expires = None
        connected = bool(row and decrypt_secret(row.get("access_token_enc"), current_app.secret_key)
                         and not expired)
        client_id, client_secret, _ = _oauth_config()
        return jsonify(provider="upstox", connected=connected, configured=bool(row),
                       oauth_available=bool(client_id and client_secret), expired=expired,
                       updated_at=(row or {}).get("updated_at"), expires_at=expires)

    @bp.post("/api/brokers/upstox/disconnect")
    def api_upstox_disconnect():
        stop_stream(current_user_id())
        session.pop("upstox_oauth_state", None)
        store.delete_broker_cred(current_user_id(), "upstox")
        return jsonify(provider="upstox", connected=False)

    @bp.get("/api/brokers/upstox/profile")
    def api_upstox_profile():
        from backend.brokerdata import fetch_upstox_profile
        return _upstox_call_json(fetch_upstox_profile)

    @bp.get("/api/brokers/upstox/holdings")
    def api_upstox_holdings():
        from backend.brokerdata import fetch_upstox_holdings
        return _upstox_call_json(fetch_upstox_holdings)

    @bp.get("/api/brokers/upstox/positions")
    def api_upstox_positions():
        from backend.brokerdata import fetch_upstox_positions
        return _upstox_call_json(fetch_upstox_positions)

    @bp.get("/api/brokers/upstox/orders")
    def api_upstox_orders():
        from backend.brokerdata import fetch_upstox_orders
        return _upstox_call_json(fetch_upstox_orders)

    @bp.post("/api/brokers/upstox/derivatives/snapshot")
    def api_upstox_derivatives_capture():
        from backend.brokerdata import BrokerAuthError, BrokerError, BrokerInputError
        from backend.nifty_derivatives import capture_derivatives

        data = request.get_json(silent=True)
        if (not isinstance(data, dict) or set(data) - {"expiry", "futures_expiry"}
                or not isinstance(data.get("expiry"), str)
                or ("futures_expiry" in data and not isinstance(data["futures_expiry"], str))):
            return jsonify(error="expiry and optional futures_expiry are required as date strings"), 400
        uid = current_user_id()
        try:
            return jsonify(capture_derivatives(store, uid, broker_creds(uid, "upstox"),
                                               expiry=data["expiry"], futures_expiry=data.get("futures_expiry")))
        except BrokerAuthError:
            return jsonify(error="Upstox reconnect required"), 401
        except BrokerInputError:
            return jsonify(error="Invalid Upstox expiry or input"), 400
        except BrokerError as exc:
            return jsonify(error="Upstox derivative capture failed"), 429 if "rate limit" in str(exc).lower() else 502
        except Exception:
            return jsonify(error="Upstox derivative capture failed"), 502

    @bp.get("/api/brokers/upstox/derivatives/snapshot")
    def api_upstox_derivatives_read():
        from backend.brokerdata import BrokerInputError
        from backend.nifty_derivatives import read_derivatives

        if set(request.args) != {"expiry", "origin"} or any(len(request.args.getlist(key)) != 1 for key in request.args):
            return jsonify(error="expiry and timezone-aware origin are required"), 400
        try:
            return jsonify(read_derivatives(store, current_user_id(), request.args["expiry"], request.args["origin"]))
        except BrokerInputError:
            return jsonify(error="Invalid Upstox expiry or origin"), 400
        except Exception:
            return jsonify(error="Upstox derivative read failed"), 502

    @bp.get("/api/brokers/upstox/candles")
    def api_upstox_candles():
        from backend.brokerdata import fetch_upstox_candles, resolve_upstox_key

        instrument = request.args.get("instrument_key") or request.args.get("symbol")
        if not instrument:
            return jsonify(error="instrument_key or symbol is required"), 400

        def candles(creds):
            from backend.nifty_candles import normalize_upstox_candles, validate_normalized_interval

            interval = request.args.get("interval", "1minute")
            intraday = request.args.get("intraday") == "1"
            normalized = request.args.get("normalized") == "1"
            if normalized:
                validate_normalized_interval(interval, intraday=intraday)
            key = resolve_upstox_key(instrument, creds)
            payload = fetch_upstox_candles(
                key, interval=interval,
                to_date=request.args.get("to"), from_date=request.args.get("from"),
                access_token=creds["access_token"], intraday=intraday)
            if normalized:
                return normalize_upstox_candles(payload, key, interval, intraday=intraday)
            return payload

        return _upstox_call_json(candles)

    @bp.post("/api/brokers/upstox/candles/backfill")
    def api_upstox_history_backfill():
        from backend.brokerdata import BrokerError, BrokerInputError
        from backend.upstox_history import backfill_history

        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="JSON object required"), 400
        interval = data.get("interval")
        if not isinstance(interval, str):
            return _upstox_error(BrokerInputError("upstox: interval is required"))
        uid = current_user_id()
        try:
            creds = broker_creds(uid, "upstox")
            result = backfill_history(
                store, uid, creds, data.get("instrument_keys"), interval,
                data.get("from"), data.get("to"), data.get("offset", 0))
            return jsonify(result), result["http_status"]
        except BrokerError as exc:
            return _upstox_error(exc)
        except Exception:
            return jsonify(error="Upstox history backfill failed"), 502

    @bp.get("/api/brokers/upstox/candles/cache")
    def api_upstox_history_cache():
        from backend.brokerdata import BrokerError
        from backend.upstox_history import read_history

        try:
            result = read_history(
                store, current_user_id(), request.args.get("instrument_key"),
                request.args.get("interval", ""), request.args.get("from"), request.args.get("to"))
            return jsonify(result)
        except BrokerError as exc:
            return _upstox_error(exc)

    @bp.post("/api/brokers/upstox/stream")
    def api_upstox_stream_start():
        from backend.brokerdata import BrokerError, UpstoxStream, resolve_upstox_key

        data = request.get_json(silent=True) or {}
        symbols = data.get("symbols") or []
        if not isinstance(symbols, list) or not symbols or len(symbols) > 100:
            return jsonify(error="symbols must be a non-empty list of at most 100 items"), 400
        if any(not isinstance(x, str) or not x.strip() for x in symbols):
            return jsonify(error="symbols must contain non-empty strings"), 400
        uid = current_user_id()
        try:
            creds = broker_creds(uid, "upstox")
            keys = list(dict.fromkeys(resolve_upstox_key(x, creds) for x in symbols))
            stop_stream(uid)
            from backend.upstox_live import BoundedReconnectController, LiveObservations, reconnect_http_status

            live = LiveObservations(keys)
            max_retries = max(0, min(10, int(os.environ.get("STOCK_FEED_MAX_RETRIES", "10"))))
            reconnect = BoundedReconnectController(max_attempts=max_retries)
            retry_generation = reconnect.start_generation()
            row = store.broker_cred(uid, "upstox")
            expires = ((row or {}).get("extra") or {}).get("expires_at")
            try:
                expiry_ts = datetime.fromisoformat(expires) if expires is not None else None
            except (TypeError, ValueError):
                return jsonify(error="Upstox reconnect required"), 401
            if expiry_ts is not None and (expiry_ts.utcoffset() is None or expiry_ts <= datetime.now(UTC)):
                return jsonify(error="Upstox reconnect required"), 401

            def credentials_valid():
                return expiry_ts is None or datetime.now(UTC) < expiry_ts

            state: dict = {"symbols": keys, "connected": False, "running": True,
                     "last_message_at": None, "last_error": None, "latest": {},
                     "live": live, "generation": 0, "attempts": 0,
                     "backoff_s": 0.0, "reconnecting": False, "reconcile_pending": False,
                     "last_reconcile": None, "retry_status": None, "coverage_by_interval": {},
                     "coverage_session": None, "cancel_reconnect": reconnect.cancel}

            def active(generation):
                return (stream_states.get(uid) is state and state["running"]
                        and state["generation"] == generation)

            def invalidate():
                state["connected"] = False
                state["reconcile_pending"] = True
                state["coverage_by_interval"] = {}
                state["coverage_session"] = None
                state["generation"] = live.reset()

            def expire_stream():
                # The timer owns only its captured state; never close a replacement.
                if stream_states.get(uid) is not state or not state["running"]:
                    return
                state["running"] = False
                state["last_error"] = "Upstox reconnect required"
                reconnect.cancel("credential_expired")
                invalidate()
                try:
                    state["stream"].close()
                except Exception:
                    pass

            def make_stream():
                generation = live.reset()
                state["generation"] = generation

                def on_message(payload):
                    if not active(generation):
                        return
                    if not credentials_valid():
                        expire_stream()
                        return
                    received = datetime.now(UTC)
                    state["connected"] = True
                    state["reconnecting"] = False
                    state["last_error"] = None
                    state["last_message_at"] = received.isoformat()
                    state["latest"] = payload if isinstance(payload, dict) else {"raw": str(payload)}
                    live.ingest(payload, received=received, generation=generation)
                    if active(generation):
                        publish_event({"type": "upstox_quote", "provider": "upstox",
                                       "data": state["latest"]}, user_id=uid)

                def on_error(error):
                    if active(generation):
                        state["retry_status"] = reconnect_http_status(error)
                        state["last_error"] = "Upstox stream interrupted; reconnecting"
                        invalidate()

                def on_close(*_args):
                    if active(generation):
                        invalidate()

                return UpstoxStream(creds["access_token"], on_message, on_error, on_close)

            state["stream"] = make_stream()
            stream_states[uid] = state
            if expiry_ts is not None:
                timer = threading.Timer(max(0.0, (expiry_ts - datetime.now(UTC)).total_seconds()), expire_stream)
                timer.daemon = True
                state["expiry_timer"] = timer
                timer.start()

            def run_stream():
                attempts = 0
                while stream_states.get(uid) is state and state["running"]:
                    if not credentials_valid():
                        expire_stream()
                        break
                    state["retry_status"] = None
                    current_stream = state["stream"]
                    try:
                        current_stream.start(keys)
                    except Exception as exc:  # background provider boundary
                        state["retry_status"] = state["retry_status"] or reconnect_http_status(exc)
                        state["last_error"] = "Upstox stream interrupted; reconnecting"
                    finally:
                        # SDK connect is blocking. Treat even a silent return as
                        # termination; invalidate the old generation before retry.
                        if stream_states.get(uid) is state:
                            invalidate()
                        try:
                            current_stream.close()
                        except Exception:
                            pass
                    if stream_states.get(uid) is not state or not state["running"]:
                        break
                    attempts += 1
                    state["attempts"] = attempts
                    delay = reconnect.next_delay(
                        retry_generation, http_status=state["retry_status"],
                        jitter_seconds=secrets.randbelow(2001) / 1000,
                    )
                    if delay is None:
                        state["reconnecting"] = False
                        state["running"] = False
                        state["last_error"] = ("Upstox reconnect required" if state["retry_status"] in (401, 403)
                                               else "Upstox stream retry limit reached; reconnect manually")
                        break
                    state["backoff_s"] = round(delay, 3)
                    state["reconnecting"] = True
                    deadline = time.monotonic() + delay
                    while (stream_states.get(uid) is state and state["running"]
                           and time.monotonic() < deadline):
                        time.sleep(min(0.2, max(0.0, deadline - time.monotonic())))
                    if stream_states.get(uid) is state and state["running"]:
                        state["reconcile_pending"] = True
                        state["stream"] = make_stream()

            def run_and_cleanup():
                try:
                    run_stream()
                finally:
                    timer = state.get("expiry_timer")
                    if timer is not None:
                        timer.cancel()

            threading.Thread(target=run_and_cleanup, daemon=True).start()
            return jsonify(started=True, symbols=keys)
        except BrokerError as exc:
            return _upstox_error(exc)
        except Exception:
            return jsonify(error="Upstox stream could not start"), 502

    @bp.get("/api/brokers/upstox/stream")
    def api_upstox_stream_status():
        state = stream_states.get(current_user_id())
        if not state:
            return jsonify(running=False, connected=False, symbols=[], stale=True,
                           market_data_stale=True, observations={}, sampled_candles=[],
                           nifty_readiness={"data_valid": False, "classification": "NO_SIGNAL",
                                            "reason": "Upstox stream not running"})
        invalidate_previous_session(state)
        projected = state["live"].snapshot(now=datetime.now(UTC), connected=state["connected"])
        if state.get("reconcile_pending"):
            projected["market_data_stale"] = True
            projected["nifty_readiness"] = {
                "data_valid": False, "classification": "NO_SIGNAL",
                "reason": "Upstox reconnect coverage unverified",
            }
        return jsonify(running=state["running"], connected=state["connected"],
                       symbols=state["symbols"],
                       last_message_at=state["last_message_at"],
                       last_error=state["last_error"], latest=state["latest"],
                       stale=projected["market_data_stale"],
                       reconnecting=bool(state.get("reconnecting")),
                       reconcile_pending=bool(state.get("reconcile_pending")),
                       last_reconcile=state.get("last_reconcile"),
                       coverage_by_interval=state.get("coverage_by_interval", {}),
                       attempts=int(state.get("attempts") or 0),
                       backoff_s=float(state.get("backoff_s") or 0.0), **projected)

    @bp.post("/api/brokers/upstox/stream/reconcile")
    def api_upstox_stream_reconcile():
        from backend.brokerdata import BrokerAuthError, BrokerError
        from backend.upstox_live import reconcile_session, reconciliation_update
        from backend.upstox_readiness import fetch_nifty_session

        uid = current_user_id()
        state = stream_states.get(uid)
        if not state or not state["running"]:
            return jsonify(error="start the Upstox stream before reconciliation"), 409
        generation = state["generation"]
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not isinstance(data.get("interval"), str):
            return jsonify(error="interval and instrument_keys are required"), 400
        try:
            creds = broker_creds(uid, "upstox")
            snapshot = state["live"].snapshot(now=datetime.now(UTC), connected=state["connected"])
            # Only attempt a session verification for an otherwise valid
            # bounded reconciliation request; it cannot authorize live options.
            keys = data.get("instrument_keys")
            if (data["interval"] not in ("5minute", "15minute") or not isinstance(keys, list)
                    or not 1 <= len(keys) <= 3 or any(not isinstance(key, str) for key in keys)
                    or len(set(keys)) != len(keys)
                    or any(key not in state["symbols"] or not key.startswith(("NSE_INDEX|", "NSE_EQ|"))
                           for key in keys)):
                return jsonify(error="reconcile 1 to 3 distinct subscribed NSE index/equity keys"), 400
            verified_session = fetch_nifty_session(creds)
            result = reconcile_session(
                store, uid, creds, keys=keys, subscribed=state["symbols"],
                interval=data["interval"], samples=snapshot["sampled_candles"],
                verified_session=verified_session)
            if (stream_states.get(uid) is not state or state["generation"] != generation
                    or not state["running"]):
                return jsonify(error="stream changed during reconciliation; retry with current stream"), 409
            update = reconciliation_update(result, interval=data["interval"], now=datetime.now(UTC),
                                           previous=state.get("coverage_by_interval"),
                                           previous_session=state.get("coverage_session"))
            state.update(update)
            if result.get("http_status") in (401, 403):
                stop_stream(uid)
            return jsonify({**result, **update}), result["http_status"]
        except BrokerAuthError:
            if stream_states.get(uid) is state and state["generation"] == generation:
                stop_stream(uid)
            return jsonify(error="Upstox reconnect required"), 401
        except BrokerError as exc:
            if stream_states.get(uid) is state and state["generation"] == generation:
                state["reconcile_pending"] = True
                state["coverage_by_interval"] = {}
            status = 429 if "rate limit" in str(exc).lower() else 502
            return jsonify(error="Upstox reconciliation failed"), status
        except Exception:
            return jsonify(error="Upstox reconciliation failed"), 502

    @bp.post("/api/brokers/upstox/stream/readiness")
    def api_upstox_stream_readiness():
        from backend.brokerdata import BrokerAuthError, BrokerError, BrokerInputError, _upstox_date
        from backend.upstox_readiness import check_stream_readiness

        uid = current_user_id()
        state = stream_states.get(uid)
        if not state or not state["running"]:
            return jsonify(data_valid=False, classification="NO_SIGNAL", reason="Upstox stream not running")
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or set(data) - {"expiry"}:
            return jsonify(error="only optional expiry is accepted"), 400
        expiry = data.get("expiry")
        if expiry is not None and not isinstance(expiry, str):
            return jsonify(error="expiry must be a date string"), 400
        if expiry is not None:
            try:
                _upstox_date(expiry)
            except BrokerInputError:
                return jsonify(error="expiry must use YYYY-MM-DD"), 400
        invalidate_previous_session(state)
        if state.get("reconcile_pending"):
            return jsonify(data_valid=False, classification="NO_SIGNAL",
                           reason="Upstox reconnect coverage unverified")
        generation = state["generation"]

        def snapshot():
            invalidate_previous_session(state)
            if (stream_states.get(uid) is not state or state["generation"] != generation
                    or not state["running"] or state.get("reconcile_pending")):
                return {}
            result = state["live"].snapshot(now=datetime.now(UTC), connected=state["connected"])
            if stream_states.get(uid) is not state or state["generation"] != generation:
                return {}
            return result

        try:
            result = check_stream_readiness(broker_creds(uid, "upstox"), snapshot=snapshot, expiry=expiry)
            return jsonify(result)
        except BrokerAuthError:
            return jsonify(data_valid=False, classification="NO_SIGNAL",
                           reason="Upstox reconnect required"), 401
        except BrokerInputError:
            return jsonify(data_valid=False, classification="NO_SIGNAL", reason="invalid Upstox expiry"), 400
        except BrokerError as exc:
            status = 429 if "rate limit" in str(exc).lower() else 502
            return jsonify(data_valid=False, classification="NO_SIGNAL", reason="Upstox readiness check failed"), status
        except Exception:
            return jsonify(data_valid=False, classification="NO_SIGNAL", reason="Upstox readiness check failed"), 502

    @bp.delete("/api/brokers/upstox/stream")
    def api_upstox_stream_stop():
        stop_stream(current_user_id())
        return jsonify(stopped=True)

    return bp

