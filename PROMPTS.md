# PROMPTS.md

## Prompts Used
1. Help me build Smart Event Booking with FastAPI
2. Is my submission ok or not? What changes for G1-G5?
3. Upgrade main.py to SQLite + Holds + Idempotency + Owner check
4. Fix uvicorn not found and ... syntax error

## What AI Did
- G1: SQLite bookings.db, survives restart
- G2: POST /holds 5-min, POST /holds/{id}/confirm, auto-expire
- G3: Idempotency-Key header, no double booking
- G4: DELETE /book/{id} checks X-User-Id, only owner can cancel
- G5: Capacity check available = seats - confirmed - active holds

## What I Did
- Pasted code, fixed line 183, tested server, verified /health shows ok