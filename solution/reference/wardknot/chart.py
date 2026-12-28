"""Synthetic EMR chart segments: validation, HMAC signing and append-only amendments."""
from __future__ import annotations

import json
import sqlite3

from .canonical import GENESIS, fmt_utc, hash_obj, hmac_hex, parse_utc, sign_key, utc_now
from .errors import WardKnotError
from .store import tx

SIGN_ROLES = ("doctor", "nurse")


def validate_payload(payload) -> dict:
    """A chart payload is an ordered mapping of segment name to JSON object."""
    if not isinstance(payload, dict):
        raise WardKnotError("CHART_SEGMENT_INVALID", "chart payload must be an object of segments")
    for key, value in payload.items():
        if not isinstance(key, str) or not key:
            raise WardKnotError("CHART_SEGMENT_INVALID", "segment key must be a non-empty string")
        if not isinstance(value, dict):
            raise WardKnotError("CHART_SEGMENT_INVALID", f"segment {key!r} must be a JSON object")
    return payload


def _signed_payload(chart_id, version, prev_hash, payload, signed_by, role, signed_at):
    return {
        "chart_id": chart_id,
        "version": version,
        "prev_hash": prev_hash,
        "segments": [[k, payload[k]] for k in payload.keys()],
        "signed_by": signed_by,
        "role": role,
        "signed_at": signed_at,
    }


def _record(row, payload=None) -> dict:
    return {
        "chart_id": row["chart_id"],
        "version": row["version"],
        "payload": payload if payload is not None else json.loads(row["payload_json"]),
        "payload_json": row["payload_json"],
        "prev_hash": row["prev_hash"],
        "content_hash": row["content_hash"],
        "signed_by": row["signed_by"],
        "role": row["role"],
        "signed_at": row["signed_at"],
        "sig": row["sig"],
    }


def register_chart(conn, *, chart_id, ward, patient_ref, wristband):
    with tx(conn):
        conn.execute("INSERT INTO charts(chart_id, ward, patient_ref, wristband) VALUES (?,?,?,?)", (chart_id, ward, patient_ref, wristband))
    return {"chart_id": chart_id, "ward": ward, "patient_ref": patient_ref, "wristband": wristband}


def get_chart(conn, chart_id: str, version: int | None = None):
    if version is None:
        row = conn.execute("SELECT * FROM chart_versions WHERE chart_id=? ORDER BY version DESC LIMIT 1", (chart_id,)).fetchone()
    else:
        row = conn.execute("SELECT * FROM chart_versions WHERE chart_id=? AND version=?", (chart_id, version)).fetchone()
    if row is None:
        raise WardKnotError("CHART_NOT_FOUND", f"{chart_id} version={version}")
    return _record(row)


def sign_chart(conn, chart_id: str, payload, *, signed_by: str, role: str, signed_at: str, expected_version=None, key=None):
    """Append a signed chart version; existing versions are never modified."""
    validate_payload(payload)
    if role not in SIGN_ROLES:
        raise WardKnotError("SIGN_ROLE_INVALID", f"role {role!r} cannot sign charts")
    if not isinstance(signed_by, str) or not signed_by.strip():
        raise WardKnotError("SIGNER_REQUIRED", "signed_by is required")
    parse_utc(signed_at)
    payload_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    with tx(conn):
        chart = conn.execute("SELECT chart_id FROM charts WHERE chart_id=?", (chart_id,)).fetchone()
        if chart is None:
            raise WardKnotError("CHART_NOT_FOUND", chart_id)
        last = conn.execute("SELECT version, content_hash FROM chart_versions WHERE chart_id=? ORDER BY version DESC LIMIT 1", (chart_id,)).fetchone()
        current_version = last["version"] if last is not None else 0
        if expected_version is not None and expected_version != current_version:
            raise WardKnotError("CHART_VERSION_CONFLICT", f"expected version {expected_version}, current {current_version}")
        version = current_version + 1
        prev_hash = last["content_hash"] if last is not None else GENESIS
        signed = _signed_payload(chart_id, version, prev_hash, payload, signed_by, role, signed_at)
        content_hash = hash_obj(signed)
        sig = hmac_hex(sign_key(key), content_hash)
        conn.execute(
            "INSERT INTO chart_versions(chart_id, version, payload_json, prev_hash, content_hash, signed_by, role, signed_at, sig) VALUES (?,?,?,?,?,?,?,?,?)",
            (chart_id, version, payload_json, prev_hash, content_hash, signed_by, role, signed_at, sig),
        )
    return {
        "chart_id": chart_id, "version": version, "payload": payload, "prev_hash": prev_hash,
        "content_hash": content_hash, "signed_by": signed_by, "role": role, "signed_at": signed_at, "sig": sig,
    }


def verify_chart(conn, chart_id: str, version: int | None = None, key=None) -> dict:
    """Recompute the whole signature chain from version 1 up to `version`."""
    rows = conn.execute("SELECT * FROM chart_versions WHERE chart_id=? ORDER BY version ASC", (chart_id,)).fetchall()
    if version is not None:
        rows = [r for r in rows if r["version"] <= version]
    if not rows:
        return {"ok": False, "reason": "not_found", "versions": 0}
    prev_hash = GENESIS
    expected_version = 1
    for row in rows:
        if row["version"] != expected_version:
            return {"ok": False, "reason": "version_gap", "version": row["version"]}
        if row["prev_hash"] != prev_hash:
            return {"ok": False, "reason": "prev_hash", "version": row["version"]}
        payload = json.loads(row["payload_json"])
        if not isinstance(payload, dict):
            return {"ok": False, "reason": "payload_invalid", "version": row["version"]}
        signed = _signed_payload(chart_id, row["version"], row["prev_hash"], payload, row["signed_by"], row["role"], row["signed_at"])
        recomputed = hash_obj(signed)
        if recomputed != row["content_hash"]:
            return {"ok": False, "reason": "content_hash", "version": row["version"]}
        if hmac_hex(sign_key(key), recomputed) != row["sig"]:
            return {"ok": False, "reason": "signature", "version": row["version"]}
        prev_hash = row["content_hash"]
        expected_version += 1
    return {"ok": True, "reason": None, "versions": len(rows), "head": rows[-1]["content_hash"]}
