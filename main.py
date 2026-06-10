"""
Event Registration System API
Built with FastAPI + JSON file storage with file-locking for race condition safety.
"""

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, field_validator
from typing import Optional
from datetime import datetime, timezone
import json
import uuid
import threading
from pathlib import Path
from filelock import FileLock

# ── Storage paths ────────────────────────────────────────────────────────────
DATA_DIR  = Path(__file__).parent / "data"
DATA_DIR.mkdir(exist_ok=True)
DB_PATH   = DATA_DIR / "db.json"
LOCK_PATH = DATA_DIR / "db.lock"

# ── Thread-level lock + file-level lock for double safety ────────────────────
_thread_lock = threading.Lock()
_file_lock   = FileLock(str(LOCK_PATH))


def _load() -> dict:
    if not DB_PATH.exists():
        return {"events": {}, "registrations": {}}
    with open(DB_PATH, "r") as f:
        return json.load(f)


def _save(db: dict) -> None:
    with open(DB_PATH, "w") as f:
        json.dump(db, f, indent=2)


def with_db(fn):
    """Decorator: acquire both locks, load DB, run fn(db), save, release."""
    def wrapper(*args, **kwargs):
        with _thread_lock:
            with _file_lock:
                db = _load()
                result = fn(db, *args, **kwargs)
                _save(db)
                return result
    return wrapper


