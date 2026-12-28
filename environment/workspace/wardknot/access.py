# Skeleton: implement every function below according to docs/SPEC.md.
"""Role, ward and purpose based minimum-disclosure chart access with denial auditing."""
from __future__ import annotations
from .audit import append_audit
from .canonical import utc_now
from .chart import get_chart
from .errors import AccessDenied
POLICY = {'doctor': {'purposes': frozenset({'care', 'treatment'}), 'same_ward': True, 'segments': None}, 'nurse': {'purposes': frozenset({'care', 'treatment'}), 'same_ward': True, 'segments': ('allergies', 'vitals', 'meds', 'nursing')}, 'pharmacist': {'purposes': frozenset({'treatment'}), 'same_ward': True, 'segments': ('allergies', 'meds')}, 'auditor': {'purposes': frozenset({'audit'}), 'same_ward': False, 'segments': 'metadata'}}

def read_chart(conn, *, actor: str, role: str, ward: str, purpose: str, chart_id: str, ts=None) -> dict:
    raise NotImplementedError('implement access.read_chart')
