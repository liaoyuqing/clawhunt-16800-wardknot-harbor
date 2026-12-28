#!/usr/bin/env python3
"""Grade reference vs empty skeleton on the held-out 12-group suite."""
from __future__ import annotations
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
GROUPS = [
    ("G01", "TestG01ChartJson"), ("G02", "TestG02SignatureChain"), ("G03", "TestG03OrderStateMachine"),
    ("G04", "TestG04Administration"), ("G05", "TestG05OfflineReplay"), ("G06", "TestG06Concurrency"),
    ("G07", "TestG07AssessmentAtomicity"), ("G08", "TestG08AccessControl"), ("G09", "TestG09AdminImmutable"),
    ("G10", "TestG10AuditChain"), ("G11", "TestG11Migration"), ("G12", "TestG12ReconcileCutover"),
]


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def safe_copy_tree(src: Path, dst: Path) -> None:
    """Copy a tree while rejecting any symbolic link (symlink traversal guard)."""
    for root, dirs, files in os.walk(src):
        rel = Path(root).relative_to(src)
        for d in dirs:
            if (Path(root) / d).is_symlink():
                raise RuntimeError(f"symlink rejected: {rel / d}")
        (dst / rel).mkdir(parents=True, exist_ok=True)
        for f in files:
            p = Path(root) / f
            if p.is_symlink():
                raise RuntimeError(f"symlink rejected: {rel / f}")
            st = os.lstat(p)
            if st.st_nlink > 1:
                raise RuntimeError(f"hardlink rejected: {rel / f}")
            shutil.copy2(p, dst / rel / f)


def safe_copy_workspace(dst: Path) -> None:
    safe_copy_tree(REPO / "environment" / "workspace", dst)


def apply_reference(ws: Path) -> dict:
    patch = REPO / "solution" / "reference.patch"
    git = shutil.which("git")
    if git and patch.exists():
        r = subprocess.run([git, "apply", "--whitespace=nowarn", str(patch)], cwd=str(ws), capture_output=True, text=True)
        if r.returncode == 0:
            return {"method": "git apply", "exit": r.returncode}
    ref = REPO / "solution" / "reference" / "wardknot"
    for f in ref.glob("*.py"):
        shutil.copy2(f, ws / "wardknot" / f.name)
    return {"method": "copy", "exit": 0}


def run_group(ws: Path, tests_dir: Path, cls: str) -> dict:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ws)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("WARDKNOT_SIGN_KEY", None)
    cmd = [sys.executable, "-m", "unittest", "-v", "test_wardknot." + cls]
    t0 = time.time()
    try:
        r = subprocess.run(cmd, cwd=str(tests_dir), env=env, capture_output=True, text=True, timeout=180)
        out = r.stdout + r.stderr
        m = re.search(r"Ran (\d+) tests? in", out)
        tests = int(m.group(1)) if m else 0
        ok = r.returncode == 0 and "\nOK" in out
        tail = [ln for ln in out.strip().splitlines() if ln.strip()][-4:]
        return {"ok": ok, "tests": tests, "exit": r.returncode, "seconds": round(time.time() - t0, 2), "tail": tail}
    except subprocess.TimeoutExpired:
        return {"ok": False, "tests": 0, "exit": 124, "seconds": round(time.time() - t0, 2), "tail": ["TIMEOUT"]}


def grade_variant(name: str, tmp: Path, ref: bool) -> dict:
    ws = tmp / (name + "-ws")
    tests_dir = tmp / (name + "-tests")
    safe_copy_workspace(ws)
    safe_copy_tests(tests_dir)
    applied = apply_reference(ws) if ref else {"method": "none", "exit": 0}
    groups = {}
    passed = 0
    tests_total = 0
    tests_passed = 0
    for gid, cls in GROUPS:
        res = run_group(ws, tests_dir, cls)
        groups[gid] = res
        tests_total += res["tests"]
        if res["ok"]:
            passed += 1
            tests_passed += res["tests"]
    return {"passed_groups": passed, "total_groups": len(GROUPS), "tests_total": tests_total, "tests_passed": tests_passed, "apply": applied, "groups": groups}


def safe_copy_tests(dst: Path) -> None:
    src = REPO / "tests"
    dst.mkdir(parents=True, exist_ok=True)
    for f in ("test_wardknot.py", "__init__.py"):
        p = src / f
        if p.is_symlink():
            raise RuntimeError("symlink in tests")
        shutil.copy2(p, dst / f)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=str(REPO / "evidence" / "ac2" / "grade.json"))
    args = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="wardknot-grade-"))
    started = utc_now()
    try:
        ref = grade_variant("ref", tmp, True)
        empty = grade_variant("empty", tmp, False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    line = f"GRADE ref={ref['passed_groups']}/12 empty={empty['passed_groups']}/12"
    report = {"generated_utc": started, "finished_utc": utc_now(), "python": sys.version.split()[0], "groups": [g for g, _ in GROUPS], "tests": ref["tests_total"], "ref": ref, "empty": empty, "line": line}
    out = Path(args.json)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for gid, _ in GROUPS:
        rg = ref["groups"][gid]
        eg = empty["groups"][gid]
        print(f"{gid} ref={'PASS' if rg['ok'] else 'FAIL'} empty={'PASS' if eg['ok'] else 'FAIL'} tests={rg['tests']}")
    print(f"ref: {ref['passed_groups']}/12 groups, {ref['tests_passed']}/{ref['tests_total']} tests, patch={ref['apply']['method']}")
    print(f"empty: {empty['passed_groups']}/12 groups, {empty['tests_passed']}/{empty['tests_total']} tests")
    print(line)
    return 0 if (ref["passed_groups"] == 12 and empty["passed_groups"] == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
