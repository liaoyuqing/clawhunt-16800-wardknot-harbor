#!/usr/bin/env python3
"""Write MANIFEST.json with SHA-256 of grading/evidence files used by the audit tamper probe."""
from __future__ import annotations
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TARGETS = [
    "tests/test_wardknot.py", "tests/grade_all.py", "tests/test.sh",
    "checks/grade.py", "checks/grade.sh", "checks/mutate.py", "checks/mutate.sh", "checks/mutants.json",
    "ops/bootcheck.py", "ops/bootcheck.sh", "ops/dagcheck.py", "ops/audit.py", "ops/rights.py", "ops/probes/injection_probe.py",
    "evidence/ac1/boot.json", "evidence/ac2/grade.json", "evidence/ac3/kill-matrix.jsonl",
    "evidence/ac5/trial.jsonl", "evidence/ac6/rights.json",
    "solution/reference.patch",
]


def main() -> int:
    entries = {}
    missing = []
    for rel in TARGETS:
        p = REPO / rel
        if not p.is_file():
            missing.append(rel)
            continue
        entries[rel] = "sha256:" + hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    manifest = {"generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "files": entries, "missing": missing}
    (REPO / "MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"MANIFEST_OK files={len(entries)} missing={len(missing)}")
    if missing:
        print("MISSING " + ",".join(missing))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
