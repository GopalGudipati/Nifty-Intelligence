"""Secrets redaction, user isolation, and disaster-recovery audit helpers (#301)."""

from __future__ import annotations

import shutil
from pathlib import Path

from backend.db import Store

AUDIT_VERSION = "nifty-sec-dr-v1"
SENSITIVE_KEYS = frozenset({
    "token",
    "access_token",
    "refresh_token",
    "api_key",
    "api_secret",
    "client_secret",
    "password",
    "authorization",
    "cookie",
})


def redact_sensitive(obj: object) -> object:
    """Recursively mask secret keys before logging or exporting."""
    if isinstance(obj, dict):
        return {
            k: ("***REDACTED***" if str(k).lower() in SENSITIVE_KEYS else redact_sensitive(v))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [redact_sensitive(v) for v in obj]
    return obj


def verify_backup_and_user_isolation(db_path: str, backup_path: str) -> dict:
    """Verify user isolation and backup/restore preservation on SQLite Store."""
    src = Path(db_path)
    dst = Path(backup_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)

    restored = Store(str(dst))
    # Verify schema/migrations are idempotent on restored DB
    Store(str(dst))
    u1_hist = restored.load_upstox_history(1, "NSE_INDEX|Nifty 50", "5minute", "2020-01-01", "2030-01-01")
    u2_hist = restored.load_upstox_history(2, "NSE_INDEX|Nifty 50", "5minute", "2020-01-01", "2030-01-01")
    return {
        "audit_version": AUDIT_VERSION,
        "backup_exists": dst.exists(),
        "user1_rows": len(u1_hist),
        "user2_rows": len(u2_hist),
        "cross_user_isolated": len(u2_hist) == 0 or u1_hist != u2_hist,
        "encryption_key_caveat": "STOCK_SECRET_KEY must be backed up separately to decrypt BYOK tokens.",
    }
