# Skeleton: implement every function below according to docs/SPEC.md.
"""Synthetic EMR chart segments: validation, HMAC signing and append-only amendments."""
from __future__ import annotations
import json
import sqlite3
from .canonical import GENESIS, fmt_utc, hash_obj, hmac_hex, parse_utc, sign_key, utc_now
from .errors import WardKnotError
from .store import tx
SIGN_ROLES = ('doctor', 'nurse')

def validate_payload(payload) -> dict:
    """A chart payload is an ordered mapping of segment name to JSON object."""
    raise NotImplementedError('implement chart.validate_payload')

def _signed_payload(chart_id, version, prev_hash, payload, signed_by, role, signed_at):
    raise NotImplementedError('implement chart._signed_payload')

def _record(row, payload=None) -> dict:
    raise NotImplementedError('implement chart._record')

def register_chart(conn, *, chart_id, ward, patient_ref, wristband):
    raise NotImplementedError('implement chart.register_chart')

def get_chart(conn, chart_id: str, version: int | None=None):
    raise NotImplementedError('implement chart.get_chart')

def sign_chart(conn, chart_id: str, payload, *, signed_by: str, role: str, signed_at: str, expected_version=None, key=None):
    """Append a signed chart version; existing versions are never modified."""
    raise NotImplementedError('implement chart.sign_chart')

def verify_chart(conn, chart_id: str, version: int | None=None, key=None) -> dict:
    """Recompute the whole signature chain from version 1 up to `version`."""
    raise NotImplementedError('implement chart.verify_chart')
