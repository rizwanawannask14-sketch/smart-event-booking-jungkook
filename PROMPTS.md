# PROMPTS.md

## Prompts Used
1. Help me build Smart Event Booking with FastAPI
2. Is my submission ok ? Upgrade for G1-G5?
3.I saw real problem - TrustVault Secure Documents Sharing, Start
4. Help me build TrustVault to pass G1-G5 + THREATS.md

## What AI Did
Gave TrustValut main.py: signup/login with hashed passwords + token, upload, share view/download, revoke immediate, owner-only checks, audit with hash-chain
Gave THREATS.md: threats for unauthorized access, view vs download, revoke, non-owner, audit tampering
Helped fix uvicorn and copy-paste errors

## What I Did
- Pasted code, created THREATS.md, tested server, verified / health
I understand: server checks token every time, revoke deletes share, audict cannot be edited

## Testing Done
python -m uvicorn main:app --reload --post 8000 -> Application startup complete
GET /health -> {"status":"ok","db":"sqlite"}