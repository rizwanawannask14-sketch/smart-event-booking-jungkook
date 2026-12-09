from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

events = [
    {"id": 1, "name": "Tech Fest 2026", "price": 500},
    {"id": 2, "name": "Music Concert", "price": 1000},
    {"id": 3, "name": "Food Carnival", "price": 300},
]

bookings = []

class Booking(BaseModel):
    event_id: int
    event_name: str
    price: int

@app.get("/")
def read_root():
    return FileResponse("index.html")
@app.get("/index.html")
def home_page():
    return FileResponse("index.html")
@app.get("/login.html")
def login_page():
    return FileResponse("login.html")
@app.get("/booking.html")
def booking_page():
    return FileResponse("booking.html")
@app.get("/login")
def login_page2():
    return FileResponse("login.html")

@app.get("/events")
def get_events():
    return events

@app.post("/book")
def book_event(booking: Booking):
    bookings.append(booking)
    return {"message": f"Booked {booking.event_name} successfully!"}

@app.get("/bookings")
def get_bookings():
    return bookings

@app.delete("/book/{event_id}")
def cancel_booking(event_id: int):
    for i in range(len(bookings)):
        if bookings[i].event_id == event_id:
            removed = bookings.pop(i)
            return {"message": f"Cancelled {removed.event_name}"}
    raise HTTPException(status_code=404, detail="Booking not found")