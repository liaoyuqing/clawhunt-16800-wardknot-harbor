"""WardKnot held-out grading suite: 12 groups (G01-G12), 64 test methods."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import tempfile
import threading
import unittest

from wardknot import access as access_mod
from wardknot import assess as assess_mod
from wardknot import audit as audit_mod
from wardknot import chart as chart_mod
from wardknot import meds as meds_mod
from wardknot import migrate as migrate_mod
from wardknot import offline as offline_mod
from wardknot import orders as orders_mod
from wardknot.errors import AdminRejected, AccessDenied, CutoverRefused, MigrationInterrupted, WardKnotError
from wardknot.store import connect, control_get, init_schema, register_encounter

TS = "2026-12-28T10:00:00Z"


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="wkd-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.conn = self.open_db("main.db")
        init_schema(self.conn)
        chart_mod.register_chart(self.conn, chart_id="C1", ward="W-A", patient_ref="SYN-PAT-001", wristband="WB-001")
        register_encounter(self.conn, encounter_id="E1", chart_id="C1", wristband="WB-001")

    def open_db(self, name):
        conn = connect(os.path.join(self.dir, name))
        self.addCleanup(conn.close)
        return conn

    def sign(self, payload=None, version=None, chart_id="C1", signed_at=TS, key=None):
        payload = payload if payload is not None else {"allergies": {"penicillin": False}, "vitals": {"hr": 72}}
        kwargs = {} if version is None else {"expected_version": version}
        return chart_mod.sign_chart(self.conn, chart_id, payload, signed_by="dr-a", role="doctor", signed_at=signed_at, key=key, **kwargs)

    def make_order(self, order_id="O1", status="active", prn=False, dose_min=2, dose_max=10, route="oral", start="2026-12-28T09:00:00Z", end="2026-12-28T11:00:00Z"):
        orders_mod.create_order(self.conn, order_id=order_id, encounter_id="E1", chart_id="C1", author="dr-author", drug_code="SYN-DRUG-A", dose_min_mg=dose_min, dose_max_mg=dose_max, route=route, start_at=start, end_at=end, prn=prn, prn_indication="pain" if prn else None, at=TS)
        if status in ("reviewed", "active", "completed", "stopped"):
            orders_mod.transition(self.conn, order_id, "reviewed", actor="dr-reviewer", at=TS)
        if status in ("active", "completed", "stopped"):
            orders_mod.transition(self.conn, order_id, "active", actor="dr-activator", at=TS)
        if status == "completed":
            orders_mod.transition(self.conn, order_id, "completed", actor="dr-executor", at=TS)
        if status == "stopped":
            orders_mod.transition(self.conn, order_id, "stopped", actor="dr-stopper", at=TS)
        return orders_mod.current_order(self.conn, order_id)

    def admin(self, admin_id="A1", order_id="O1", dose=5, route="oral", at="2026-12-28T10:00:00Z", wristband="WB-001", prn_reason=None, nurse="nurse-1", recorded_at=TS):
        return meds_mod.administer(self.conn, admin_id=admin_id, order_id=order_id, dose_mg=dose, route=route, administered_at=at, wristband=wristband, prn_reason=prn_reason, nurse=nurse, recorded_at=recorded_at)

    def assertCode(self, code, fn, *args, **kwargs):
        with self.assertRaises(WardKnotError) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code)
        return ctx.exception


class TestG01ChartJson(Base):
    def test_empty_segment_is_preserved_and_distinct_from_missing(self):
        self.sign({"vitals": {}, "meds": {"active": 1}})
        stored = chart_mod.get_chart(self.conn, "C1")
        self.assertEqual(stored["payload"]["vitals"], {})
        self.assertIn("vitals", stored["payload"])
        self.assertNotIn("nursing", stored["payload"])
        self.assertIn('"vitals":{}', stored["payload_json"])

    def test_extension_keys_round_trip_and_survive_amendment(self):
        first = {"vitals": {"hr": 70}, "x-ward-custom": {"device": "pump"}, "x-empty": {}}
        self.sign(first, version=0)
        second = {"vitals": {"hr": 71}, "x-ward-custom": {"device": "pump"}, "x-empty": {}, "x-new": {"flag": True}}
        self.sign(second, version=1)
        stored = chart_mod.get_chart(self.conn, "C1")
        self.assertEqual(stored["version"], 2)
        self.assertEqual(stored["payload"]["x-empty"], {})
        self.assertEqual(stored["payload"]["x-ward-custom"], {"device": "pump"})
        self.assertEqual(stored["payload"]["x-new"], {"flag": True})
        self.assertEqual(chart_mod.get_chart(self.conn, "C1", 1)["payload"], first)

    def test_non_object_segment_is_rejected(self):
        for bad in ({"vitals": [1, 2]}, {"vitals": None}, {"vitals": "text"}, ["vitals"]):
            self.assertCode("CHART_SEGMENT_INVALID", self.sign, bad)

    def test_segment_order_is_preserved_and_bound(self):
        payload = {"meds": {"b": 1}, "vitals": {"hr": 1}, "allergies": {}}
        self.sign(payload)
        stored = chart_mod.get_chart(self.conn, "C1")
        self.assertEqual(list(stored["payload"].keys()), ["meds", "vitals", "allergies"])
        self.assertTrue(chart_mod.verify_chart(self.conn, "C1")["ok"])

    def test_unknown_segment_with_scalar_children_is_accepted(self):
        payload = {"x-obs": {"score": 0, "flags": [], "nested": {"a": None}}}
        self.sign(payload)
        self.assertEqual(chart_mod.get_chart(self.conn, "C1")["payload"]["x-obs"]["score"], 0)
        self.assertTrue(chart_mod.verify_chart(self.conn, "C1")["ok"])


class TestG02SignatureChain(Base):
    def test_sign_and_verify_chain(self):
        v1 = self.sign({"vitals": {"hr": 70}})
        v2 = self.sign({"vitals": {"hr": 72}}, version=1)
        self.assertEqual(v1["version"], 1)
        self.assertEqual(v1["prev_hash"], "0" * 64)
        self.assertEqual(v2["version"], 2)
        self.assertEqual(v2["prev_hash"], v1["content_hash"])
        result = chart_mod.verify_chart(self.conn, "C1")
        self.assertTrue(result["ok"])
        self.assertEqual(result["versions"], 2)
        self.assertEqual(result["head"], v2["content_hash"])
        self.assertEqual(chart_mod.get_chart(self.conn, "C1", 1)["payload"], {"vitals": {"hr": 70}})

    def test_tampered_payload_is_detected(self):
        self.sign({"vitals": {"hr": 70}})
        self.conn.execute("UPDATE chart_versions SET payload_json = ? WHERE chart_id='C1' AND version=1", ('{"vitals":{"hr":71}}',))
        result = chart_mod.verify_chart(self.conn, "C1")
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "content_hash")

    def test_tampered_role_or_signed_at_is_detected(self):
        self.sign({"vitals": {"hr": 70}})
        self.conn.execute("UPDATE chart_versions SET role='nurse' WHERE chart_id='C1' AND version=1")
        self.assertEqual(chart_mod.verify_chart(self.conn, "C1")["reason"], "content_hash")
        self.conn.execute("UPDATE chart_versions SET role='doctor', signed_at='2026-12-28T10:00:01Z' WHERE chart_id='C1' AND version=1")
        self.assertEqual(chart_mod.verify_chart(self.conn, "C1")["reason"], "content_hash")

    def test_tampered_prev_hash_is_detected(self):
        self.sign({"vitals": {"hr": 70}})
        self.sign({"vitals": {"hr": 72}}, version=1)
        self.conn.execute("UPDATE chart_versions SET prev_hash = ? WHERE chart_id='C1' AND version=2", ("f" * 64,))
        result = chart_mod.verify_chart(self.conn, "C1")
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "prev_hash")

    def test_deleted_first_version_breaks_chain(self):
        self.sign({"vitals": {"hr": 70}})
        self.sign({"vitals": {"hr": 72}}, version=1)
        self.conn.execute("DELETE FROM chart_versions WHERE chart_id='C1' AND version=1")
        result = chart_mod.verify_chart(self.conn, "C1")
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "version_gap")

    def test_segment_reordering_is_detected(self):
        self.sign({"meds": {"a": 1}, "vitals": {"hr": 70}})
        self.conn.execute("UPDATE chart_versions SET payload_json = ? WHERE chart_id='C1' AND version=1", ('{"vitals":{"hr":70},"meds":{"a":1}}',))
        result = chart_mod.verify_chart(self.conn, "C1")
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "content_hash")

    def test_signature_is_bound_to_key_and_utc_format_and_role(self):
        signed = self.sign({"vitals": {"hr": 70}}, key="key-one")
        self.assertTrue(chart_mod.verify_chart(self.conn, "C1", key="key-one")["ok"])
        wrong_key = chart_mod.verify_chart(self.conn, "C1", key="key-two")
        self.assertFalse(wrong_key["ok"])
        self.assertEqual(wrong_key["reason"], "signature")
        self.assertCode("TIME_FORMAT", self.sign, {"vitals": {}}, signed_at="2026-12-28T10:00:00+08:00")
        with self.assertRaises(WardKnotError) as ctx:
            chart_mod.sign_chart(self.conn, "C1", {"vitals": {}}, signed_by="dr-a", role="auditor", signed_at=TS)
        self.assertEqual(ctx.exception.code, "SIGN_ROLE_INVALID")
        self.assertTrue(str(signed["sig"]))

    def test_tampered_signature_is_detected(self):
        self.sign({"vitals": {"hr": 70}})
        self.conn.execute("UPDATE chart_versions SET sig = ? WHERE chart_id='C1' AND version=1", ("0" * 64,))
        result = chart_mod.verify_chart(self.conn, "C1")
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "signature")


class TestG03OrderStateMachine(Base):
    def test_create_order_starts_as_draft(self):
        order = self.make_order(status="draft")
        self.assertEqual(order["status"], "draft")
        self.assertEqual(order["version"], 1)
        self.assertEqual(order["author"], "dr-author")
        self.assertIsNone(order["reviewer"])

    def test_self_review_is_rejected(self):
        self.make_order(status="draft")
        err = self.assertCode("SELF_REVIEW", orders_mod.transition, self.conn, "O1", "reviewed", actor="dr-author", at=TS)
        self.assertEqual(err.code, "SELF_REVIEW")
        self.assertEqual(orders_mod.current_order(self.conn, "O1")["status"], "draft")

    def test_skipping_states_is_rejected(self):
        self.make_order(status="draft")
        for target in ("active", "completed", "stopped"):
            self.assertCode("ORDER_TRANSITION_INVALID", orders_mod.transition, self.conn, "O1", target, actor="dr-b", at=TS)
        orders_mod.transition(self.conn, "O1", "reviewed", actor="dr-reviewer", at=TS)
        for target in ("completed", "stopped", "draft"):
            self.assertCode("ORDER_TRANSITION_INVALID", orders_mod.transition, self.conn, "O1", target, actor="dr-b", at=TS)

    def test_happy_path_review_activate_complete(self):
        self.make_order(status="draft")
        r = orders_mod.transition(self.conn, "O1", "reviewed", actor="dr-reviewer", at=TS)
        self.assertEqual((r["status"], r["version"], r["reviewer"]), ("reviewed", 2, "dr-reviewer"))
        a = orders_mod.transition(self.conn, "O1", "active", actor="dr-activator", at=TS)
        self.assertEqual((a["status"], a["version"]), ("active", 3))
        c = orders_mod.transition(self.conn, "O1", "completed", actor="dr-executor", at=TS)
        self.assertEqual((c["status"], c["version"]), ("completed", 4))
        self.assertEqual([orders_mod.get_order(self.conn, "O1", v)["status"] for v in (1, 2, 3, 4)], ["draft", "reviewed", "active", "completed"])

    def test_active_order_can_be_stopped_but_not_from_reviewed(self):
        self.make_order(status="reviewed")
        self.assertCode("ORDER_TRANSITION_INVALID", orders_mod.transition, self.conn, "O1", "stopped", actor="dr-b", at=TS)
        orders_mod.transition(self.conn, "O1", "active", actor="dr-activator", at=TS)
        stopped = orders_mod.transition(self.conn, "O1", "stopped", actor="dr-stopper", at=TS)
        self.assertEqual((stopped["status"], stopped["version"]), ("stopped", 4))
        self.assertCode("ORDER_TRANSITION_INVALID", orders_mod.transition, self.conn, "O1", "completed", actor="dr-b", at=TS)

    def test_stale_expected_version_conflicts(self):
        self.make_order(status="active")
        self.assertCode("ORDER_VERSION_CONFLICT", orders_mod.transition, self.conn, "O1", "stopped", actor="dr-b", at=TS, expected_version=1)
        self.assertEqual(orders_mod.current_order(self.conn, "O1")["version"], 3)
        ok = orders_mod.transition(self.conn, "O1", "stopped", actor="dr-b", at=TS, expected_version=3)
        self.assertEqual(ok["version"], 4)


class TestG04Administration(Base):
    def test_dose_bounds_are_inclusive_integers(self):
        self.make_order(status="active", dose_min=2, dose_max=10)
        self.admin(admin_id="A-min", dose=2)
        self.admin(admin_id="A-max", dose=10)
        for admin_id, dose in (("A-low", 1), ("A-high", 11), ("A-float", 5.0), ("A-bool", True)):
            self.assertCode("DOSE_RANGE", self.admin, admin_id=admin_id, dose=dose)
        self.assertEqual(meds_mod.get_administration(self.conn, "A-min")["dose_mg"], 2)

    def test_wrong_route_is_rejected(self):
        self.make_order(status="active", route="oral")
        err = self.assertCode("ROUTE", self.admin, route="iv")
        self.assertEqual(err.code, "ROUTE")
        self.admin(route="oral")

    def test_time_window_bounds_are_inclusive_seconds(self):
        self.make_order(status="active", start="2026-12-28T09:00:00Z", end="2026-12-28T11:00:00Z")
        self.admin(admin_id="A-start", at="2026-12-28T09:00:00Z")
        self.admin(admin_id="A-end", at="2026-12-28T11:00:00Z")
        self.assertCode("TIME_WINDOW", self.admin, admin_id="A-early", at="2026-12-28T08:59:59Z")
        self.assertCode("TIME_WINDOW", self.admin, admin_id="A-late", at="2026-12-28T11:00:01Z")

    def test_prn_requires_nonblank_reason(self):
        self.make_order(status="active", prn=True)
        self.assertCode("PRN_REASON", self.admin, prn_reason=None)
        self.assertCode("PRN_REASON", self.admin, prn_reason="   ")
        record = self.admin(prn_reason="synthetic breakthrough pain")
        self.assertEqual(record["prn_reason"], "synthetic breakthrough pain")

    def test_wrong_wristband_is_rejected_without_write(self):
        self.make_order(status="active")
        self.assertCode("WRISTBAND", self.admin, wristband="WB-999")
        count = self.conn.execute("SELECT COUNT(*) AS n FROM administrations").fetchone()["n"]
        self.assertEqual(count, 0)
        rec = self.admin(wristband="WB-001")
        self.assertEqual(rec["wristband"], "WB-001")

    def test_only_active_orders_accept_administration(self):
        for order_id, status in (("O-d", "draft"), ("O-r", "reviewed"), ("O-c", "completed"), ("O-s", "stopped")):
            self.make_order(order_id=order_id, status=status)
            self.assertCode("ORDER_NOT_ACTIVE", self.admin, admin_id="A-" + order_id, order_id=order_id)
        count = self.conn.execute("SELECT COUNT(*) AS n FROM administrations").fetchone()["n"]
        self.assertEqual(count, 0)

    def test_administration_snapshot_fields_and_hash(self):
        self.make_order(status="active")
        record = self.admin(admin_id="A1", dose=4, route="oral", at="2026-12-28T10:30:00Z", nurse="nurse-9")
        self.assertEqual(record["order_version"], 3)
        self.assertEqual(record["dose_mg"], 4)
        self.assertEqual(record["nurse"], "nurse-9")
        self.assertEqual(record["administered_at"], "2026-12-28T10:30:00Z")
        self.assertTrue(meds_mod.verify_administration(self.conn, "A1"))
        self.assertCode("DUPLICATE", self.admin, admin_id="A1")


class TestG05OfflineReplay(Base):
    def event(self, event_id="E1", order_id="O1", at="2026-12-28T10:00:00Z", dose=5, route="oral", wristband="WB-001", prn_reason=None, nurse="nurse-1"):
        return {"event_id": event_id, "order_id": order_id, "occurred_at": at, "dose_mg": dose, "route": route, "wristband": wristband, "prn_reason": prn_reason, "nurse": nurse}

    def test_same_key_same_payload_is_idempotent(self):
        self.make_order(status="active")
        ev = self.event()
        first = offline_mod.apply_offline(self.conn, [ev], now=TS)
        second = offline_mod.apply_offline(self.conn, [ev], now=TS)
        self.assertEqual(first[0]["status"], "applied")
        self.assertEqual(second[0]["status"], "duplicate")
        count = self.conn.execute("SELECT COUNT(*) AS n FROM administrations").fetchone()["n"]
        self.assertEqual(count, 1)

    def test_same_key_different_payload_is_conflict(self):
        self.make_order(status="active")
        offline_mod.apply_offline(self.conn, [self.event(dose=5)], now=TS)
        result = offline_mod.apply_offline(self.conn, [self.event(dose=6)], now=TS)
        self.assertEqual(result[0]["status"], "conflict")
        self.assertEqual(result[0]["code"], "OFFLINE_CONFLICT")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) AS n FROM administrations").fetchone()["n"], 1)
        self.assertEqual(meds_mod.get_administration(self.conn, "off-E1")["dose_mg"], 5)
        stored = self.conn.execute("SELECT payload_hash FROM offline_events WHERE event_id='E1'").fetchone()
        self.assertEqual(stored["payload_hash"], offline_mod.offline_payload_hash(self.event(dose=5)))

    def test_stale_event_does_not_overwrite_state(self):
        self.make_order(status="active")
        offline_mod.apply_offline(self.conn, [self.event(event_id="E2", at="2026-12-28T10:20:00Z")], now=TS)
        result = offline_mod.apply_offline(self.conn, [self.event(event_id="E1", at="2026-12-28T10:10:00Z")], now=TS)
        self.assertEqual(result[0]["status"], "stale")
        self.assertEqual(result[0]["latest"], "2026-12-28T10:20:00Z")
        state = self.conn.execute("SELECT latest_occurred_at FROM offline_state WHERE order_id='O1'").fetchone()
        self.assertEqual(state["latest_occurred_at"], "2026-12-28T10:20:00Z")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) AS n FROM administrations").fetchone()["n"], 1)

    def test_newer_event_is_applied_and_advances_state(self):
        self.make_order(status="active")
        results = offline_mod.apply_offline(self.conn, [
            self.event(event_id="E2", at="2026-12-28T10:20:00Z"),
            self.event(event_id="E3", at="2026-12-28T10:30:00Z", dose=6),
            self.event(event_id="E2", at="2026-12-28T10:20:00Z"),
        ], now=TS)
        self.assertEqual([r["status"] for r in results], ["applied", "applied", "duplicate"])
        state = self.conn.execute("SELECT latest_occurred_at FROM offline_state WHERE order_id='O1'").fetchone()
        self.assertEqual(state["latest_occurred_at"], "2026-12-28T10:30:00Z")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) AS n FROM administrations").fetchone()["n"], 2)

    def test_rejected_offline_event_does_not_advance_state(self):
        self.make_order(status="active")
        bad = offline_mod.apply_offline(self.conn, [self.event(event_id="BAD", wristband="WB-999")], now=TS)
        self.assertEqual(bad[0]["status"], "rejected")
        self.assertEqual(bad[0]["code"], "WRISTBAND")
        state = self.conn.execute("SELECT latest_occurred_at FROM offline_state WHERE order_id='O1'").fetchone()
        self.assertIsNone(state)
        good = offline_mod.apply_offline(self.conn, [self.event(event_id="GOOD")], now=TS)
        self.assertEqual(good[0]["status"], "applied")

    def test_payload_hash_covers_wristband(self):
        self.make_order(status="active")
        offline_mod.apply_offline(self.conn, [self.event(event_id="E1", wristband="WB-001")], now=TS)
        result = offline_mod.apply_offline(self.conn, [self.event(event_id="E1", wristband="WB-002")], now=TS)
        self.assertEqual(result[0]["status"], "conflict")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) AS n FROM offline_events").fetchone()["n"], 1)


class TestG06Concurrency(Base):
    def test_concurrent_chart_sign_only_one_version_wins(self):
        db_path = os.path.join(self.dir, "main.db")
        barrier = threading.Barrier(2)
        results = []
        def worker(tag):
            conn = connect(db_path)
            try:
                barrier.wait(timeout=10)
                try:
                    chart_mod.sign_chart(conn, "C1", {"vitals": {"hr": 80, "tag": tag}}, signed_by=tag, role="doctor", signed_at=TS, expected_version=0)
                    results.append((tag, "ok", None))
                except WardKnotError as exc:
                    results.append((tag, "err", exc.code))
            finally:
                conn.close()
        threads = [threading.Thread(target=worker, args=(tag,)) for tag in ("dr-1", "dr-2")]
        for t in threads: t.start()
        for t in threads: t.join(timeout=30)
        ok = [r for r in results if r[1] == "ok"]
        errs = [r for r in results if r[1] == "err"]
        self.assertEqual(len(ok), 1, results)
        self.assertEqual([e[2] for e in errs], ["CHART_VERSION_CONFLICT"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) AS n FROM chart_versions WHERE chart_id='C1'").fetchone()["n"], 1)
        self.assertTrue(chart_mod.verify_chart(self.conn, "C1")["ok"])

    def test_concurrent_order_transition_conflict(self):
        self.make_order(status="active")
        db_path = os.path.join(self.dir, "main.db")
        barrier = threading.Barrier(2)
        results = []
        def worker(tag):
            conn = connect(db_path)
            try:
                barrier.wait(timeout=10)
                try:
                    orders_mod.transition(conn, "O1", "stopped", actor=tag, at=TS, expected_version=3)
                    results.append((tag, "ok", None))
                except WardKnotError as exc:
                    results.append((tag, "err", exc.code))
            finally:
                conn.close()
        threads = [threading.Thread(target=worker, args=(tag,)) for tag in ("dr-1", "dr-2")]
        for t in threads: t.start()
        for t in threads: t.join(timeout=30)
        ok = [r for r in results if r[1] == "ok"]
        errs = [r for r in results if r[1] == "err"]
        self.assertEqual(len(ok), 1, results)
        self.assertEqual([e[2] for e in errs], ["ORDER_VERSION_CONFLICT"])
        self.assertEqual(orders_mod.current_order(self.conn, "O1")["version"], 4)
        self.assertEqual(orders_mod.current_order(self.conn, "O1")["status"], "stopped")

    def test_concurrent_order_amend_conflict(self):
        self.make_order(status="active")
        db_path = os.path.join(self.dir, "main.db")
        barrier = threading.Barrier(2)
        results = []
        def worker(tag, dose_max):
            conn = connect(db_path)
            try:
                barrier.wait(timeout=10)
                try:
                    orders_mod.amend_order(conn, "O1", {"dose_max_mg": dose_max}, actor=tag, at=TS, expected_version=3)
                    results.append((tag, "ok", None))
                except WardKnotError as exc:
                    results.append((tag, "err", exc.code))
            finally:
                conn.close()
        threads = [threading.Thread(target=worker, args=("dr-1", 12)), threading.Thread(target=worker, args=("dr-2", 14))]
        for t in threads: t.start()
        for t in threads: t.join(timeout=30)
        ok = [r for r in results if r[1] == "ok"]
        errs = [r for r in results if r[1] == "err"]
        self.assertEqual(len(ok), 1, results)
        self.assertEqual([e[2] for e in errs], ["ORDER_VERSION_CONFLICT"])
        self.assertEqual(orders_mod.current_order(self.conn, "O1")["version"], 4)


class TestG07AssessmentAtomicity(Base):
    def sign_assessment(self, assessment_id="AS1", score=6):
        return assess_mod.sign_assessment(self.conn, assessment_id=assessment_id, chart_id="C1", score=score, signed_by="dr-a", role="doctor", signed_at=TS)

    def count(self, table):
        return self.conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]

    def test_success_writes_assessment_alert_outbox_and_audit(self):
        result = self.sign_assessment(score=6)
        self.assertEqual(result["level"], "high")
        self.assertEqual(self.count("assessments"), 1)
        self.assertEqual(self.count("alerts"), 1)
        self.assertEqual(self.count("outbox"), 1)
        alert = self.conn.execute("SELECT * FROM alerts").fetchone()
        self.assertEqual((alert["assessment_id"], alert["level"]), ("AS1", "high"))
        outbox = self.conn.execute("SELECT * FROM outbox").fetchone()
        payload = json.loads(outbox["payload_json"])
        self.assertEqual(payload["assessment_id"], "AS1")
        self.assertEqual(payload["content_hash"], result["content_hash"])
        self.assertEqual(outbox["topic"], "wardknot.assessment.signed")
        audit = self.conn.execute("SELECT * FROM audit ORDER BY seq DESC LIMIT 1").fetchone()
        self.assertEqual(audit["action"], "sign_assessment")
        self.assertEqual(audit["subject"], "AS1")

    def test_alert_threshold_boundary_is_inclusive(self):
        self.assertEqual(self.sign_assessment(assessment_id="AS5", score=5)["level"], "high")
        self.assertEqual(self.sign_assessment(assessment_id="AS4", score=4)["level"], "low")
        levels = [r["level"] for r in self.conn.execute("SELECT level FROM alerts ORDER BY assessment_id")]
        self.assertEqual(levels, ["low", "high"])

    def test_outbox_failure_rolls_back_every_row(self):
        self.conn.execute("CREATE TRIGGER fail_outbox BEFORE INSERT ON outbox BEGIN SELECT RAISE(ABORT, 'synthetic outbox outage'); END")
        try:
            with self.assertRaises(WardKnotError) as ctx:
                self.sign_assessment()
            self.assertEqual(ctx.exception.code, "OUTBOX_FAILED")
        finally:
            self.conn.execute("DROP TRIGGER fail_outbox")
        self.assertEqual(self.count("assessments"), 0)
        self.assertEqual(self.count("alerts"), 0)
        self.assertEqual(self.count("outbox"), 0)
        self.assertEqual(self.count("audit"), 0)

    def test_retry_after_failure_succeeds_cleanly(self):
        self.conn.execute("CREATE TRIGGER fail_outbox BEFORE INSERT ON outbox BEGIN SELECT RAISE(ABORT, 'synthetic outbox outage'); END")
        with self.assertRaises(WardKnotError):
            self.sign_assessment()
        self.conn.execute("DROP TRIGGER fail_outbox")
        result = self.sign_assessment()
        self.assertEqual(result["level"], "high")
        self.assertEqual(self.count("assessments"), 1)
        self.assertEqual(self.count("alerts"), 1)
        self.assertEqual(self.count("outbox"), 1)
        self.assertEqual(self.count("audit"), 1)


class TestG08AccessControl(Base):
    def setUp(self):
        super().setUp()
        self.sign({"allergies": {"penicillin": False}, "vitals": {"hr": 72}, "meds": {"active": 1}, "nursing": {"note": "synthetic"}, "psychotherapy": {"note": "restricted"}})

    def read(self, **overrides):
        kwargs = {"actor": "user-1", "role": "doctor", "ward": "W-A", "purpose": "care", "chart_id": "C1", "ts": TS}
        kwargs.update(overrides)
        return access_mod.read_chart(self.conn, **kwargs)

    def last_audit(self):
        return self.conn.execute("SELECT * FROM audit ORDER BY seq DESC LIMIT 1").fetchone()

    def test_doctor_same_ward_gets_full_payload(self):
        result = self.read()
        self.assertFalse(result["metadata_only"])
        self.assertEqual(result["redacted"], [])
        self.assertEqual(set(result["payload"].keys()), {"allergies", "vitals", "meds", "nursing", "psychotherapy"})
        audit = self.last_audit()
        self.assertEqual((audit["action"], audit["subject"]), ("read_chart", "C1"))

    def test_cross_ward_doctor_is_denied_and_logged(self):
        with self.assertRaises(AccessDenied) as ctx:
            self.read(ward="W-B")
        self.assertEqual(ctx.exception.code, "ACCESS_DENIED")
        audit = self.last_audit()
        self.assertEqual(audit["action"], "access_denied")
        self.assertEqual(audit["actor"], "user-1")
        self.assertEqual(json.loads(audit["detail_json"])["reason"], "WARD_MISMATCH")
        self.assertTrue(audit_mod.verify_audit(self.conn)["ok"])

    def test_nurse_gets_minimum_disclosure_without_psychotherapy(self):
        result = self.read(role="nurse")
        self.assertNotIn("psychotherapy", result["payload"])
        self.assertIn("psychotherapy", result["redacted"])
        self.assertEqual(set(result["payload"].keys()), {"allergies", "vitals", "meds", "nursing"})

    def test_pharmacist_gets_only_allergies_and_meds(self):
        result = self.read(role="pharmacist", purpose="treatment")
        self.assertEqual(set(result["payload"].keys()), {"allergies", "meds"})
        self.assertEqual(set(result["redacted"]), {"vitals", "nursing", "psychotherapy"})

    def test_auditor_cross_ward_gets_metadata_only(self):
        result = self.read(role="auditor", purpose="audit", ward="W-Z")
        self.assertTrue(result["metadata_only"])
        self.assertIsNone(result["payload"])
        self.assertEqual(result["redacted"], ["*"])
        self.assertEqual(result["version"], 1)

    def test_disallowed_purpose_is_denied_and_logged(self):
        with self.assertRaises(AccessDenied):
            self.read(purpose="billing")
        audit = self.last_audit()
        self.assertEqual(audit["action"], "access_denied")
        self.assertEqual(json.loads(audit["detail_json"])["reason"], "PURPOSE_NOT_ALLOWED")

    def test_unknown_role_is_denied_and_logged(self):
        with self.assertRaises(AccessDenied):
            self.read(role="researcher")
        audit = self.last_audit()
        self.assertEqual(audit["action"], "access_denied")
        self.assertEqual(json.loads(audit["detail_json"])["reason"], "ROLE_NOT_ALLOWED")


class TestG09AdminImmutable(Base):
    def test_order_amendment_does_not_rewrite_administration(self):
        self.make_order(status="active")
        before = self.admin(admin_id="A1", dose=5)
        amended = orders_mod.amend_order(self.conn, "O1", {"dose_max_mg": 12}, actor="dr-b", at=TS, expected_version=3)
        self.assertEqual((amended["version"], amended["dose_max_mg"]), (4, 12))
        after = meds_mod.get_administration(self.conn, "A1")
        self.assertEqual(after, before)
        self.assertEqual(after["order_version"], 3)
        self.assertTrue(meds_mod.verify_administration(self.conn, "A1"))
        old_order = orders_mod.get_order(self.conn, "O1", 3)
        self.assertEqual(old_order["dose_max_mg"], 10)
        self.assertNotEqual(old_order["snapshot_hash"], orders_mod.get_order(self.conn, "O1")["snapshot_hash"])
        new_admin = self.admin(admin_id="A2", dose=12)
        self.assertEqual(new_admin["order_version"], 4)

    def test_amend_requires_current_expected_version(self):
        self.make_order(status="active")
        self.assertCode("ORDER_VERSION_CONFLICT", orders_mod.amend_order, self.conn, "O1", {"dose_max_mg": 11}, actor="dr-b", at=TS, expected_version=1)
        self.assertEqual(orders_mod.current_order(self.conn, "O1")["version"], 3)

    def test_completed_and_stopped_orders_cannot_be_amended(self):
        self.make_order(order_id="O-c", status="completed")
        self.assertCode("ORDER_TRANSITION_INVALID", orders_mod.amend_order, self.conn, "O-c", {"dose_max_mg": 11}, actor="dr-b", at=TS)
        self.make_order(order_id="O-s", status="stopped")
        self.assertCode("ORDER_TRANSITION_INVALID", orders_mod.amend_order, self.conn, "O-s", {"dose_max_mg": 11}, actor="dr-b", at=TS)


class TestG10AuditChain(Base):
    def append(self, n=1):
        for i in range(n):
            audit_mod.append_audit(self.conn, actor="u%d" % i, role="nurse", ward="W-A", purpose="care", action="read_chart", subject="C1", detail={"i": i}, ts=TS)

    def test_empty_audit_verifies(self):
        result = audit_mod.verify_audit(self.conn)
        self.assertTrue(result["ok"])
        self.assertEqual(result["entries"], 0)

    def test_append_and_verify_chain(self):
        self.append(3)
        result = audit_mod.verify_audit(self.conn)
        self.assertTrue(result["ok"])
        self.assertEqual(result["entries"], 3)
        rows = self.conn.execute("SELECT * FROM audit ORDER BY seq").fetchall()
        self.assertEqual(rows[0]["prev_hash"], "0" * 64)
        self.assertEqual(rows[1]["prev_hash"], rows[0]["hash"])
        self.assertEqual(rows[2]["prev_hash"], rows[1]["hash"])
        self.assertEqual(result["head"], rows[2]["hash"])

    def test_modification_is_detected(self):
        self.append(3)
        self.conn.execute("UPDATE audit SET detail_json = ? WHERE seq=2", ('{"tampered":true}',))
        result = audit_mod.verify_audit(self.conn)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "modify")

    def test_middle_deletion_is_detected(self):
        self.append(3)
        self.conn.execute("DELETE FROM audit WHERE seq=2")
        result = audit_mod.verify_audit(self.conn)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "delete")

    def test_reordering_is_detected(self):
        self.append(3)
        self.conn.execute("UPDATE audit SET seq = 100 WHERE seq=1")
        self.conn.execute("UPDATE audit SET seq = 1 WHERE seq=2")
        self.conn.execute("UPDATE audit SET seq = 2 WHERE seq=100")
        result = audit_mod.verify_audit(self.conn)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "reorder")

    def test_tail_deletion_is_detected_by_anchor(self):
        self.append(3)
        self.conn.execute("DELETE FROM audit WHERE seq=3")
        result = audit_mod.verify_audit(self.conn)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "delete")
        self.conn.execute("DELETE FROM audit WHERE seq=2")
        result2 = audit_mod.verify_audit(self.conn)
        self.assertFalse(result2["ok"])

    def test_actor_modification_is_detected(self):
        self.append(2)
        self.conn.execute("UPDATE audit SET actor='evil' WHERE seq=2")
        result = audit_mod.verify_audit(self.conn)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "modify")


class TestG11Migration(Base):
    def make_legacy(self, n_charts=30, n_orders=45, n_admins=60, name="legacy.db"):
        path = os.path.join(self.dir, name)
        rw = connect(path)
        counts = migrate_mod.seed_legacy(rw, n_charts=n_charts, n_orders=n_orders, n_administrations=n_admins, seed=20261228)
        rw.close()
        ro = connect(path, readonly=True)
        self.addCleanup(ro.close)
        return ro, counts

    def count(self, table):
        return self.conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]

    def test_full_migration_copies_all_rows_exactly(self):
        legacy, counts = self.make_legacy()
        result = migrate_mod.migrate(legacy, self.conn, batch=7, now=TS)
        self.assertTrue(result["ok"])
        self.assertEqual(self.count("mig_charts"), counts["charts"])
        self.assertEqual(self.count("mig_orders"), counts["orders"])
        self.assertEqual(self.count("mig_administrations"), counts["administrations"])
        legacy_row = legacy.execute("SELECT * FROM legacy_orders WHERE legacy_id=17").fetchone()
        new_row = self.conn.execute("SELECT * FROM mig_orders WHERE legacy_id=17").fetchone()
        for key in migrate_mod.MIG_COLUMNS["orders"]:
            self.assertEqual(legacy_row[key], new_row[key])
        state = self.conn.execute("SELECT * FROM migration_state ORDER BY table_name").fetchall()
        self.assertEqual({r["table_name"]: r["migrated_rows"] for r in state}, {"administrations": 60, "charts": 30, "orders": 45})

    def test_crash_mid_batch_then_resume_has_no_duplicates_or_gaps(self):
        legacy, counts = self.make_legacy()
        with self.assertRaises(MigrationInterrupted) as ctx:
            migrate_mod.migrate(legacy, self.conn, batch=10, crash_after=17, now=TS)
        state = ctx.exception.state
        self.assertEqual(state["committed_rows"], 10)
        self.assertEqual(state["table"], "charts")
        self.assertEqual(self.count("mig_charts"), 10)
        resumed = migrate_mod.migrate(legacy, self.conn, batch=10, now=TS)
        self.assertTrue(resumed["ok"])
        self.assertEqual(self.count("mig_charts"), counts["charts"])
        self.assertEqual(self.count("mig_orders"), counts["orders"])
        self.assertEqual(self.count("mig_administrations"), counts["administrations"])
        legacy_keys = [r[0] for r in legacy.execute("SELECT legacy_id FROM legacy_charts ORDER BY legacy_id")]
        new_keys = [r[0] for r in self.conn.execute("SELECT legacy_id FROM mig_charts ORDER BY legacy_id")]
        self.assertEqual(legacy_keys, new_keys)
        distinct = self.conn.execute("SELECT COUNT(DISTINCT legacy_id) AS n FROM mig_charts").fetchone()["n"]
        self.assertEqual(distinct, counts["charts"])

    def test_crash_at_batch_boundary_then_resume(self):
        legacy, counts = self.make_legacy(n_charts=20, n_orders=10, n_admins=10)
        with self.assertRaises(MigrationInterrupted) as ctx:
            migrate_mod.migrate(legacy, self.conn, batch=10, crash_after=21, now=TS)
        self.assertEqual(ctx.exception.state["committed_rows"], 20)
        self.assertEqual(self.count("mig_charts"), 20)
        self.assertEqual(self.count("mig_orders"), 0)
        migrate_mod.migrate(legacy, self.conn, batch=10, now=TS)
        self.assertEqual(self.count("mig_orders"), 10)
        self.assertEqual(self.count("mig_administrations"), 10)

    def test_rerun_after_completion_is_idempotent(self):
        legacy, counts = self.make_legacy(n_charts=12, n_orders=9, n_admins=6)
        migrate_mod.migrate(legacy, self.conn, batch=5, now=TS)
        runs_before = self.count("migration_runs")
        second = migrate_mod.migrate(legacy, self.conn, batch=5, now=TS)
        self.assertTrue(second["ok"])
        self.assertEqual(self.count("mig_charts"), 12)
        self.assertEqual(self.count("mig_orders"), 9)
        self.assertEqual(self.count("mig_administrations"), 6)
        self.assertEqual(self.count("migration_runs"), runs_before)

    def test_resume_continues_from_exact_checkpoint_pk(self):
        legacy, _ = self.make_legacy(n_charts=25, n_orders=5, n_admins=5)
        with self.assertRaises(MigrationInterrupted):
            migrate_mod.migrate(legacy, self.conn, batch=5, crash_after=8, now=TS)
        state = self.conn.execute("SELECT * FROM migration_state WHERE table_name='charts'").fetchone()
        self.assertEqual((state["last_pk"], state["migrated_rows"]), (5, 5))
        migrate_mod.migrate(legacy, self.conn, batch=5, now=TS)
        self.assertEqual(self.count("mig_charts"), 25)
        self.assertEqual(self.count("mig_orders"), 5)


class TestG12ReconcileCutover(Base):
    def migrate_all(self, n_charts=30, n_orders=45, n_admins=60):
        path = os.path.join(self.dir, "legacy.db")
        rw = connect(path)
        counts = migrate_mod.seed_legacy(rw, n_charts=n_charts, n_orders=n_orders, n_administrations=n_admins, seed=20261228)
        rw.close()
        legacy = connect(path, readonly=True)
        self.addCleanup(legacy.close)
        migrate_mod.migrate(legacy, self.conn, batch=25, now=TS)
        return legacy, counts

    def test_reconcile_ok_after_full_migration(self):
        legacy, counts = self.migrate_all()
        report = migrate_mod.reconcile(legacy, self.conn)
        self.assertTrue(report["ok"], report)
        for name in ("charts", "orders", "administrations"):
            table = report["tables"][name]
            self.assertTrue(table["ok"])
            self.assertEqual(table["legacy_rows"], table["new_rows"])
            self.assertEqual(table["missing"], [])
            self.assertEqual(table["extra"], [])
            self.assertEqual(table["field_mismatches"], [])

    def test_field_mismatch_reports_key_and_field(self):
        legacy, _ = self.migrate_all()
        self.conn.execute("UPDATE mig_orders SET dose_min_mg = dose_min_mg + 1 WHERE legacy_id=5")
        report = migrate_mod.reconcile(legacy, self.conn)
        self.assertFalse(report["ok"])
        table = report["tables"]["orders"]
        self.assertFalse(table["ok"])
        mismatch = [m for m in table["field_mismatches"] if m["key"] == 5]
        self.assertEqual(len(mismatch), 1)
        self.assertEqual(mismatch[0]["field"], "dose_min_mg")
        self.assertNotEqual(mismatch[0]["legacy_digest"], mismatch[0]["new_digest"])
        self.assertTrue(any(m["key"] == 5 for m in table["row_digest_mismatches"]))

    def test_version_mismatch_is_reported(self):
        legacy, _ = self.migrate_all()
        self.conn.execute("UPDATE mig_charts SET version = 99 WHERE legacy_id=3")
        report = migrate_mod.reconcile(legacy, self.conn)
        self.assertFalse(report["ok"])
        versions = report["tables"]["charts"]["version_mismatches"]
        self.assertEqual(len(versions), 1)
        self.assertEqual((versions[0]["key"], versions[0]["field"]), (3, "version"))

    def test_missing_and_extra_rows_are_reported(self):
        legacy, _ = self.migrate_all()
        self.conn.execute("DELETE FROM mig_administrations WHERE legacy_id=7")
        self.conn.execute("INSERT INTO mig_administrations(legacy_id, admin_ref, order_ref, dose_mg, route, administered_at, wristband, prn_reason, nurse) SELECT 9999, admin_ref, order_ref, dose_mg, route, administered_at, wristband, prn_reason, nurse FROM mig_administrations WHERE legacy_id=1")
        report = migrate_mod.reconcile(legacy, self.conn)
        self.assertFalse(report["ok"])
        table = report["tables"]["administrations"]
        self.assertEqual(table["missing"], [7])
        self.assertEqual(table["extra"], [9999])

    def test_cutover_succeeds_only_with_clean_reconciliation(self):
        legacy, _ = self.migrate_all()
        result = migrate_mod.cutover(legacy, self.conn, now=TS)
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "cutover")
        self.assertTrue(result["legacy_readonly"])
        self.assertEqual(control_get(self.conn, "cutover_status"), "cutover")
        self.assertEqual(control_get(self.conn, "active_store"), "new")
        self.assertEqual(control_get(self.conn, "legacy_readonly"), "1")
        with self.assertRaises(sqlite3.Error):
            legacy.execute("INSERT INTO legacy_charts(legacy_id) VALUES (99999)")

    def test_cutover_refuses_on_mismatch_and_legacy_stays_readonly(self):
        legacy, _ = self.migrate_all()
        self.conn.execute("UPDATE mig_orders SET route = 'iv-wrong' WHERE legacy_id=2")
        with self.assertRaises(CutoverRefused) as ctx:
            migrate_mod.cutover(legacy, self.conn, now=TS)
        report = ctx.exception.report
        self.assertFalse(report["ok"])
        self.assertTrue(report["tables"]["orders"]["field_mismatches"])
        self.assertEqual(control_get(self.conn, "cutover_status"), "refused")
        self.assertEqual(control_get(self.conn, "active_store"), "legacy")
        self.assertEqual(control_get(self.conn, "legacy_readonly"), "1")
        with self.assertRaises(sqlite3.Error):
            legacy.execute("UPDATE legacy_orders SET route='oral' WHERE legacy_id=1")


if __name__ == "__main__":
    unittest.main(verbosity=2)
