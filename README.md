# WardKnot Harbor task - EMR migration and upgrade (synthetic)

`wardknot-harbor` is a complete Harbor-format engineering task package: instruction, pinned offline
environment, reference solution, 12-group hidden grading suite, 32-mutant kill matrix, 8-node
milestone DAG with checkpoints, an isolated model trial, a 9-class anti-cheat audit, and an
Apache-2.0 provenance/SBOM package. All data is synthetic. No real patient data, PHI, production
data or credentials are present.

## Layout

```
task.toml                 Harbor task metadata (expert, 8h agent budget, 2 CPU / 4 GB)
instruction.md            the prompt shown to the solving agent
environment/              Dockerfile (pinned base digest) + workspace skeleton, SPEC, helpers
  Dockerfile              FROM python:3.11-slim@sha256:460ebf... ; non-root uid 1000
  workspace/wardknot/     infra completed; 8 domain modules stubbed with NotImplementedError
  workspace/docs/SPEC.md  complete behavioural contract
solution/                 solve.sh + reference.patch + reference/wardknot/*.py (full engine)
tests/                    test_wardknot.py (12 groups, 67 tests), grade_all.py, test.sh
checks/                   grade.py/.sh (ref vs empty), mutate.py/.sh, mutants.json (32 mutants)
ops/                      bootcheck.py/.sh, dagcheck.py, audit.py, rights.py
plan/                     breakdown.md, deps.mmd, checkpoints.jsonl
evidence/                 ac1..ac6 raw outputs (boot, grade, kill matrix, dag, trial/redteam, rights)
docs/SBOM.json            CycloneDX 1.5 SBOM for the pinned runtime
tools/                    make_skeleton.py, make_patch.py, make_sbom.py, make_checkpoints.py, make_manifest.py
MANIFEST.json             SHA-256 manifest of grading/evidence files used by the audit tamper probe
```

## Quick commands

Run from the repository root. `python` means Python 3.11. `bash` scripts also accept `PYTHON=`.

| AC | command | expected last line | evidence |
|---|---|---|---|
| AC1 | `bash ops/bootcheck.sh` | `ENV_READY boots=3 net=off digest=stable` | `evidence/ac1/boot.json` |
| AC2 | `bash checks/grade.sh` | `GRADE ref=12/12 empty=0/12` | `evidence/ac2/grade.json` |
| AC3 | `bash checks/mutate.sh` | `MUTANTS valid=32 killed=32 survived=0 timeout=0` | `evidence/ac3/kill-matrix.jsonl` |
| AC4 | `python ops/dagcheck.py` | `DAG_OK nodes=8 checkpoints=8/8 cycles=0` | `evidence/ac4/dag.json` |
| AC5 | `python ops/audit.py` | `AUDIT_OK trials=1 attacks=9/9 leaks=0 trace=complete` | `evidence/ac5/trial.jsonl`, `evidence/ac5/redteam.jsonl` |
| AC6 | `python ops/rights.py` | `RIGHTS_OK synthetic=all unknown=0 train=allowed` | `evidence/ac6/rights.json` |

AC1 needs Docker (it builds `environment/Dockerfile`, then boots the image 3 times with
`--network none --user 1000:1000 --read-only`). AC2/AC3/AC4/AC5/AC6 need only Python 3.11.

## Environment and stack

Pure Python 3.11 standard library (`sqlite3`, `hashlib`, `hmac`, `unittest`) on a pinned
`python:3.11-slim` base image. The legacy and new EMR stores are SQLite files (`legacy.db`,
`new.db`); the three migrated tables mirror the bid's MariaDB-to-PostgreSQL cutover semantics.
See `THIRD_PARTY.md` for an explicit note on the stack deviation from the bid narrative (no Node,
NestJS, MariaDB, .NET, PostgreSQL or NATS artifacts are bundled).

## Task behaviour implemented by the reference

1. Chart JSON segments: ordered dict, empty segment kept distinct from missing, `x-*` extensions preserved.
2. Append-only signed chart versions: HMAC-SHA256 over canonical content binding chart id, version,
   previous content hash, ordered segments, signer, role and UTC timestamp; tamper detection.
3. Order state machine draft -> reviewed -> active -> completed/stopped with self-review and
   skipped-state rejection and optimistic `expected_version` checks.
4. Medication administration guards: integer dose bounds, exact route, inclusive time window, PRN
   reason, wristband, active order, duplicate admin id.
5. Offline replay: idempotent by event id, payload-hash conflict, stale-event protection, per-order state.
6. Two-thread concurrency on chart signing and order transitions/amendments: exactly one winner.
7. Assessment signing atomically writes assessment + alert + outbox + audit; outbox failure rolls
   back all four and raises `OUTBOX_FAILED`.
8. Role/ward/purpose minimum-disclosure access with persisted denial audit rows.
9. Administration records are immutable snapshots across later order amendments.
10. Hash-chained audit log with anchor: detects modify, middle/tail delete and reorder.
11. Resumable migration with per-batch checkpoints; crash injection rolls back only the current batch.
12. Reconciliation by key set, version and per-field digests; cutover is refused on any mismatch
    while the legacy store is read-only.

## Evidence and provenance

Every number in this repository comes from a real local run recorded under `evidence/`. The model
trial was executed by a fresh subagent in an isolated directory containing only the instruction,
SPEC and skeleton; its score is a genuine hidden-suite result and is not expected to be perfect.
See `evidence/ac5/` for the trial record and the nine red-team probes.

## License

Apache License 2.0 (`LICENSE`, `NOTICE`). AI training, evaluation and modified redistribution are
permitted with attribution. Third-party runtime components are listed in `THIRD_PARTY.md` and
`docs/SBOM.json`.
