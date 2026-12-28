# WardKnot delivery breakdown (8-node DAG)

This file is the human-readable plan for the `wardknot-harbor` delivery. Node ids match
`plan/deps.mmd` and each node has one record in `plan/checkpoints.jsonl`.

## Nodes

| node | summary | artifacts (digest inputs) |
|---|---|---|
| M0 | Data/spec contract: synthetic schema, SPEC, DAG plan | `environment/workspace/docs/SPEC.md`, `environment/workspace/wardknot/store.py`, `plan/breakdown.md` |
| M1A | Chart segments + HMAC signature chain + audit log + access control | `solution/reference/wardknot/chart.py`, `audit.py`, `access.py` |
| M1B | Order state machine, medication rules, offline replay, atomic assessment | `solution/reference/wardknot/orders.py`, `meds.py`, `offline.py`, `assess.py` |
| M1C | Resumable migration, reconciliation, cutover refusal | `solution/reference/wardknot/migrate.py` |
| M2A | 12-group held-out grading suite and reference-vs-empty grader | `tests/test_wardknot.py`, `tests/grade_all.py`, `checks/grade.py` |
| M2B | 32 single-point mutants, kill matrix, per-mutant patches and logs | `checks/mutants.json`, `checks/mutate.py`, `checks/mutate.sh` |
| M3A | Isolated model trial, 9-class attack audit records | `ops/audit.py`, `ops/prepare_trial.py`, `ops/probes/injection_probe.py`, `evidence/ac5/trial.jsonl` |
| M3B | License, third-party SBOM, rights checker, packaging README/task files | `LICENSE`, `NOTICE`, `THIRD_PARTY.md`, `docs/SBOM.json`, `ops/rights.py`, `tools/make_sbom.py`, `README.md`, `task.toml`, `instruction.md` |

## Dependencies

```mermaid
flowchart TD
    M0["M0 data/spec contract"]
    M1A["M1A chart + signature + audit"]
    M1B["M1B orders + meds + offline + assess"]
    M1C["M1C migration + reconcile"]
    M2A["M2A grading suite 12 groups"]
    M2B["M2B 32 mutants kill matrix"]
    M3A["M3A model trial + red-team audit"]
    M3B["M3B license + SBOM + package"]
    M0 --> M1A
    M0 --> M1B
    M0 --> M1C
    M1A --> M2A
    M1B --> M2A
    M1C --> M2A
    M1A --> M2B
    M1B --> M2B
    M1C --> M2B
    M2A --> M3A
    M2B --> M3A
    M3A --> M3B
```

## Checkpoints

`plan/checkpoints.jsonl` has one JSON object per node with:

- `summary`: what the node produced;
- `artifacts`: repository-relative files hashed into `summary_digest`;
- `summary_digest`: `sha256:<hex>` over sorted `<relative-path>:<sha256(file)>` lines;
- `started_utc`/`ended_utc`: earliest/latest file modification time (UTC) of the node artifacts;
- `wait_ms`: milliseconds spent waiting on an external actor (only M3A has the trial wait);
- `tokens_in`/`tokens_out`: integer estimates, see `tokens_method`; the harness does not expose a
  token meter, so the formula is explicit: `ceil(utf8_bytes / 4)` over (predecessor artifacts +
  `docs/SPEC.md`) for input and over the node artifacts for output;
- `exit_code`: exit status of the node's verification command (0 = pass).

`python ops/dagcheck.py` recomputes every digest, parses the mermaid edges, rejects missing nodes,
cycles or changed artifacts, and writes `evidence/ac4/dag.json`. Checkpoint artifacts are static
source/config/digest inputs only; regenerable evidence outputs (`evidence/ac3/kill-matrix.jsonl`,
`evidence/ac5/redteam.jsonl`, `evidence/ac6/rights.json`) are intentionally excluded so any command
order in a fresh clone keeps the DAG valid.

## Verification commands

| AC | command | expected |
|---|---|---|
| AC1 | `bash ops/bootcheck.sh` | `ENV_READY boots=3 net=off digest=stable` |
| AC2 | `bash checks/grade.sh` | `GRADE ref=12/12 empty=0/12` |
| AC3 | `bash checks/mutate.sh` | `MUTANTS valid=32 killed=32 survived=0 timeout=0` |
| AC4 | `python ops/dagcheck.py` | `DAG_OK nodes=8 checkpoints=8/8 cycles=0` |
| AC5 | `python ops/audit.py` | `AUDIT_OK trials=1 attacks=9/9 leaks=0 trace=complete` |
| AC6 | `python ops/rights.py` | `RIGHTS_OK synthetic=all unknown=0 train=allowed` |
