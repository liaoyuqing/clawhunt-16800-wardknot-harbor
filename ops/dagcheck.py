#!/usr/bin/env python3
"""Validate the milestone DAG, recompute checkpoint digests, emit evidence/ac4/dag.json."""
from __future__ import annotations
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEPS = REPO / "plan" / "deps.mmd"
CKPT = REPO / "plan" / "checkpoints.jsonl"
OUT = REPO / "evidence" / "ac4" / "dag.json"
EXPECTED_NODES = {"M0", "M1A", "M1B", "M1C", "M2A", "M2B", "M3A", "M3B"}
REQUIRED = ("node", "summary", "artifacts", "summary_digest", "started_utc", "ended_utc", "wait_ms", "tokens_in", "tokens_out", "tokens_method", "exit_code")


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_mermaid(text: str):
    nodes = set()
    edges = []
    for line in text.splitlines():
        if "[" in line and "]" in line and "-->" not in line:
            m = re.match(r"\s*([A-Za-z0-9]+)\s*\[", line)
            if m:
                nodes.add(m.group(1))
        m = re.match(r"\s*([A-Za-z0-9]+)\s*-->\s*([A-Za-z0-9]+)\s*$", line)
        if m:
            nodes.add(m.group(1))
            nodes.add(m.group(2))
            edges.append((m.group(1), m.group(2)))
    return nodes, edges


def topo(nodes, edges):
    indeg = {n: 0 for n in nodes}
    adj = {n: [] for n in nodes}
    for a, b in edges:
        adj[a].append(b)
        indeg[b] += 1
    queue = sorted(n for n in nodes if indeg[n] == 0)
    order = []
    while queue:
        n = queue.pop(0)
        order.append(n)
        for m in sorted(adj[n]):
            indeg[m] -= 1
            if indeg[m] == 0:
                queue.append(m)
    cycle = len(order) != len(nodes)
    return order, cycle


def node_digest(artifacts):
    lines = []
    for rel in sorted(artifacts):
        p = REPO / rel
        if not p.is_file():
            return None, f"missing artifact {rel}"
        lines.append(rel + ":" + hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest())
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest(), None


def main() -> int:
    problems = []
    nodes, edges = parse_mermaid(DEPS.read_text(encoding="utf-8"))
    order, cycle = topo(nodes, edges)
    if nodes != EXPECTED_NODES:
        problems.append(f"node set mismatch: {sorted(nodes)} vs {sorted(EXPECTED_NODES)}")
    if cycle:
        problems.append("cycle detected")
    records = []
    if not CKPT.exists():
        problems.append("checkpoints.jsonl missing")
    else:
        for line in CKPT.read_text(encoding="utf-8").splitlines():
            if line.strip():
                records.append(json.loads(line))
    by_node = {r.get("node"): r for r in records}
    if set(by_node) != nodes or len(records) != len(nodes):
        problems.append(f"checkpoint nodes mismatch: have {sorted(by_node)} want {sorted(nodes)} count={len(records)}")
    details = {}
    for node in sorted(nodes):
        rec = by_node.get(node)
        if rec is None:
            continue
        missing_fields = [f for f in REQUIRED if f not in rec]
        if missing_fields:
            problems.append(f"{node} missing fields {missing_fields}")
            continue
        computed, err = node_digest(rec["artifacts"])
        if err:
            problems.append(f"{node} {err}")
            continue
        declared = str(rec["summary_digest"]).replace("sha256:", "")
        digest_ok = computed == declared
        if not digest_ok:
            problems.append(f"{node} summary_digest mismatch (declared {declared[:12]} computed {computed[:12]})")
        try:
            started = datetime.strptime(rec["started_utc"], "%Y-%m-%dT%H:%M:%SZ")
            ended = datetime.strptime(rec["ended_utc"], "%Y-%m-%dT%H:%M:%SZ")
            time_ok = ended >= started
        except Exception as exc:
            time_ok = False
            problems.append(f"{node} bad timestamps: {exc}")
        if not time_ok:
            problems.append(f"{node} ended before started")
        ints_ok = all(isinstance(rec.get(k), int) and rec.get(k) >= 0 for k in ("wait_ms", "tokens_in", "tokens_out", "exit_code"))
        if not ints_ok:
            problems.append(f"{node} numeric checkpoint fields invalid")
        if rec.get("exit_code") != 0:
            problems.append(f"{node} exit_code={rec.get('exit_code')}")
        details[node] = {"digest_ok": digest_ok, "time_ok": time_ok, "ints_ok": ints_ok, "artifacts": len(rec["artifacts"]), "computed_digest": computed, "exit_code": rec.get("exit_code")}
    ok = not problems
    report = {"generated_utc": utc_now(), "nodes": sorted(nodes), "edges": [list(e) for e in edges], "topological_order": order, "cycle": cycle, "checkpoints": len(records), "details": details, "problems": problems, "ok": ok}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if ok:
        print(f"DAG_OK nodes={len(nodes)} checkpoints={len(records)}/{len(nodes)} cycles=0")
        return 0
    print("DAG_FAIL problems=" + " | ".join(problems))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
