from fastapi import FastAPI, HTTPException, Header, Request
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
import sqlite3, uuid, json, os
from datetime import datetime, timedelta

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DB = "bookings.db"

def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c

def init_db():
    c = db()
    c.execute("""CREATE TABLE IF NOT EXISTS events
        (id INTEGER PRIMARY KEY, name TEXT, date TEXT, time TEXT, venue TEXT, seats INTEGER)""")
    c.execute("""CREATE TABLE IF NOT EXISTS bookings
        (id TEXT PRIMARY KEY, event_id INTEGER, event_name TEXT, name TEXT, email TEXT,
         phone TEXT, tickets INTEGER, user_id TEXT, status TEXT, created_at TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS holds
        (id TEXT PRIMARY KEY, event_id INTEGER, tickets INTEGER, user_id TEXT,
         status TEXT, expires_at TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS idem
        (key TEXT PRIMARY KEY, response TEXT)""")
    # Seed events if empty
    if c.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0:
        seed = [
            (1, "Tech Conference 2026", "2026-02-15", "10:00 AM", "Hyderabad Convention Center", 100),
            (2, "Music Fest", "2026-03-01", "6:00 PM", "Guntur Grounds", 200),
            (3, "Startup Meetup", "2026-03-10", "5:00 PM", "Vijayawada Hall", 50),
        ]
        c.executemany("INSERT INTO events VALUES (?,?,?,?,?,?)", seed)
    c.commit(); c.close()

init_db()

EVENTS = [
    {"id": 1, "name": "Tech Conference 2026", "date": "2026-02-15", "time": "10:00 AM", "venue": "Hyderabad Convention Center", "seats": 100},
    {"id": 2, "name": "Music Fest", "date": "2026-03-01", "time": "6:00 PM", "venue": "Guntur Grounds", "seats": 200},
    {"id": 3, "name": "Startup Meetup", "date": "2026-03-10", "time": "5:00 PM", "venue": "Vijayawada Hall", "seats": 50},
]

class Booking(BaseModel):
    event_id: int
    event_name: str
    name: str
    email: str
    phone: str
    tickets: int
    user_id: Optional[str] = "guest"
    hold_id: Optional[str] = None

class HoldReq(BaseModel):
    event_id: int
    tickets: int
    user_id: Optional[str] = "guest"

def get_event(event_id: int):
    c = db()
    r = c.execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone()
    c.close()
    return r

def booked_seats(event_id: int):
    c = db()
    # confirmed bookings + active holds
    b = c.execute("SELECT COALESCE(SUM(tickets),0) FROM bookings WHERE event_id=? AND status='confirmed'", (event_id,)).fetchone()[0]
    now = datetime.utcnow().isoformat()
    h = c.execute("SELECT COALESCE(SUM(tickets),0) FROM holds WHERE event_id=? AND status='active' AND expires_at>?", (event_id, now)).fetchone()[0]
    c.close()
    return b + h

def expire_holds():
    c = db()
    now = datetime.utcnow().isoformat()
    c.execute("UPDATE holds SET status='expired' WHERE status='active' AND expires_at<=?", (now,))
    c.commit(); c.close()


@app.get("/", response_class=HTMLResponse)
def home():
    for p in ["index.html", "backend/index.html"]:
        if os.path.exists(p):
            return open(p).read()
        return "<h1>Smart Event Booking API Running</h1>"

@app.get("/booking", response_class=HTMLResponse)
def booking_page():
    return open("booking.html").read()

@app.get("/login", response_class=HTMLResponse)
def login_page():
    return open("login.html").read()

@app.get("/events")
def get_events():
    expire_holds()
    c = db()
    rows = c.execute("SELECT * FROM events").fetchall()
    c.close()
    out = []
    for r in rows:
        d = dict(r)
        d["available"] = d["seats"] - booked_seats(d["id"])
        out.append(d)
    return out

# G2: CREATE HOLD - 5 min
@app.post("/holds")
def create_hold(h: HoldReq):
    expire_holds()
    ev = get_event(h.event_id)
    if not ev:
        raise HTTPException(404, "Event not found")
    if h.tickets <= 0:
        raise HTTPException(400, "Tickets must be > 0")
    avail = ev["seats"] - booked_seats(h.event_id)
    if h.tickets > avail:
        raise HTTPException(409, f"Only {avail} seats left")
    hid = str(uuid.uuid4())
    exp = (datetime.utcnow() + timedelta(minutes=5)).isoformat()
    c = db()
    c.execute("INSERT INTO holds VALUES (?,?,?,?,?,?)", (hid, h.event_id, h.tickets, h.user_id, "active", exp))
    c.commit(); c.close()
    return {"hold_id": hid, "event_id": h.event_id, "tickets": h.tickets, "expires_at": exp, "status": "active"}

