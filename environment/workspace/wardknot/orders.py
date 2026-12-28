# Skeleton: implement every function below according to docs/SPEC.md.
"""Medication order state machine with optimistic version concurrency."""
from __future__ import annotations
from .canonical import hash_obj, parse_utc, utc_now
from .errors import WardKnotError
from .store import tx
STATUSES = ('draft', 'reviewed', 'active', 'completed', 'stopped')
ALLOWED_TRANSITIONS = {'draft': {'reviewed'}, 'reviewed': {'active'}, 'active': {'completed', 'stopped'}, 'completed': set(), 'stopped': set()}
AMENDABLE_FIELDS = ('drug_code', 'dose_min_mg', 'dose_max_mg', 'route', 'start_at', 'end_at', 'prn', 'prn_indication')
AMENDABLE_STATUSES = ('draft', 'reviewed', 'active')
ORDER_FIELDS = ('order_id', 'version', 'encounter_id', 'chart_id', 'status', 'author', 'reviewer', 'drug_code', 'dose_min_mg', 'dose_max_mg', 'route', 'start_at', 'end_at', 'prn', 'prn_indication', 'updated_at')

def _is_int(value) -> bool:
    raise NotImplementedError('implement orders._is_int')

def _validate_dose_range(dose_min_mg, dose_max_mg) -> None:
    raise NotImplementedError('implement orders._validate_dose_range')

def _snapshot_hash(order: dict) -> str:
    raise NotImplementedError('implement orders._snapshot_hash')

def _as_dict(row) -> dict:
    raise NotImplementedError('implement orders._as_dict')

def current_order(conn, order_id: str) -> dict:
    raise NotImplementedError('implement orders.current_order')

def get_order(conn, order_id: str, version: int | None=None) -> dict:
    raise NotImplementedError('implement orders.get_order')

def _insert_version(conn, order: dict) -> dict:
    raise NotImplementedError('implement orders._insert_version')

def create_order(conn, *, order_id, encounter_id, chart_id, author, drug_code, dose_min_mg, dose_max_mg, route, start_at, end_at, prn=False, prn_indication=None, at=None):
    raise NotImplementedError('implement orders.create_order')

def transition(conn, order_id: str, to_status: str, *, actor: str, at=None, expected_version=None):
    raise NotImplementedError('implement orders.transition')

def amend_order(conn, order_id: str, changes: dict, *, actor: str, at=None, expected_version=None):
    raise NotImplementedError('implement orders.amend_order')
