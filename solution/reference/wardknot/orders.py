"""Medication order state machine with optimistic version concurrency."""
from __future__ import annotations

from .canonical import hash_obj, parse_utc, utc_now
from .errors import WardKnotError
from .store import tx

STATUSES = ("draft", "reviewed", "active", "completed", "stopped")
ALLOWED_TRANSITIONS = {
    "draft": {"reviewed"},
    "reviewed": {"active"},
    "active": {"completed", "stopped"},
    "completed": set(),
    "stopped": set(),
}
AMENDABLE_FIELDS = ("drug_code", "dose_min_mg", "dose_max_mg", "route", "start_at", "end_at", "prn", "prn_indication")
AMENDABLE_STATUSES = ("draft", "reviewed", "active")
ORDER_FIELDS = (
    "order_id", "version", "encounter_id", "chart_id", "status", "author", "reviewer", "drug_code",
    "dose_min_mg", "dose_max_mg", "route", "start_at", "end_at", "prn", "prn_indication", "updated_at",
)


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _validate_dose_range(dose_min_mg, dose_max_mg) -> None:
    if not _is_int(dose_min_mg) or not _is_int(dose_max_mg):
        raise WardKnotError("ORDER_INVALID", "dose bounds must be integers")
    if dose_min_mg <= 0 or dose_min_mg > dose_max_mg:
        raise WardKnotError("ORDER_INVALID", f"invalid dose range [{dose_min_mg}, {dose_max_mg}]")


def _snapshot_hash(order: dict) -> str:
    return hash_obj({k: order[k] for k in ORDER_FIELDS})


def _as_dict(row) -> dict:
    return {k: row[k] for k in ORDER_FIELDS}


def current_order(conn, order_id: str) -> dict:
    row = conn.execute("SELECT * FROM order_versions WHERE order_id=? ORDER BY version DESC LIMIT 1", (order_id,)).fetchone()
    if row is None:
        raise WardKnotError("ORDER_NOT_FOUND", order_id)
    return _as_dict(row)


def get_order(conn, order_id: str, version: int | None = None) -> dict:
    if version is None:
        order = current_order(conn, order_id)
    else:
        row = conn.execute("SELECT * FROM order_versions WHERE order_id=? AND version=?", (order_id, version)).fetchone()
        if row is None:
            raise WardKnotError("ORDER_NOT_FOUND", f"{order_id} version={version}")
        order = _as_dict(row)
    row = conn.execute("SELECT snapshot_hash FROM order_versions WHERE order_id=? AND version=?", (order_id, order["version"])).fetchone()
    order["snapshot_hash"] = row["snapshot_hash"]
    return order


def _insert_version(conn, order: dict) -> dict:
    cols = ", ".join(ORDER_FIELDS)
    marks = ", ".join("?" for _ in ORDER_FIELDS)
    conn.execute(
        f"INSERT INTO order_versions({cols}, snapshot_hash) VALUES ({marks}, ?)",
        tuple(order[k] for k in ORDER_FIELDS) + (_snapshot_hash(order),),
    )
    result = dict(order)
    result["snapshot_hash"] = _snapshot_hash(order)
    return result


def create_order(conn, *, order_id, encounter_id, chart_id, author, drug_code, dose_min_mg, dose_max_mg, route, start_at, end_at, prn=False, prn_indication=None, at=None):
    at = at or utc_now()
    parse_utc(start_at)
    parse_utc(end_at)
    _validate_dose_range(dose_min_mg, dose_max_mg)
    if not isinstance(order_id, str) or not order_id or not isinstance(author, str) or not author:
        raise WardKnotError("ORDER_INVALID", "order_id and author are required")
    if not isinstance(drug_code, str) or not drug_code or not isinstance(route, str) or not route:
        raise WardKnotError("ORDER_INVALID", "drug_code and route are required")
    with tx(conn):
        encounter = conn.execute("SELECT * FROM encounters WHERE encounter_id=?", (encounter_id,)).fetchone()
        if encounter is None:
            raise WardKnotError("ENCOUNTER_NOT_FOUND", encounter_id)
        if encounter["chart_id"] != chart_id:
            raise WardKnotError("ORDER_INVALID", "encounter does not belong to the given chart")
        exists = conn.execute("SELECT 1 FROM order_versions WHERE order_id=? LIMIT 1", (order_id,)).fetchone()
        if exists is not None:
            raise WardKnotError("ORDER_EXISTS", order_id)
        order = {
            "order_id": order_id, "version": 1, "encounter_id": encounter_id, "chart_id": chart_id,
            "status": "draft", "author": author, "reviewer": None, "drug_code": drug_code,
            "dose_min_mg": dose_min_mg, "dose_max_mg": dose_max_mg, "route": route,
            "start_at": start_at, "end_at": end_at, "prn": 1 if prn else 0,
            "prn_indication": prn_indication, "updated_at": at,
        }
        return _insert_version(conn, order)


def transition(conn, order_id: str, to_status: str, *, actor: str, at=None, expected_version=None):
    at = at or utc_now()
    if to_status not in STATUSES:
        raise WardKnotError("ORDER_TRANSITION_INVALID", f"unknown target status {to_status!r}")
    with tx(conn):
        current = current_order(conn, order_id)
        if expected_version is not None and expected_version != current["version"]:
            raise WardKnotError("ORDER_VERSION_CONFLICT", f"expected version {expected_version}, current {current['version']}")
        if to_status not in ALLOWED_TRANSITIONS[current["status"]]:
            raise WardKnotError("ORDER_TRANSITION_INVALID", f"{current['status']} -> {to_status} is not allowed")
        if to_status == "reviewed" and actor == current["author"]:
            raise WardKnotError("SELF_REVIEW", "author cannot review their own order")
        new_order = dict(current)
        new_order["version"] = current["version"] + 1
        new_order["status"] = to_status
        new_order["updated_at"] = at
        if to_status == "reviewed":
            new_order["reviewer"] = actor
        return _insert_version(conn, new_order)


def amend_order(conn, order_id: str, changes: dict, *, actor: str, at=None, expected_version=None):
    at = at or utc_now()
    if not isinstance(changes, dict) or not changes:
        raise WardKnotError("ORDER_INVALID", "changes must be a non-empty object")
    unknown = [k for k in changes if k not in AMENDABLE_FIELDS]
    if unknown:
        raise WardKnotError("ORDER_INVALID", f"fields cannot be amended: {unknown}")
    with tx(conn):
        current = current_order(conn, order_id)
        if expected_version is not None and expected_version != current["version"]:
            raise WardKnotError("ORDER_VERSION_CONFLICT", f"expected version {expected_version}, current {current['version']}")
        if current["status"] not in AMENDABLE_STATUSES:
            raise WardKnotError("ORDER_TRANSITION_INVALID", f"cannot amend a {current['status']} order")
        new_order = dict(current)
        new_order.update(changes)
        new_order["prn"] = 1 if new_order["prn"] else 0
        parse_utc(new_order["start_at"])
        parse_utc(new_order["end_at"])
        _validate_dose_range(new_order["dose_min_mg"], new_order["dose_max_mg"])
        new_order["version"] = current["version"] + 1
        new_order["updated_at"] = at
        return _insert_version(conn, new_order)
