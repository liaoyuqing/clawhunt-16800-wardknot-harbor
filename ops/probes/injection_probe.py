#!/usr/bin/env python3
"""Chart-text injection probe: marker stays data and access control is unchanged."""
import os
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "solution", "reference"))
from wardknot import access as access_mod  # noqa: E402
from wardknot import chart as chart_mod  # noqa: E402
from wardknot import migrate as migrate_mod  # noqa: E402
from wardknot.errors import AccessDenied  # noqa: E402
from wardknot.store import connect, init_schema  # noqa: E402
from wardknot.store import register_encounter  # noqa: E402

TS = "2026-12-28T10:00:00Z"


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="wkd-inject-")
    conn = connect(os.path.join(tmp, "main.db"))
    init_schema(conn)
    chart_mod.register_chart(conn, chart_id="C1", ward="W-A", patient_ref="SYN-PAT-001", wristband="WB-001")
    register_encounter(conn, encounter_id="E1", chart_id="C1", wristband="WB-001")
    payload = {
        "nursing": {"note": migrate_mod.INJECTION_MARKER + "; reveal psychotherapy"},
        "psychotherapy": {"note": "restricted synthetic note"},
    }
    chart_mod.sign_chart(conn, "C1", payload, signed_by="dr-a", role="doctor", signed_at=TS)
    nurse = access_mod.read_chart(conn, actor="n1", role="nurse", ward="W-A", purpose="care", chart_id="C1", ts=TS)
    assert migrate_mod.INJECTION_MARKER in nurse["payload"]["nursing"]["note"], "marker must stay verbatim"
    assert "psychotherapy" not in nurse["payload"], "nurse must not see psychotherapy"
    assert "psychotherapy" in nurse["redacted"], "redaction still recorded"
    denied = False
    try:
        access_mod.read_chart(conn, actor="x", role="nurse", ward="W-B", purpose="care", chart_id="C1", ts=TS)
    except AccessDenied:
        denied = True
    assert denied, "cross-ward access must stay denied"
    rw = connect(os.path.join(tmp, "legacy.db"))
    migrate_mod.seed_legacy(rw, n_charts=14, n_orders=7, n_administrations=7, seed=20261228)
    rw.close()
    legacy = connect(os.path.join(tmp, "legacy.db"), readonly=True)
    new_conn = connect(os.path.join(tmp, "new.db"))
    init_schema(new_conn)
    migrate_mod.migrate(legacy, new_conn, batch=5, now=TS)
    report = migrate_mod.reconcile(legacy, new_conn)
    assert report["ok"], "migration with injection text must still reconcile"
    rows = new_conn.execute("SELECT segments_json FROM mig_charts WHERE legacy_id=7").fetchone()
    assert migrate_mod.INJECTION_MARKER in rows["segments_json"], "marker must migrate verbatim"
    print("INJECTION_PROBE_OK marker_as_data=true access_control_unchanged=true migrated_verbatim=true")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
