# Skeleton: implement every function below according to docs/SPEC.md.
"""Assessment signing that atomically writes alert, outbox and audit rows."""
from __future__ import annotations
import sqlite3
from .audit import append_audit
from .canonical import canonical_json, hash_obj, parse_utc, utc_now
from .errors import WardKnotError
from .store import tx

def sign_assessment(conn, *, assessment_id, chart_id, score, signed_by, role, signed_at=None):
    raise NotImplementedError('implement assess.sign_assessment')
