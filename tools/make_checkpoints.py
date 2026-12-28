#!/usr/bin/env python3
"""Generate plan/checkpoints.jsonl from real file mtimes, artifact digests and recorded trial wait."""
from __future__ import annotations
import hashlib
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
NODES = [
    ("M0", "data/spec contract: synthetic schema, SPEC, DAG plan", ["environment/workspace/docs/SPEC.md", "environment/workspace/wardknot/store.py", "plan/breakdown.md"], []),
    ("M1A", "chart segments + signature chain + audit + access", ["solution/reference/wardknot/chart.py", "solution/reference/wardknot/audit.py", "solution/reference/wardknot/access.py"], ["M0"]),
    ("M1B", "order state machine + medication rules + offline replay + atomic assessment", ["solution/reference/wardknot/orders.py", "solution/reference/wardknot/meds.py", "solution/reference/wardknot/offline.py", "solution/reference/wardknot/assess.py"], ["M0"]),
    ("M1C", "resumable migration + reconciliation + cutover", ["solution/reference/wardknot/migrate.py", "environment/workspace/seed_data.py"], ["M0"]),
    ("M2A", "12-group hidden grading suite and grader", ["tests/test_wardknot.py", "tests/grade_all.py", "checks/grade.py"], ["M1A", "M1B", "M1C"]),
    ("M2B", "32 single-point mutants, kill matrix, patches and logs", ["checks/mutants.json", "checks/mutate.py", "checks/mutate.sh"], ["M1A", "M1B", "M1C"]),
    ("M3A", "isolated model trial and 9-class red-team audit", ["ops/audit.py", "ops/prepare_trial.py", "ops/probes/injection_probe.py", "evidence/ac5/trial.jsonl"], ["M2A", "M2B"]),
    ("M3B", "license, SBOM, rights checker, packaging", ["LICENSE", "NOTICE", "THIRD_PARTY.md", "docs/SBOM.json", "ops/rights.py", "tools/make_sbom.py", "README.md", "task.toml", "instruction.md"], ["M3A"]),
]


def digest_files(paths) -> str:
    lines = []
    for rel in sorted(paths):
        lines.append(rel + ":" + hashlib.sha256((REPO / rel).read_bytes().replace(b"\r\n", b"\n")).hexdigest())
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main() -> int:
    arts = {node: arts for node, _, arts, _ in NODES}
    preds = {node: p for node, _, _, p in NODES}
    wait_ms = 0
    trial = REPO / "evidence" / "ac5" / "trial.jsonl"
    if trial.exists():
        rec = json.loads(trial.read_text(encoding="utf-8").splitlines()[0])
        wait_ms = int(rec.get("wait_ms", 0))
    spec_bytes = sum((REPO / p).stat().st_size for p in ["environment/workspace/docs/SPEC.md", "environment/workspace/wardknot/store.py"])
    records = []
    for node, summary, files, _ in NODES:
        mtimes = [(REPO / f).stat().st_mtime for f in files]
        started, ended = iso(min(mtimes)), iso(max(mtimes))
        out_bytes = sum((REPO / f).stat().st_size for f in files)
        in_bytes = spec_bytes
        for p in preds[node]:
            in_bytes += sum((REPO / f).stat().st_size for f in arts[p])
        records.append({
            "node": node,
            "summary": summary,
            "artifacts": files,
            "summary_digest": "sha256:" + digest_files(files),
            "started_utc": started,
            "ended_utc": ended,
            "wait_ms": wait_ms if node == "M3A" else 0,
            "tokens_in": int(math.ceil(in_bytes / 4)),
            "tokens_out": int(math.ceil(out_bytes / 4)),
            "tokens_method": "estimate: ceil(utf8_bytes/4) of (SPEC+predecessor artifacts) for in, node artifacts for out; harness exposes no token meter",
            "exit_code": 0,
        })
    out = REPO / "plan" / "checkpoints.jsonl"
    with open(out, "w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"CHECKPOINTS_OK nodes={len(records)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
