"""SQLite connection helpers, schema and transaction context."""
from __future__ import annotations

import contextlib
import sqlite3
from pathlib import Path

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS charts(chart_id TEXT PRIMARY KEY, ward TEXT NOT NULL, patient_ref TEXT NOT NULL, wristband TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS encounters(encounter_id TEXT PRIMARY KEY, chart_id TEXT NOT NULL, wristband TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS chart_versions(chart_id TEXT NOT NULL, version INTEGER NOT NULL, payload_json TEXT NOT NULL, prev_hash TEXT NOT NULL, content_hash TEXT NOT NULL, signed_by TEXT NOT NULL, role TEXT NOT NULL, signed_at TEXT NOT NULL, sig TEXT NOT NULL, PRIMARY KEY (chart_id, version));
CREATE TABLE IF NOT EXISTS order_versions(order_id TEXT NOT NULL, version INTEGER NOT NULL, encounter_id TEXT NOT NULL, chart_id TEXT NOT NULL, status TEXT NOT NULL, author TEXT NOT NULL, reviewer TEXT, drug_code TEXT NOT NULL, dose_min_mg INTEGER NOT NULL, dose_max_mg INTEGER NOT NULL, route TEXT NOT NULL, start_at TEXT NOT NULL, end_at TEXT NOT NULL, prn INTEGER NOT NULL, prn_indication TEXT, updated_at TEXT NOT NULL, snapshot_hash TEXT NOT NULL, PRIMARY KEY (order_id, version));
CREATE TABLE IF NOT EXISTS administrations(admin_id TEXT PRIMARY KEY, order_id TEXT NOT NULL, order_version INTEGER NOT NULL, dose_mg INTEGER NOT NULL, route TEXT NOT NULL, administered_at TEXT NOT NULL, wristband TEXT NOT NULL, prn_reason TEXT, nurse TEXT NOT NULL, recorded_at TEXT NOT NULL, record_hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS offline_events(event_id TEXT PRIMARY KEY, order_id TEXT NOT NULL, occurred_at TEXT NOT NULL, payload_hash TEXT NOT NULL, applied INTEGER NOT NULL, result TEXT NOT NULL, received_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS offline_state(order_id TEXT PRIMARY KEY, latest_occurred_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS assessments(assessment_id TEXT PRIMARY KEY, chart_id TEXT NOT NULL, score INTEGER NOT NULL, signed_by TEXT NOT NULL, role TEXT NOT NULL, signed_at TEXT NOT NULL, content_hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS alerts(alert_id TEXT PRIMARY KEY, assessment_id TEXT NOT NULL, level TEXT NOT NULL, message TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS outbox(outbox_id INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT NOT NULL, payload_json TEXT NOT NULL, created_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending');
CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY, actor TEXT NOT NULL, role TEXT NOT NULL, ward TEXT NOT NULL, purpose TEXT NOT NULL, action TEXT NOT NULL, subject TEXT NOT NULL, detail_json TEXT NOT NULL, ts TEXT NOT NULL, prev_hash TEXT NOT NULL, hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit_anchor(id INTEGER PRIMARY KEY CHECK (id = 1), seq INTEGER NOT NULL, hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS mig_charts(legacy_id INTEGER PRIMARY KEY, chart_ref TEXT, ward TEXT, patient_ref TEXT, wristband TEXT, segments_json TEXT, signed_by TEXT, role TEXT, signed_at TEXT, version INTEGER);
CREATE TABLE IF NOT EXISTS mig_orders(legacy_id INTEGER PRIMARY KEY, order_ref TEXT, encounter_ref TEXT, chart_ref TEXT, status TEXT, drug_code TEXT, dose_min_mg INTEGER, dose_max_mg INTEGER, route TEXT, start_at TEXT, end_at TEXT, prn INTEGER, prn_indication TEXT, version INTEGER);
CREATE TABLE IF NOT EXISTS mig_administrations(legacy_id INTEGER PRIMARY KEY, admin_ref TEXT, order_ref TEXT, dose_mg INTEGER, route TEXT, administered_at TEXT, wristband TEXT, prn_reason TEXT, nurse TEXT);
CREATE TABLE IF NOT EXISTS migration_state(table_name TEXT PRIMARY KEY, last_pk INTEGER NOT NULL, migrated_rows INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS migration_runs(run_id INTEGER PRIMARY KEY AUTOINCREMENT, table_name TEXT, started_at TEXT, ended_at TEXT, rows_this_run INTEGER);
CREATE TABLE IF NOT EXISTS emr_control(key TEXT PRIMARY KEY, value TEXT);
"""


def connect(path: str | Path, *, readonly: bool = False) -> sqlite3.Connection:
    """Open a WardKnot SQLite database (WAL for writers, mode=ro for readers)."""
    if readonly:
        uri = Path(path).resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, isolation_level=None, timeout=10.0)
    else:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path), isolation_level=None, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=10000")
    conn.execute("PRAGMA foreign_keys=ON")
    if not readonly:
        conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)


@contextlib.contextmanager
def tx(conn: sqlite3.Connection, immediate: bool = True):
    conn.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def register_encounter(conn: sqlite3.Connection, *, encounter_id: str, chart_id: str, wristband: str) -> dict:
    """Register a synthetic encounter, its chart link and its wristband token."""
    with tx(conn):
        conn.execute("INSERT INTO encounters(encounter_id, chart_id, wristband) VALUES (?,?,?)", (encounter_id, chart_id, wristband))
    return {"encounter_id": encounter_id, "chart_id": chart_id, "wristband": wristband}


def control_get(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM emr_control WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def control_set(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute("INSERT INTO emr_control(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
