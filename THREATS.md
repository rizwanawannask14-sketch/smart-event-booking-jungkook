# THREATS.md - TrustVault Threat Model

## What We Protect
- User documents (private by default)
- User accounts (passwords hashed)
- Audit trail (cannot be edited/deleted)

## Threats + How We Stop Them

1. THREAT: Stranger opens document by guessing ID / typing URL
   STOP: Every request needs X-Token. Server checks: are you owner OR shared? If no, 403. Hiding button is not used as security.

2. THREAT: View-only user tries to download
   STOP: /download checks permission. Only owner or download permission can download. View user gets 403 + audit log download_denied.

3. THREAT: Owner revokes, but old link/token still works
   STOP: Revoke deletes share row from DB immediately. Next request finds no share, returns 403. No cached token for documents.

4. THREAT: Non-owner tries to share / revoke / delete someone else's doc
   STOP: share, revoke, delete, audit all check doc.owner == requester. If not, 403 + audit log.

5. THREAT: Someone edits/deletes audit log to hide theft
   STOP: Audit is append-only. No API to edit/delete audit. Each entry has hash = SHA256(prev_hash + actor + action + doc + time). /audit/verify recomputes chain. If one entry changed, hash breaks, tampered=true.

6. THREAT: Password stolen from DB
   STOP: Passwords stored as SHA256 hash, never plain text.

7. THREAT: No login, direct access
   STOP: All document endpoints return 401 if no valid token.

## What Is NOT Protected (Honest Limits)
- No HTTPS on local test (use HTTPS in production)
- No file encryption at rest, content stored in SQLite
- No rate limiting / brute force lockout yet
- Tokens never expire in this version

## Tests For G1-G5
- G1: No token -> 401. Wrong user -> 403.
- G2: Share -> download works. Revoke -> download 403 immediately.
- G3: Share view -> view 200, download 403. Share download -> both 200.
- G4: Non-owner share/revoke/delete -> 403.
- G5: Do actions -> /audit shows 1 entry each. /audit/verify -> tampered=false.