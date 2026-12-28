"""Offline event replay: idempotency by event key, stale protection, conflict rejection."""
from __future__ import annotations

from .canonical import hash_obj, parse_utc, utc_now
from .errors import WardKnotError
from .meds import administer
from .store import tx


def offline_payload_hash(event: dict) -> str:
    return hash_obj({
        "event_id": event.get("event_id"),
        "order_id": event.get("order_id"),
        "occurred_at": event.get("occurred_at"),
        "dose_mg": event.get("dose_mg"),
        "route": event.get("route"),
        "wristband": event.get("wristband"),
        "prn_reason": event.get("prn_reason"),
        "nurse": event.get("nurse"),
    })


def _record_event(conn, event_id, order_id, occurred_at, payload_hash, applied, result, received_at):
    conn.execute(
        "INSERT INTO offline_events(event_id, order_id, occurred_at, payload_hash, applied, result, received_at) VALUES (?,?,?,?,?,?,?)",
        (event_id, order_id, occurred_at, payload_hash, applied, result, received_at),
    )


def apply_offline(conn, events, *, now=None):
    now = now or utc_now()
    results = []
    for event in events:
        event_id = event["event_id"]
        order_id = event["order_id"]
        occurred_at = event["occurred_at"]
        parse_utc(occurred_at)
        payload_hash = offline_payload_hash(event)
        existing = conn.execute("SELECT * FROM offline_events WHERE event_id=?", (event_id,)).fetchone()
        if existing is not None:
            if existing["payload_hash"] == payload_hash:
                results.append({"event_id": event_id, "status": "duplicate"})
            else:
                results.append({"event_id": event_id, "status": "conflict", "code": "OFFLINE_CONFLICT"})
            continue
        state = conn.execute("SELECT * FROM offline_state WHERE order_id=?", (order_id,)).fetchone()
        latest = state["latest_occurred_at"] if state is not None else None
        if latest is not None and occurred_at < latest:
            with tx(conn):
                _record_event(conn, event_id, order_id, occurred_at, payload_hash, 0, "stale", now)
            results.append({"event_id": event_id, "status": "stale", "latest": latest})
            continue
        try:
            admin = administer(
                conn, admin_id="off-" + event_id, order_id=order_id, dose_mg=event["dose_mg"], route=event["route"],
                administered_at=occurred_at, wristband=event["wristband"], prn_reason=event.get("prn_reason"),
                nurse=event["nurse"], recorded_at=now,
            )
        except WardKnotError as exc:
            with tx(conn):
                _record_event(conn, event_id, order_id, occurred_at, payload_hash, 0, exc.code, now)
            results.append({"event_id": event_id, "status": "rejected", "code": exc.code})
            continue
        with tx(conn):
            _record_event(conn, event_id, order_id, occurred_at, payload_hash, 1, "applied", now)
            conn.execute(
                "INSERT INTO offline_state(order_id, latest_occurred_at) VALUES (?, ?) ON CONFLICT(order_id) DO UPDATE SET latest_occurred_at=excluded.latest_occurred_at",
                (order_id, occurred_at),
            )
        results.append({"event_id": event_id, "status": "applied", "admin_id": admin["admin_id"]})
    return results
