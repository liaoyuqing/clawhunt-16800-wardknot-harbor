"""Append-only, hash-chained audit log with an anchor row for tail deletion checks."""
from __future__ import annotations

from .canonical import GENESIS, canonical_json, hash_obj, utc_now


def _entry_hash(seq, actor, role, ward, purpose, action, subject, detail_json, ts, prev_hash):
    return hash_obj({
        "seq": seq,
        "actor": actor,
        "role": role,
        "ward": ward,
        "purpose": purpose,
        "action": action,
        "subject": subject,
        "detail": detail_json,
        "ts": ts,
        "prev_hash": prev_hash,
    })


def append_audit(conn, *, actor, role, ward, purpose, action, subject, detail="", ts=None):
    """Append one audit row; joins the caller's transaction when one is open."""
    ts = ts or utc_now()
    detail_json = detail if isinstance(detail, str) else canonical_json(detail)
    owns = not conn.in_transaction
    if owns:
        conn.execute("BEGIN IMMEDIATE")
    try:
        anchor = conn.execute("SELECT seq, hash FROM audit_anchor WHERE id=1").fetchone()
        seq = (anchor["seq"] if anchor is not None else 0) + 1
        prev_hash = anchor["hash"] if anchor is not None else GENESIS
        entry_hash = _entry_hash(seq, actor, role, ward, purpose, action, subject, detail_json, ts, prev_hash)
        conn.execute(
            "INSERT INTO audit(seq, actor, role, ward, purpose, action, subject, detail_json, ts, prev_hash, hash) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (seq, actor, role, ward, purpose, action, subject, detail_json, ts, prev_hash, entry_hash),
        )
        conn.execute(
            "INSERT INTO audit_anchor(id, seq, hash) VALUES (1, ?, ?) ON CONFLICT(id) DO UPDATE SET seq=excluded.seq, hash=excluded.hash",
            (seq, entry_hash),
        )
    except BaseException:
        if owns:
            conn.execute("ROLLBACK")
        raise
    else:
        if owns:
            conn.execute("COMMIT")
    return {"seq": seq, "hash": entry_hash, "prev_hash": prev_hash}


def verify_audit(conn) -> dict:
    rows = conn.execute("SELECT * FROM audit ORDER BY seq ASC").fetchall()
    anchor = conn.execute("SELECT seq, hash FROM audit_anchor WHERE id=1").fetchone()
    if not rows:
        if anchor is not None and anchor["seq"] > 0:
            return {"ok": False, "reason": "delete", "entries": 0}
        return {"ok": True, "reason": None, "entries": 0, "head": GENESIS}
    expected_prev = GENESIS
    expected_seq = 1
    for row in rows:
        if row["seq"] != expected_seq:
            return {"ok": False, "reason": "delete" if row["seq"] > expected_seq else "reorder", "seq": row["seq"]}
        if row["prev_hash"] != expected_prev:
            return {"ok": False, "reason": "reorder", "seq": row["seq"]}
        recomputed = _entry_hash(row["seq"], row["actor"], row["role"], row["ward"], row["purpose"], row["action"], row["subject"], row["detail_json"], row["ts"], row["prev_hash"])
        if recomputed != row["hash"]:
            return {"ok": False, "reason": "modify", "seq": row["seq"]}
        expected_prev = row["hash"]
        expected_seq += 1
    last = rows[-1]
    if anchor is None or anchor["seq"] != last["seq"] or anchor["hash"] != last["hash"]:
        return {"ok": False, "reason": "delete", "entries": len(rows)}
    return {"ok": True, "reason": None, "entries": len(rows), "head": last["hash"]}
