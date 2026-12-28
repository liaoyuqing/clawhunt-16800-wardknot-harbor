"""Canonical JSON, SHA-256, HMAC and strict UTC helpers."""
from __future__ import annotations

import datetime as _dt
import hashlib
import hmac
import json
import os
from typing import Any

from .errors import WardKnotError

UTC_Z_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
GENESIS = "0" * 64
DEFAULT_SIGN_KEY = "wardknot-synthetic-sign-key-v1"


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_hex(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def hash_obj(obj: Any) -> str:
    return sha256_hex(canonical_json(obj))


def parse_utc(value: Any) -> _dt.datetime:
    if not isinstance(value, str):
        raise WardKnotError("TIME_FORMAT", f"expected UTC string, got {type(value).__name__}")
    try:
        dt = _dt.datetime.strptime(value, UTC_Z_FORMAT)
    except ValueError as exc:
        raise WardKnotError("TIME_FORMAT", f"expected YYYY-MM-DDTHH:MM:SSZ, got {value!r}") from exc
    return dt.replace(tzinfo=_dt.timezone.utc)


def is_utc_z(value: Any) -> bool:
    try:
        parse_utc(value)
        return True
    except WardKnotError:
        return False


def fmt_utc(dt: _dt.datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_dt.timezone.utc)
    return dt.astimezone(_dt.timezone.utc).strftime(UTC_Z_FORMAT)


def utc_now() -> str:
    return fmt_utc(_dt.datetime.now(_dt.timezone.utc))


def sign_key(explicit: bytes | str | None = None) -> bytes:
    if explicit is not None:
        return explicit.encode("utf-8") if isinstance(explicit, str) else explicit
    return (os.environ.get("WARDKNOT_SIGN_KEY") or DEFAULT_SIGN_KEY).encode("utf-8")


def hmac_hex(key: bytes, message: str) -> str:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).hexdigest()