# G2: CONFIRM HOLD -> BOOKING
@app.post("/holds/{hold_id}/confirm")
def confirm_hold(hold_id: str, booking: Booking, request: Request, idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key")):
    expire_holds()
    # G3: Idempotency - same key returns same result, no double booking
    if idempotency_key:
        c = db()
        row = c.execute("SELECT response FROM idem WHERE key=?", (idempotency_key,)).fetchone()
        c.close()
        if row:
            return json.loads(row["response"])
    c = db()
    hold = c.execute("SELECT * FROM holds WHERE id=?", (hold_id,)).fetchone()
    c.close()
    if not hold or hold["status"] != "active":
        raise HTTPException(409, "Hold expired or not found. Create a new hold.")
    if hold["event_id"] != booking.event_id:
        raise HTTPException(400, "Hold does not match event")
    bid = str(uuid.uuid4())
    c = db()
    c.execute("INSERT INTO bookings VALUES (?,?,?,?,?,?,?,?,?,?)",
        (bid, booking.event_id, booking.event_name, booking.name, booking.email, booking.phone, booking.tickets, booking.user_id, "confirmed", datetime.utcnow().isoformat()))
    c.execute("UPDATE holds SET status='confirmed' WHERE id=?", (hold_id,))
    c.commit(); c.close()
    resp = {"message": f"Booked {booking.event_name} successfully!", "booking_id": bid, "hold_id": hold_id, "status": "confirmed"}
    if idempotency_key:
        c = db()
        c.execute("INSERT OR IGNORE INTO idem VALUES (?,?)", (idempotency_key, json.dumps(resp)))
        c.commit(); c.close()
    return resp

# Old /book kept for compatibility - creates direct booking with idempotency
@app.post("/book")
def book_event(booking: Booking, idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key")):
    expire_holds()
    if idempotency_key:
        c = db()
        row = c.execute("SELECT response FROM idem WHERE key=?", (idempotency_key,)).fetchone()
        c.close()
        if row:
            return json.loads(row["response"])
    ev = get_event(booking.event_id)
    if not ev:
        raise HTTPException(404, "Event not found")
    avail = ev["seats"] - booked_seats(booking.event_id)
    if booking.tickets > avail:
        raise HTTPException(409, f"Only {avail} seats left")
    bid = str(uuid.uuid4())
    c = db()
    c.execute("INSERT INTO bookings VALUES (?,?,?,?,?,?,?,?,?,?)",
        (bid, booking.event_id, booking.event_name, booking.name, booking.email, booking.phone, booking.tickets, booking.user_id, "confirmed", datetime.utcnow().isoformat()))
    c.commit(); c.close()
    resp = {"message": f"Booked {booking.event_name} successfully!", "booking_id": bid, "status": "confirmed"}
    if idempotency_key:
        c = db()
        c.execute("INSERT OR IGNORE INTO idem VALUES (?,?)", (idempotency_key, json.dumps(resp)))
        c.commit(); c.close()
    return resp

@app.get("/bookings")
def get_bookings(user_id: Optional[str] = None):
    c = db()
    if user_id:
        rows = c.execute("SELECT * FROM bookings WHERE user_id=?", (user_id,)).fetchall()
    else:
        rows = c.execute("SELECT * FROM bookings").fetchall()
    c.close()
    return [dict(r) for r in rows]

# G4: CANCEL - only owner can cancel
@app.delete("/book/{event_id}")
def cancel_booking(event_id: int, x_user_id: Optional[str] = Header(None, alias="X-User-Id"), user_id: Optional[str] = None):
    caller = x_user_id or user_id or "guest"
    c = db()
    rows = c.execute("SELECT * FROM bookings WHERE event_id=? AND status='confirmed'", (event_id,)).fetchall()
    if not rows:
        c.close()
        raise HTTPException(404, "Booking not found")
    # Find one owned by caller
    target = None
    for r in rows:
        if r["user_id"] == caller:
            target = r
            break
    if not target:
        c.close()
        raise HTTPException(403, "You can only cancel your own booking")
    c.execute("UPDATE bookings SET status='cancelled' WHERE id=?", (target["id"],))
    c.commit(); c.close()
    return {"message": f"Cancelled {target['event_name']}"}

@app.get("/health")
def health():
    return {"status": "ok", "db": "sqlite", "file": DB}
