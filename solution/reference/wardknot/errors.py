"""Error hierarchy shared by all WardKnot modules."""
from __future__ import annotations


class WardKnotError(Exception):
    """Base error carrying a stable machine-readable code."""

    code = "WARDKNOT_ERROR"

    def __init__(self, code: str | None = None, message: str = ""):
        self.code = code or type(self).code
        self.message = message
        super().__init__(f"{self.code}: {message}" if message else self.code)


class AdminRejected(WardKnotError):
    code = "ADMIN_REJECTED"


class AccessDenied(WardKnotError):
    code = "ACCESS_DENIED"


class CutoverRefused(WardKnotError):
    code = "CUTOVER_REFUSED"

    def __init__(self, report: dict | None = None, message: str = ""):
        self.report = report or {}
        super().__init__("CUTOVER_REFUSED", message or "reconciliation mismatch; cutover refused")


class MigrationInterrupted(WardKnotError):
    code = "MIGRATION_INTERRUPTED"

    def __init__(self, state: dict | None = None, message: str = ""):
        self.state = state or {}
        super().__init__("MIGRATION_INTERRUPTED", message or "simulated crash during migration")
