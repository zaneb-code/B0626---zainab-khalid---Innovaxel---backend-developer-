#!/usr/bin/env python3
"""
Interactive CLI for the Event Registration System.
Uses Rich for pretty output. Talks directly to the FastAPI app functions
so it works without running the HTTP server.
"""

import sys
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

# ── Add project root so we can import main ──────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent))

from rich.console import Console
from rich.table   import Table
from rich.panel   import Panel
from rich.prompt  import Prompt, Confirm
from rich import box
from rich.text   import Text

# We call the storage layer directly for the CLI (no HTTP overhead)
import main as api_core

console = Console()


# ─── helpers ─────────────────────────────────────────────────────────────────
def _load():
    return api_core._load()


def _fmt_date(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(iso)
        return dt.strftime("%d %b %Y  %H:%M")
    except Exception:
        return iso


def _seat_bar(available: int, total: int) -> str:
    pct  = available / total if total else 0
    full = int(pct * 10)
    bar  = "█" * full + "░" * (10 - full)
    color = "green" if pct > 0.5 else ("yellow" if pct > 0 else "red")
    return f"[{color}]{bar}[/{color}]"


# ─── screens ─────────────────────────────────────────────────────────────────
def header():
    console.print(Panel(
        "[bold cyan]EVENT REGISTRATION SYSTEM[/bold cyan]\n"
        "[dim]API-based · Race-condition safe · JSON storage[/dim]",
        box=box.DOUBLE_EDGE, expand=False
    ))


def menu() -> str:
    console.print()
    options = {
        "1": "📅  Create Event",
        "2": "📋  View Events",
        "3": "✅  Register for Event",
        "4": "❌  Cancel Registration",
        "5": "🔍  View Event Registrations",
        "6": "🚪  Exit",
    }
    for k, v in options.items():
        console.print(f"  [bold white]{k}[/bold white]  {v}")
    return Prompt.ask("\n[bold cyan]Choose[/bold cyan]", choices=list(options.keys()))


def show_events(upcoming_only=False, sort_by_date=True):
    db   = _load()
    now  = datetime.now(timezone.utc)
    evts = list(db["events"].values())

    if upcoming_only:
        def is_up(e):
            dt = datetime.fromisoformat(e["event_date"])
            if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)
            return dt > now
        evts = [e for e in evts if is_up(e)]

    if sort_by_date:
        evts.sort(key=lambda e: e["event_date"])

    if not evts:
        console.print("[yellow]No events found.[/yellow]")
        return

    tbl = Table(box=box.ROUNDED, show_header=True, header_style="bold cyan")
    tbl.add_column("#",          style="dim",  width=3)
    tbl.add_column("ID",         style="dim",  width=8)
    tbl.add_column("Name",       style="bold")
    tbl.add_column("Date",       style="cyan")
    tbl.add_column("Seats",      justify="center")
    tbl.add_column("Capacity",   justify="center")
    tbl.add_column("Registered", justify="center")

    for i, ev in enumerate(evts, 1):
        reg_count = sum(
            1 for r in db["registrations"].values()
            if r["event_id"] == ev["id"] and r["status"] == "active"
        )
        tbl.add_row(
            str(i),
            ev["id"][:8],
            ev["name"],
            _fmt_date(ev["event_date"]),
            _seat_bar(ev["available_seats"], ev["total_seats"]),
            f"{ev['available_seats']}/{ev['total_seats']}",
            str(reg_count),
        )

    console.print(tbl)
    return evts


def pick_event(prompt="Select event #") -> dict | None:
    evts = show_events()
    if not evts:
        return None
    choice = Prompt.ask(prompt)
    try:
        idx = int(choice) - 1
        if 0 <= idx < len(evts):
            return evts[idx]
    except ValueError:
        pass
    console.print("[red]Invalid selection.[/red]")
    return None


