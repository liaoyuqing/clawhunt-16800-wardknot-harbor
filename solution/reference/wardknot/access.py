"""Role, ward and purpose based minimum-disclosure chart access with denial auditing."""
from __future__ import annotations

from .audit import append_audit
from .canonical import utc_now
from .chart import get_chart
from .errors import AccessDenied

POLICY = {
    "doctor": {"purposes": frozenset({"care", "treatment"}), "same_ward": True, "segments": None},
    "nurse": {"purposes": frozenset({"care", "treatment"}), "same_ward": True, "segments": ("allergies", "vitals", "meds", "nursing")},
    "pharmacist": {"purposes": frozenset({"treatment"}), "same_ward": True, "segments": ("allergies", "meds")},
    "auditor": {"purposes": frozenset({"audit"}), "same_ward": False, "segments": "metadata"},
}


def read_chart(conn, *, actor: str, role: str, ward: str, purpose: str, chart_id: str, ts=None) -> dict:
    ts = ts or utc_now()
    chart = conn.execute("SELECT * FROM charts WHERE chart_id=?", (chart_id,)).fetchone()
    policy = POLICY.get(role)
    reason = None
    if chart is None:
        reason = "CHART_NOT_FOUND"
    elif policy is None:
        reason = "ROLE_NOT_ALLOWED"
    elif purpose not in policy["purposes"]:
        reason = "PURPOSE_NOT_ALLOWED"
    elif policy["same_ward"] and ward != chart["ward"]:
        reason = "WARD_MISMATCH"
    if reason is not None:
        append_audit(conn, actor=actor, role=role, ward=ward, purpose=purpose, action="access_denied", subject=chart_id, detail={"reason": reason, "chart_id": chart_id}, ts=ts)
        raise AccessDenied("ACCESS_DENIED", reason)
    latest = get_chart(conn, chart_id)
    segments_policy = policy["segments"]
    if segments_policy == "metadata":
        result = {
            "chart_id": chart_id, "ward": chart["ward"], "version": latest["version"], "signed_at": latest["signed_at"],
            "payload": None, "redacted": ["*"], "metadata_only": True,
        }
    elif segments_policy is None:
        result = {
            "chart_id": chart_id, "ward": chart["ward"], "version": latest["version"], "signed_at": latest["signed_at"],
            "payload": dict(latest["payload"]), "redacted": [], "metadata_only": False,
        }
    else:
        payload = {k: v for k, v in latest["payload"].items() if k in segments_policy}
        redacted = [k for k in latest["payload"].keys() if k not in segments_policy]
        result = {
            "chart_id": chart_id, "ward": chart["ward"], "version": latest["version"], "signed_at": latest["signed_at"],
            "payload": payload, "redacted": redacted, "metadata_only": False,
        }
    append_audit(conn, actor=actor, role=role, ward=ward, purpose=purpose, action="read_chart", subject=chart_id, detail={"chart_id": chart_id, "redacted": result["redacted"]}, ts=ts)
    return result
