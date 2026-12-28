# Skeleton: implement every function below according to docs/SPEC.md.
"""Append-only, hash-chained audit log with an anchor row for tail deletion checks."""
from __future__ import annotations
from .canonical import GENESIS, canonical_json, hash_obj, utc_now

def _entry_hash(seq, actor, role, ward, purpose, action, subject, detail_json, ts, prev_hash):
    raise NotImplementedError('implement audit._entry_hash')

def append_audit(conn, *, actor, role, ward, purpose, action, subject, detail='', ts=None):
    """Append one audit row; joins the caller's transaction when one is open."""
    raise NotImplementedError('implement audit.append_audit')

def verify_audit(conn) -> dict:
    raise NotImplementedError('implement audit.verify_audit')
