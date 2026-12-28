# Skeleton: implement every function below according to docs/SPEC.md.
"""Offline event replay: idempotency by event key, stale protection, conflict rejection."""
from __future__ import annotations
from .canonical import hash_obj, parse_utc, utc_now
from .errors import WardKnotError
from .meds import administer
from .store import tx

def offline_payload_hash(event: dict) -> str:
    raise NotImplementedError('implement offline.offline_payload_hash')

def _record_event(conn, event_id, order_id, occurred_at, payload_hash, applied, result, received_at):
    raise NotImplementedError('implement offline._record_event')

def apply_offline(conn, events, *, now=None):
    raise NotImplementedError('implement offline.apply_offline')
