# NIFTY Secrets, User Isolation & Disaster-Recovery Audit (`#301`)

Related to #301.

## Summary
- Added `backend/nifty_security_audit.py` (`redact_sensitive`, `verify_backup_and_user_isolation`).
- **Encryption key recovery caveat:** `STOCK_SECRET_KEY` is required to decrypt stored BYOK/Upstox tokens after restoring a DB backup and must be stored in a separate secrets manager.
- **Backup access controls:** Store backups in `backups/` with owner-only permissions; never commit `.env`, `stock.db`, or `backups/`.
