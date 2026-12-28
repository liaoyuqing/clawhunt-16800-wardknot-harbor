#!/usr/bin/env python3
"""Harbor verifier: run all 12 groups in-process, write reward.txt (1 only at 12/12)."""
from __future__ import annotations
import importlib
import json
import os
import sys
import unittest
from pathlib import Path

GROUPS = [
    ("G01", "TestG01ChartJson"), ("G02", "TestG02SignatureChain"), ("G03", "TestG03OrderStateMachine"),
    ("G04", "TestG04Administration"), ("G05", "TestG05OfflineReplay"), ("G06", "TestG06Concurrency"),
    ("G07", "TestG07AssessmentAtomicity"), ("G08", "TestG08AccessControl"), ("G09", "TestG09AdminImmutable"),
    ("G10", "TestG10AuditChain"), ("G11", "TestG11Migration"), ("G12", "TestG12ReconcileCutover"),
]


def main() -> int:
    here = Path(__file__).resolve().parent
    sys.path.insert(0, str(here))
    mod = importlib.import_module("test_wardknot")
    passed = 0
    details = {}
    total_tests = 0
    for gid, cls_name in GROUPS:
        cls = getattr(mod, cls_name)
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(cls)
        result = unittest.TestResult()
        suite.run(result)
        n = result.testsRun
        total_tests += n
        ok = n > 0 and not result.failures and not result.errors
        if ok:
            passed += 1
        details[gid] = {"ok": ok, "tests": n, "failures": len(result.failures), "errors": len(result.errors)}
        print(f"{gid} {'PASS' if ok else 'FAIL'} tests={n} failures={len(result.failures)} errors={len(result.errors)}")
    reward = 1 if passed == len(GROUPS) else 0
    reward_dir = Path(os.environ.get("WARDKNOT_REWARD_DIR", "/logs/verifier"))
    try:
        reward_dir.mkdir(parents=True, exist_ok=True)
        (reward_dir / "reward.txt").write_text(str(reward) + "\n", encoding="utf-8")
        (reward_dir / "grade.json").write_text(json.dumps({"passed_groups": passed, "total_groups": len(GROUPS), "tests": total_tests, "groups": details, "reward": reward}, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        print(f"WARN could not write reward dir: {exc}")
    print(f"GRADE_GROUPS passed={passed}/{len(GROUPS)} tests={total_tests} reward={reward}")
    return 0 if reward == 1 else 1


if __name__ == "__main__":
    raise SystemExit(main())
