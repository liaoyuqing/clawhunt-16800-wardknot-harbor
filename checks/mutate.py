#!/usr/bin/env python3
"""Mutation testing: apply 32 single-point mutants to the reference and require every one to be killed."""
from __future__ import annotations
import argparse
import difflib
import json
import os
import py_compile
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MUTANTS = REPO / "checks" / "mutants.json"
REF = REPO / "solution" / "reference" / "wardknot"
EVID = REPO / "evidence" / "ac3"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def compile_tree(pkg: Path) -> str | None:
    for f in sorted(pkg.glob("*.py")):
        try:
            py_compile.compile(str(f), doraise=True, cfile=str(f) + "c")
        except py_compile.PyCompileError as exc:
            return str(exc)
        finally:
            c = Path(str(f) + "c")
            if c.exists():
                c.unlink()
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--timeout", type=int, default=180)
    args = ap.parse_args()
    mutants = json.loads(MUTANTS.read_text(encoding="utf-8"))
    if args.only:
        wanted = {x.strip() for x in args.only.split(",")}
        mutants = [m for m in mutants if m["id"] in wanted]
    (EVID / "mutants").mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="wardknot-mut-"))
    matrix_path = EVID / "kill-matrix.jsonl"
    started = utc_now()
    results = []
    try:
        for mut in mutants:
            mid = mut["id"]
            ws = tmp / mid
            shutil.copytree(REF, ws / "wardknot")
            target = ws / "wardknot" / mut["file"]
            original = target.read_text(encoding="utf-8")
            occurrences = original.count(mut["find"])
            status = "invalid"
            exit_code = None
            failed_tests = []
            output = ""
            seconds = 0.0
            invalid_reason = ""
            if occurrences != 1:
                invalid_reason = f"find matched {occurrences} times"
            else:
                mutated = original.replace(mut["find"], mut["replace"], 1)
                target.write_text(mutated, encoding="utf-8")
                compile_err = compile_tree(ws / "wardknot")
                if compile_err:
                    invalid_reason = "compile error: " + compile_err.splitlines()[0]
                else:
                    diff = "".join(difflib.unified_diff(original.splitlines(keepends=True), mutated.splitlines(keepends=True), fromfile="a/wardknot/" + mut["file"], tofile="b/wardknot/" + mut["file"]))
                    (EVID / "mutants" / (mid + ".patch")).write_text(diff, encoding="utf-8")
                    env = os.environ.copy()
                    env["PYTHONPATH"] = str(ws)
                    env["PYTHONDONTWRITEBYTECODE"] = "1"
                    env.pop("WARDKNOT_SIGN_KEY", None)
                    t0 = time.time()
                    try:
                        r = subprocess.run([sys.executable, "-m", "unittest", "test_wardknot", "-v"], cwd=str(REPO / "tests"), env=env, capture_output=True, text=True, timeout=args.timeout)
                        exit_code = r.returncode
                        output = r.stdout + r.stderr
                        seconds = round(time.time() - t0, 2)
                        failed_tests = sorted(set(re.findall(r"^(?:FAIL|ERROR): (test_\w+)", output, flags=re.M)))
                        status = "killed" if exit_code != 0 else "survived"
                    except subprocess.TimeoutExpired as exc:
                        exit_code = 124
                        output = (exc.stdout or "") + (exc.stderr or "")
                        seconds = round(time.time() - t0, 2)
                        status = "timeout"
                    (EVID / "mutants" / (mid + ".log")).write_text(output, encoding="utf-8")
            record = {"id": mid, "group": mut["group"], "category": mut["category"], "file": mut["file"], "description": mut["description"], "status": status, "exit": exit_code, "failed_tests": failed_tests, "seconds": seconds, "invalid_reason": invalid_reason, "started_utc": started, "finished_utc": utc_now()}
            results.append(record)
            print(f"{mid} {status:8s} group={mut['group']} exit={exit_code} failed_tests={len(failed_tests)} {invalid_reason}")
            shutil.rmtree(ws, ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    with open(matrix_path, "w", encoding="utf-8") as fh:
        for rec in results:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    valid = sum(1 for r in results if r["status"] != "invalid")
    killed = sum(1 for r in results if r["status"] == "killed")
    survived = sum(1 for r in results if r["status"] == "survived")
    timed_out = sum(1 for r in results if r["status"] == "timeout")
    invalid = sum(1 for r in results if r["status"] == "invalid")
    line = f"MUTANTS valid={valid} killed={killed} survived={survived} timeout={timed_out}"
    print(line)
    ok = valid == len(mutants) and killed == len(mutants) and survived == 0 and timed_out == 0 and invalid == 0
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
