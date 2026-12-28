"""Assessment signing that atomically writes alert, outbox and audit rows."""
from __future__ import annotations

import sqlite3

from .audit import append_audit
from .canonical import canonical_json, hash_obj, parse_utc, utc_now
from .errors import WardKnotError
from .store import tx


def sign_assessment(conn, *, assessment_id, chart_id, score, signed_by, role, signed_at=None):
    ts = signed_at or utc_now()
    parse_utc(ts)
    if isinstance(score, bool) or not isinstance(score, int):
        raise WardKnotError("ASSESSMENT_INVALID", "score must be an integer")
    level = "high" if score >= 5 else "low"
    alert_id = "alert-" + assessment_id
    content_hash = hash_obj({"assessment_id": assessment_id, "chart_id": chart_id, "score": score, "signed_by": signed_by, "role": role, "signed_at": ts})
    message = f"assessment {assessment_id} score {score} requires early review" if level == "high" else f"assessment {assessment_id} score {score} recorded"
    payload = canonical_json({"assessment_id": assessment_id, "chart_id": chart_id, "score": score, "level": level, "signed_by": signed_by, "signed_at": ts, "content_hash": content_hash})
    try:
        with tx(conn, immediate=True):
            chart = conn.execute("SELECT chart_id FROM charts WHERE chart_id=?", (chart_id,)).fetchone()
            if chart is None:
                raise WardKnotError("CHART_NOT_FOUND", chart_id)
            existing = conn.execute("SELECT 1 FROM assessments WHERE assessment_id=?", (assessment_id,)).fetchone()
            if existing is not None:
                raise WardKnotError("ASSESSMENT_EXISTS", assessment_id)
            conn.execute("INSERT INTO assessments(assessment_id, chart_id, score, signed_by, role, signed_at, content_hash) VALUES (?,?,?,?,?,?,?)", (assessment_id, chart_id, score, signed_by, role, ts, content_hash))
            conn.execute("INSERT INTO alerts(alert_id, assessment_id, level, message, created_at) VALUES (?,?,?,?,?)", (alert_id, assessment_id, level, message, ts))
            conn.execute("INSERT INTO outbox(topic, payload_json, created_at) VALUES (?,?,?)", ("wardknot.assessment.signed", payload, ts))
            append_audit(conn, actor=signed_by, role=role, ward="", purpose="care", action="sign_assessment", subject=assessment_id, detail={"chart_id": chart_id, "score": score, "level": level}, ts=ts)
    except WardKnotError:
        raise
    except sqlite3.Error as exc:
        raise WardKnotError("OUTBOX_FAILED", f"assessment transaction rolled back: {exc}") from exc
    return {"assessment_id": assessment_id, "alert_id": alert_id, "level": level, "content_hash": content_hash, "outbox_payload": payload}
