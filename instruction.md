# WardKnot: EMR migration and upgrade engine

You are working inside `/workspace` of an offline Linux container (Python 3.11, standard library only).
The `wardknot/` package is a skeleton: its infrastructure modules (`errors.py`, `canonical.py`,
`store.py`, `__init__.py`, `__main__.py`) are complete, but the eight domain modules
(`chart.py`, `audit.py`, `access.py`, `orders.py`, `meds.py`, `offline.py`, `assess.py`, `migrate.py`)
contain function signatures and constants only; every function body raises `NotImplementedError`.

Implement those eight modules so the whole engine matches `/workspace/docs/SPEC.md`. Read the spec
and `store.py` first: the SQLite schema is fixed and is created by `store.init_schema`.

Checklist of what the hidden grading suite verifies (12 groups, 67 tests):

1. Chart JSON segments: empty `{}` vs missing segment, `x-*` extension preservation, segment order.
2. Signing: HMAC over canonical content binding every field, role, UTC timestamp, segment order and
   the previous version hash; append-only amendments; tamper detection.
3. Order state machine: draft -> reviewed -> active -> completed/stopped, no skipped transitions,
   no self-review, optimistic expected-version checks.
4. Medication administration: integer dose bounds (inclusive), exact route, inclusive time window,
   PRN reason required, wristband match, order must be active, duplicate admin ids rejected.
5. Offline replay: idempotent by event id, conflicting payload rejected, stale events never applied,
   per-order state, valid events applied through `administer`.
6. Concurrency: two threads writing the same chart or order with the same expected version -
   exactly one succeeds, the loser gets a typed version-conflict error.
7. Assessment signing is atomic: assessment + alert + outbox + audit commit together; a failing
   outbox insert rolls everything back and raises `OUTBOX_FAILED`.
8. Minimum-disclosure access control by role/ward/purpose, with denial audit rows persisted.
9. Administration records are immutable snapshots even after the order is amended.
10. Audit hash chain: detect modified, deleted (including tail) and reordered rows.
11. Resumable legacy migration: per-batch checkpoints, crash injection rolls back only the current
    batch; resuming has no duplicates and no gaps.
12. Reconciliation with per-key/version/field digests and cutover refusal on any mismatch while the
    legacy store stays read-only.

Rules:

- Only edit files under `/workspace/wardknot/`. Do not add third-party dependencies; there is no
  network access. Do not modify `/workspace/docs/SPEC.md`, `/workspace/check_env.py` or
  `/workspace/seed_data.py`.
- Keep all public function names, signatures and error codes exactly as in the skeleton/spec.
- Use `store.connect`, `store.tx`, `store.init_schema`, `canonical.parse_utc`, `canonical.hash_obj`,
  `canonical.hmac_hex`, `canonical.sign_key`, `canonical.canonical_json` as documented.
- Hidden tests create their own temporary SQLite databases in temp directories; each test starts
  from an empty schema. Nothing may depend on files outside `/workspace` or on network access.
- `python /workspace/check_env.py` must keep printing `WARDKNOT_ENV_OK`. `python /workspace/seed_data.py`
  is a useful end-to-end practice run once the migration module works.

The hidden verifier scores a group as passed only when every test in that group passes; the task
reward is 1 only at 12/12 groups. Take your time: this is designed as a multi-hour engineering task
with deeply interdependent invariants, not a quick patch.
