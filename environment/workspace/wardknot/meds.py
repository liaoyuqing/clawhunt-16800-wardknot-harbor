# Skeleton: implement every function below according to docs/SPEC.md.
"""Medication administration rules: dose, route, time window, PRN, wristband."""
from __future__ import annotations
from .canonical import hash_obj, parse_utc, utc_now
from .errors import AdminRejected
from .orders import current_order
from .store import tx

def _record(row) -> dict:
    raise NotImplementedError('implement meds._record')

def administer(conn, *, admin_id, order_id, dose_mg, route, administered_at, wristband, prn_reason=None, nurse, recorded_at=None):
    raise NotImplementedError('implement meds.administer')

def get_administration(conn, admin_id: str) -> dict:
    raise NotImplementedError('implement meds.get_administration')

def verify_administration(conn, admin_id: str) -> bool:
    raise NotImplementedError('implement meds.verify_administration')