# ─── actions ─────────────────────────────────────────────────────────────────
def do_create_event():
    console.print(Panel("[bold]Create New Event[/bold]", box=box.SIMPLE))
    name  = Prompt.ask("Event name")
    seats = Prompt.ask("Total seats")
    days  = Prompt.ask("Days from today (e.g. 7)")

    try:
        seats = int(seats)
        days  = int(days)
    except ValueError:
        console.print("[red]Seats and days must be integers.[/red]")
        return

    future_date = (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()

    from pydantic import ValidationError
    try:
        payload = api_core.EventCreate(
            name=name, total_seats=seats, event_date=future_date
        )
        result  = api_core.create_event(payload)
        console.print(f"\n[green]✓ {result['message']}[/green]")
        ev = result["event"]
        console.print(f"  [dim]ID:[/dim] {ev['id']}")
        console.print(f"  [dim]Date:[/dim] {_fmt_date(ev['event_date'])}")
    except ValidationError as e:
        for err in e.errors():
            console.print(f"[red]✗ {err['msg']}[/red]")
    except Exception as e:
        console.print(f"[red]✗ {e.detail if hasattr(e, 'detail') else e}[/red]")


def do_view_events():
    console.print(Panel("[bold]All Events[/bold]", box=box.SIMPLE))
    upcoming = Confirm.ask("Upcoming only?", default=False)
    show_events(upcoming_only=upcoming)


def do_register():
    console.print(Panel("[bold]Register for Event[/bold]", box=box.SIMPLE))
    ev = pick_event()
    if not ev:
        return

    user = Prompt.ask("Your name")

    from pydantic import ValidationError
    try:
        payload = api_core.RegistrationCreate(user_name=user, event_id=ev["id"])
        result  = api_core.register_user(payload)
        console.print(f"\n[green]✓ {result['message']}[/green]")
        r = result["registration"]
        console.print(f"  [dim]Registration ID:[/dim] {r['id']}")
        console.print(f"  [dim]Timestamp:[/dim] {_fmt_date(r['registered_at'])}")
    except ValidationError as e:
        for err in e.errors():
            console.print(f"[red]✗ {err['msg']}[/red]")
    except Exception as e:
        console.print(f"[red]✗ {e.detail if hasattr(e, 'detail') else e}[/red]")


def do_cancel():
    console.print(Panel("[bold]Cancel Registration[/bold]", box=box.SIMPLE))
    db   = _load()
    regs = [r for r in db["registrations"].values() if r["status"] == "active"]

    if not regs:
        console.print("[yellow]No active registrations.[/yellow]")
        return

    tbl = Table(box=box.ROUNDED, header_style="bold cyan")
    tbl.add_column("#",     width=3, style="dim")
    tbl.add_column("Reg ID", width=8, style="dim")
    tbl.add_column("User")
    tbl.add_column("Event")
    tbl.add_column("Registered At")

    for i, r in enumerate(regs, 1):
        tbl.add_row(
            str(i),
            r["id"][:8],
            r["user_name"],
            r["event_name"],
            _fmt_date(r["registered_at"]),
        )

    console.print(tbl)
    choice = Prompt.ask("Select registration #")

    try:
        idx = int(choice) - 1
        if not (0 <= idx < len(regs)):
            raise ValueError()
    except ValueError:
        console.print("[red]Invalid selection.[/red]")
        return

    reg = regs[idx]
    if Confirm.ask(f"Cancel [bold]{reg['user_name']}[/bold]'s registration for [bold]{reg['event_name']}[/bold]?"):
        try:
            result = api_core.cancel_registration(reg["id"])
            console.print(f"\n[green]✓ {result['message']}[/green]")
        except Exception as e:
            console.print(f"[red]✗ {e.detail if hasattr(e, 'detail') else e}[/red]")


def do_view_registrations():
    console.print(Panel("[bold]Event Registrations[/bold]", box=box.SIMPLE))
    ev = pick_event()
    if not ev:
        return

    db   = _load()
    regs = [r for r in db["registrations"].values()
            if r["event_id"] == ev["id"] and r["status"] == "active"]

    console.print(f"\n[bold]{ev['name']}[/bold] — {len(regs)} active registration(s)\n")

    if not regs:
        console.print("[dim]No active registrations for this event.[/dim]")
        return

    tbl = Table(box=box.ROUNDED, header_style="bold cyan")
    tbl.add_column("#",     width=3, style="dim")
    tbl.add_column("User",  style="bold")
    tbl.add_column("Registered At")
    tbl.add_column("ID", style="dim", width=10)

    for i, r in enumerate(regs, 1):
        tbl.add_row(str(i), r["user_name"], _fmt_date(r["registered_at"]), r["id"][:10])

    console.print(tbl)


# ─── main loop ────────────────────────────────────────────────────────────────
def main():
    console.clear()
    header()

    actions = {
        "1": do_create_event,
        "2": do_view_events,
        "3": do_register,
        "4": do_cancel,
        "5": do_view_registrations,
    }

    while True:
        choice = menu()
        if choice == "6":
            console.print("\n[bold cyan]Goodbye![/bold cyan]\n")
            break
        action = actions.get(choice)
        if action:
            console.print()
            action()
            console.print()
            input("  Press Enter to continue…")
            console.clear()
            header()


if __name__ == "__main__":
    main()
