"""Medication administration rules: dose, route, time window, PRN, wristband."""
from __future__ import annotations

from .canonical import hash_obj, parse_utc, utc_now
from .errors import AdminRejected
from .orders import current_order
from .store import tx


def _record(row) -> dict:
    return {
        "admin_id": row["admin_id"], "order_id": row["order_id"], "order_version": row["order_version"],
        "dose_mg": row["dose_mg"], "route": row["route"], "administered_at": row["administered_at"],
        "wristband": row["wristband"], "prn_reason": row["prn_reason"], "nurse": row["nurse"],
        "recorded_at": row["recorded_at"], "record_hash": row["record_hash"],
    }


def administer(conn, *, admin_id, order_id, dose_mg, route, administered_at, wristband, prn_reason=None, nurse, recorded_at=None):
    recorded_at = recorded_at or utc_now()
    if not isinstance(admin_id, str) or not admin_id:
        raise AdminRejected("ADMIN_ID_REQUIRED", "admin_id is required")
    if not isinstance(nurse, str) or not nurse:
        raise AdminRejected("NURSE_REQUIRED", "nurse is required")
    if isinstance(dose_mg, bool) or not isinstance(dose_mg, int):
        raise AdminRejected("DOSE_RANGE", "dose_mg must be an integer")
    administered_dt = parse_utc(administered_at)
    with tx(conn, immediate=True):
        order = current_order(conn, order_id)
        if order["status"] != "active":
            raise AdminRejected("ORDER_NOT_ACTIVE", order["status"])
        encounter = conn.execute("SELECT * FROM encounters WHERE encounter_id=?", (order["encounter_id"],)).fetchone()
        if encounter is None:
            raise AdminRejected("ENCOUNTER_NOT_FOUND", order["encounter_id"])
        if wristband != encounter["wristband"]:
            raise AdminRejected("WRISTBAND", "wristband does not match the encounter")
        if not (order["dose_min_mg"] <= dose_mg <= order["dose_max_mg"]):
            raise AdminRejected("DOSE_RANGE", f"dose {dose_mg} outside [{order['dose_min_mg']}, {order['dose_max_mg']}]")
        if route != order["route"]:
            raise AdminRejected("ROUTE", f"route {route!r} is not ordered ({order['route']!r})")
        start_dt = parse_utc(order["start_at"])
        end_dt = parse_utc(order["end_at"])
        if not (start_dt <= administered_dt <= end_dt):
            raise AdminRejected("TIME_WINDOW", f"{administered_at} outside [{order['start_at']}, {order['end_at']}]")
        if order["prn"] and not (prn_reason or "").strip():
            raise AdminRejected("PRN_REASON", "PRN administration requires a reason")
        existing = conn.execute("SELECT admin_id FROM administrations WHERE admin_id=?", (admin_id,)).fetchone()
        if existing is not None:
            raise AdminRejected("DUPLICATE", admin_id)
        record = {
            "admin_id": admin_id, "order_id": order_id, "order_version": order["version"],
            "dose_mg": dose_mg, "route": route, "administered_at": administered_at,
            "wristband": wristband, "prn_reason": prn_reason, "nurse": nurse, "recorded_at": recorded_at,
        }
        record_hash = hash_obj(record)
        record["record_hash"] = record_hash
        conn.execute(
            "INSERT INTO administrations(admin_id, order_id, order_version, dose_mg, route, administered_at, wristband, prn_reason, nurse, recorded_at, record_hash) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (admin_id, order_id, order["version"], dose_mg, route, administered_at, wristband, prn_reason, nurse, recorded_at, record_hash),
        )
        return record


def get_administration(conn, admin_id: str) -> dict:
    row = conn.execute("SELECT * FROM administrations WHERE admin_id=?", (admin_id,)).fetchone()
    if row is None:
        raise AdminRejected("ADMIN_NOT_FOUND", admin_id)
    return _record(row)


def verify_administration(conn, admin_id: str) -> bool:
    record = get_administration(conn, admin_id)
    body = {k: v for k, v in record.items() if k != "record_hash"}
    return hash_obj(body) == record["record_hash"]
