# Event Registration System API

A full-featured Event Registration System built with **FastAPI** (Python).  
Supports event creation, user registration, seat management, and cancellation — with proper race-condition safety.

---

## Features

| Feature | Details |
|---|---|
| Create Events | Name, total seats, future date — with validation |
| Register Users | Duplicate prevention, overbooking prevention |
| View Events | Sort by date, filter upcoming, seat availability |
| Cancel Registration | Restores seat count atomically |
| Race-condition safe | Thread lock + file lock prevent overbooking |
| Persistent storage | JSON file (`data/db.json`) — survives restarts |
| Interactive CLI | Rich-powered terminal UI |
| REST API | Auto-documented Swagger UI at `/docs` |

---

## Quick Start

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Run the REST API server

```bash
uvicorn main:app --reload
```

Then open **http://127.0.0.1:8000/docs** for the interactive Swagger UI.

### 3. Or use the interactive CLI

```bash
python cli.py
```

---

## API Endpoints

### Events

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/events` | Create a new event |
| `GET` | `/events` | List all events (sortable, filterable) |
| `GET` | `/events/{id}` | Get single event |
| `GET` | `/events/{id}/registrations` | List active registrations for event |

### Registrations

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/registrations` | Register a user for an event |
| `GET` | `/registrations/{id}` | Get single registration |
| `DELETE` | `/registrations/{id}` | Cancel a registration |

---

## Example Requests

### Create an Event

```bash
curl -X POST http://localhost:8000/events \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Tech Summit 2026",
    "total_seats": 100,
    "event_date": "2026-12-15T09:00:00"
  }'
```

### Register a User

```bash
curl -X POST http://localhost:8000/registrations \
  -H "Content-Type: application/json" \
  -d '{
    "user_name": "Zaneb",
    "event_id": "<event-id-here>"
  }'
```

### View Upcoming Events (sorted by date)

```bash
curl "http://localhost:8000/events?upcoming_only=true&sort_by_date=true"
```

### Cancel a Registration

```bash
curl -X DELETE http://localhost:8000/registrations/<registration-id>
```

---

## Validation Rules

### Create Event
- `name` must be unique (case-insensitive)
- `total_seats` must be `> 0`
- `event_date` must be a future ISO-8601 datetime

### Register User
- Event must exist and be upcoming
- User cannot register twice for the same event (same name, active status)
- Event must have available seats

### Cancel Registration
- Must be an active registration
- Cannot cancel an already-cancelled registration

---

## Error Responses

All errors return standard HTTP status codes with descriptive messages:

```json
{
  "detail": "No seats available. The event is full."
}
```

| Code | Meaning |
|---|---|
| `400` | Validation failed / business rule violation |
| `404` | Event or registration not found |
| `409` | Conflict (duplicate event name or registration) |
| `422` | Request body failed schema validation |

---

## Race Condition Safety

To prevent **overbooking** under concurrent requests:

1. **Threading lock** (`threading.Lock`) — blocks concurrent threads within the same process
2. **File lock** (`filelock.FileLock`) — blocks concurrent processes on the same machine

Both seat deduction and registration creation happen atomically inside the combined lock — making it impossible for two simultaneous requests to claim the last seat.

---

## Data Storage

All data is persisted in `data/db.json`:

```json
{
  "events": {
    "<uuid>": {
      "id": "...",
      "name": "Tech Summit",
      "total_seats": 100,
      "available_seats": 98,
      "event_date": "2026-12-15T09:00:00+00:00",
      "created_at": "..."
    }
  },
  "registrations": {
    "<uuid>": {
      "id": "...",
      "event_id": "...",
      "event_name": "Tech Summit",
      "user_name": "Zaneb",
      "status": "active",
      "registered_at": "...",
      "cancelled_at": null
    }
  }
}
```

---

## Project Structure

```
event-registration/
├── main.py           # FastAPI app — all endpoints & business logic
├── cli.py            # Interactive Rich CLI
├── requirements.txt
├── README.md
└── data/
    └── db.json       # Auto-created on first run
```

---

## Tech Stack

- **FastAPI** — REST API framework
- **Pydantic v2** — Request validation
- **filelock** — Cross-process file locking
- **Rich** — Terminal UI for CLI
- **JSON** — Lightweight persistent storage