# ── Pydantic models ───────────────────────────────────────────────────────────
class EventCreate(BaseModel):
    name:       str
    total_seats: int
    event_date: str   # ISO-8601, e.g. "2025-12-31T18:00:00"

    @field_validator("name")
    @classmethod
    def name_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Event name cannot be empty")
        return v

    @field_validator("total_seats")
    @classmethod
    def seats_positive(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("total_seats must be greater than 0")
        return v

    @field_validator("event_date")
    @classmethod
    def date_in_future(cls, v: str) -> str:
        try:
            dt = datetime.fromisoformat(v)
        except ValueError:
            raise ValueError("event_date must be a valid ISO-8601 datetime string")
        # make timezone-aware if naive
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if dt <= datetime.now(timezone.utc):
            raise ValueError("event_date must be in the future")
        return v


class RegistrationCreate(BaseModel):
    user_name: str
    event_id:  str

    @field_validator("user_name")
    @classmethod
    def name_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("user_name cannot be empty")
        return v


# ── FastAPI app ───────────────────────────────────────────────────────────────
app = FastAPI(
    title="Event Registration System",
    description="Register for events with seat management, duplicate prevention, and race-condition safety.",
    version="1.0.0",
)


# ────────────────────────────────────────────────────────────────────────────
# 1.  CREATE EVENT
# ────────────────────────────────────────────────────────────────────────────
@app.post("/events", status_code=201, summary="Create a new event")
def create_event(payload: EventCreate):
    with _thread_lock:
        with _file_lock:
            db = _load()

            # Uniqueness check (case-insensitive)
            for ev in db["events"].values():
                if ev["name"].lower() == payload.name.lower():
                    raise HTTPException(
                        status_code=409,
                        detail=f"An event named '{payload.name}' already exists."
                    )

            event_id = str(uuid.uuid4())
            db["events"][event_id] = {
                "id":               event_id,
                "name":             payload.name,
                "total_seats":      payload.total_seats,
                "available_seats":  payload.total_seats,
                "event_date":       payload.event_date,
                "created_at":       datetime.now(timezone.utc).isoformat(),
            }
            _save(db)

    return {
        "message": "Event created successfully.",
        "event":   db["events"][event_id],
    }


# ────────────────────────────────────────────────────────────────────────────
# 2.  VIEW EVENTS
# ────────────────────────────────────────────────────────────────────────────
@app.get("/events", summary="List all events")
def list_events(
    upcoming_only: bool = Query(False, description="If true, return only future events"),
    sort_by_date:  bool = Query(True,  description="Sort events by event_date ascending"),
):
    db = _load()
    now = datetime.now(timezone.utc)
    events = list(db["events"].values())

    if upcoming_only:
        def is_upcoming(ev):
            dt = datetime.fromisoformat(ev["event_date"])
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt > now
        events = [e for e in events if is_upcoming(e)]

    if sort_by_date:
        events.sort(key=lambda e: e["event_date"])

    # Annotate with registration count
    for ev in events:
        ev["total_registrations"] = sum(
            1 for r in db["registrations"].values()
            if r["event_id"] == ev["id"] and r["status"] == "active"
        )

    return {"count": len(events), "events": events}


@app.get("/events/{event_id}", summary="Get a single event")
def get_event(event_id: str):
    db = _load()
    ev = db["events"].get(event_id)
    if not ev:
        raise HTTPException(status_code=404, detail="Event not found.")
    ev["total_registrations"] = sum(
        1 for r in db["registrations"].values()
        if r["event_id"] == event_id and r["status"] == "active"
    )
    return ev


# ────────────────────────────────────────────────────────────────────────────
# 3.  REGISTER USER
# ────────────────────────────────────────────────────────────────────────────
@app.post("/registrations", status_code=201, summary="Register a user for an event")
def register_user(payload: RegistrationCreate):
    with _thread_lock:
        with _file_lock:
            db = _load()

            # Event must exist
            ev = db["events"].get(payload.event_id)
            if not ev:
                raise HTTPException(status_code=404, detail="Event not found.")

            # Event must not have passed
            dt = datetime.fromisoformat(ev["event_date"])
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            if dt <= datetime.now(timezone.utc):
                raise HTTPException(
                    status_code=400,
                    detail="Cannot register for an event that has already passed."
                )

            # No duplicate active registration
            for reg in db["registrations"].values():
                if (
                    reg["event_id"]  == payload.event_id
                    and reg["user_name"].lower() == payload.user_name.lower()
                    and reg["status"] == "active"
                ):
                    raise HTTPException(
                        status_code=409,
                        detail=f"'{payload.user_name}' is already registered for this event."
                    )

            # Seats available? (checked inside lock = no overbooking)
            if ev["available_seats"] <= 0:
                raise HTTPException(
                    status_code=400,
                    detail="No seats available. The event is full."
                )

            # Deduct seat atomically
            ev["available_seats"] -= 1

            reg_id = str(uuid.uuid4())
            db["registrations"][reg_id] = {
                "id":           reg_id,
                "event_id":     payload.event_id,
                "event_name":   ev["name"],
                "user_name":    payload.user_name,
                "status":       "active",
                "registered_at": datetime.now(timezone.utc).isoformat(),
                "cancelled_at": None,
            }
            _save(db)

    return {
        "message":      "Registration successful.",
        "registration": db["registrations"][reg_id],
    }


# ────────────────────────────────────────────────────────────────────────────
# 4.  CANCEL REGISTRATION
# ────────────────────────────────────────────────────────────────────────────
@app.delete("/registrations/{registration_id}", summary="Cancel a registration")
def cancel_registration(registration_id: str):
    with _thread_lock:
        with _file_lock:
            db = _load()

            reg = db["registrations"].get(registration_id)
            if not reg:
                raise HTTPException(status_code=404, detail="Registration not found.")

            if reg["status"] == "cancelled":
                raise HTTPException(
                    status_code=400,
                    detail="Registration is already cancelled."
                )

            # Restore seat
            ev = db["events"].get(reg["event_id"])
            if ev:
                ev["available_seats"] = min(
                    ev["available_seats"] + 1, ev["total_seats"]
                )

            reg["status"]       = "cancelled"
            reg["cancelled_at"] = datetime.now(timezone.utc).isoformat()
            _save(db)

    return {
        "message":      "Registration cancelled. Seat has been released.",
        "registration": reg,
    }


# ────────────────────────────────────────────────────────────────────────────
# 5.  VIEW REGISTRATIONS FOR AN EVENT
# ────────────────────────────────────────────────────────────────────────────
@app.get("/events/{event_id}/registrations", summary="List active registrations for an event")
def event_registrations(event_id: str):
    db = _load()
    if event_id not in db["events"]:
        raise HTTPException(status_code=404, detail="Event not found.")

    active = [
        r for r in db["registrations"].values()
        if r["event_id"] == event_id and r["status"] == "active"
    ]
    return {"event_id": event_id, "count": len(active), "registrations": active}


# ────────────────────────────────────────────────────────────────────────────
# 6.  GET A SINGLE REGISTRATION
# ────────────────────────────────────────────────────────────────────────────
@app.get("/registrations/{registration_id}", summary="Get a single registration")
def get_registration(registration_id: str):
    db = _load()
    reg = db["registrations"].get(registration_id)
    if not reg:
        raise HTTPException(status_code=404, detail="Registration not found.")
    return reg


# ────────────────────────────────────────────────────────────────────────────
# Health check
# ────────────────────────────────────────────────────────────────────────────
@app.get("/health", include_in_schema=False)
def health():
    return {"status": "ok"}
