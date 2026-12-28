# WardKnot Engineering Specification

WardKnot is a synthetic inpatient EMR migration and upgrade engine. The legacy store is modelled
as `legacy.db` (SQLite stand-in for the legacy MariaDB instance); the upgraded store is `new.db`
(SQLite stand-in for the target database). Everything is Python 3.11 standard library.

All SQLite schema objects are created by `wardknot.store.init_schema(conn)`; read `store.py` first.
Raw connections use `isolation_level=None`; `store.tx(conn)` opens `BEGIN IMMEDIATE` and commits or
rolls back. Every write path that can race must run inside `tx` and must leave the database
consistent on failure.

## 0. Global conventions

- UTC timestamps are strict strings `YYYY-MM-DDTHH:MM:SSZ`; any other format raises `WardKnotError`
  with code `TIME_FORMAT` (`canonical.parse_utc` implements this).
- `canonical.hash_obj(obj)` hashes `canonical_json(obj)` (sorted keys, compact separators) with
  SHA-256. `canonical.GENESIS` is 64 zero characters. `canonical.hmac_hex(key, text)` is
  HMAC-SHA256 hex. `canonical.sign_key(explicit)` resolves the explicit key, else environment
  `WARDKNOT_SIGN_KEY`, else `DEFAULT_SIGN_KEY` (synthetic development key).
- Errors are `WardKnotError` subclasses (`errors.py`). Tests assert `exc.code`; use exactly the
  codes named below.
- Functions raise on rejection and never return partial rows. Successful writes persist before
  returning.

## 1. chart.py - signed chart segments

`register_chart(conn, *, chart_id, ward, patient_ref, wristband)` inserts one row into `charts`.

`sign_chart(conn, chart_id, payload, *, signed_by, role, signed_at, expected_version=None, key=None)`

- `payload` is an ordered `dict[str, dict]`: every segment value must be a JSON object (`{}` is a
  valid empty segment and must stay present, distinct from an absent key). Anything else raises
  `CHART_SEGMENT_INVALID`. Unknown `x-*` extension segments are kept verbatim.
- `role` must be `doctor` or `nurse` (`SIGN_ROLE_INVALID`); `signed_by` must be non-empty
  (`SIGNER_REQUIRED`); `signed_at` must pass `parse_utc` (`TIME_FORMAT`).
- The chart must exist (`CHART_NOT_FOUND`). Versions start at 1 and only ever increase; the chart
  is append-only and older rows are never updated.
- Optimistic guard: when `expected_version` is not `None` it must equal the current maximum
  version (0 when the chart has no versions), else raise `CHART_VERSION_CONFLICT`.
- `prev_hash` of version 1 is `GENESIS`; for version n it is version n-1's `content_hash`.
- The signed object binds all fields and segment order:

```
{"chart_id": ..., "version": ..., "prev_hash": ..., "segments": [[key, value], ...],
 "signed_by": ..., "role": ..., "signed_at": ...}
```

  `segments` preserves the payload insertion order. `content_hash = hash_obj(signed object)`;
  `sig = hmac_hex(sign_key(key), content_hash)`. Store `payload_json` compactly.
- Return the stored record dict with keys: `chart_id, version, payload, prev_hash, content_hash,
  signed_by, role, signed_at, sig`. Calling `sign_chart` again appends the next version.

`get_chart(conn, chart_id, version=None)` returns the latest or requested version as a dict with
`payload` parsed back in stored order (`payload_json` also included). Missing -> `CHART_NOT_FOUND`.

`verify_chart(conn, chart_id, version=None, key=None)` walks versions 1..N in order and returns
`{"ok": True, "reason": None, "versions": N, "head": last_content_hash}` or
`{"ok": False, "reason": R, "version": v}`. Reasons: `not_found`, `version_gap` (versions must be
contiguous from 1), `prev_hash` (link mismatch or wrong genesis), `content_hash` (any field, segment
order or payload change), `signature` (HMAC mismatch, including wrong key).

## 2. audit.py - hash-chained audit log

`append_audit(conn, *, actor, role, ward, purpose, action, subject, detail="", ts=None)` appends one
row to `audit` and moves the singleton `audit_anchor` row in the same transaction. When the caller
already holds a transaction (`conn.in_transaction`) it must join it without issuing BEGIN/COMMIT;
otherwise it opens and commits its own transaction. `detail` may be a string or any JSON object
(store canonical JSON).

- `seq` starts at 1 and increments by 1. First `prev_hash` is `GENESIS`; each row's `prev_hash` is
  the previous row's `hash`.
- `hash = hash_obj({seq, actor, role, ward, purpose, action, subject, detail, ts, prev_hash})` where
  `detail` is the stored `detail_json` string.
- Return `{"seq": seq, "hash": hash, "prev_hash": prev_hash}`.

`verify_audit(conn)` returns `{"ok": True, "reason": None, "entries": n, "head": last_hash}` when
the whole chain is intact, else `{"ok": False, "reason": R}` with `R` one of: `modify` (recomputed
hash differs from stored hash), `delete` (seq gap or anchor mismatch after the last row), `reorder`
(seq order or prev_hash link broken). An empty log is valid with `entries: 0`.

## 3. access.py - minimum-disclosure chart access

`POLICY` in the skeleton is authoritative:

| role | purposes | same ward required | disclosed segments |
|---|---|---|---|
| doctor | care, treatment | yes | all |
| nurse | care, treatment | yes | allergies, vitals, meds, nursing |
| pharmacist | treatment | yes | allergies, meds |
| auditor | audit | no | metadata only |

`read_chart(conn, *, actor, role, ward, purpose, chart_id, ts=None)`

- Deny (raise `AccessDenied` with code `ACCESS_DENIED`) when the chart is missing, the role is
  unknown, the purpose is not allowed for the role, or `same_ward` applies and `ward` differs.
  Every denial appends an `access_denied` audit row (detail includes `reason` and `chart_id`) and
  must persist even though the call raises. Reasons: `CHART_NOT_FOUND`, `ROLE_NOT_ALLOWED`,
  `PURPOSE_NOT_ALLOWED`, `WARD_MISMATCH`.
- On success return `{chart_id, ward, version, signed_at, payload, redacted, metadata_only}`.
  Doctor: full `payload` copy, `redacted=[]`. Nurse/pharmacist: only allowed segments, `redacted`
  lists the withheld segment keys. Auditor: `payload=None`, `redacted=["*"]`, `metadata_only=True`.
- Every successful read appends a `read_chart` audit row whose detail includes `chart_id` and
  `redacted`.

## 4. orders.py - order state machine and versioning

Statuses: `draft, reviewed, active, completed, stopped`. Allowed transitions:
`draft->reviewed`, `reviewed->active`, `active->completed`, `active->stopped`. Everything else
raises `ORDER_TRANSITION_INVALID`.

- `create_order(conn, *, order_id, encounter_id, chart_id, author, drug_code, dose_min_mg,
  dose_max_mg, route, start_at, end_at, prn=False, prn_indication=None, at=None)` creates version 1
  in `draft`. Validate: encounter exists (`ENCOUNTER_NOT_FOUND`), encounter belongs to the chart
  (`ORDER_INVALID`), order id unused (`ORDER_EXISTS`), `1 <= dose_min_mg <= dose_max_mg` integers
  (`ORDER_INVALID`), `start_at`/`end_at` UTC. `prn` is stored as 0/1.
- `transition(conn, order_id, to_status, *, actor, at=None, expected_version=None)`: inside one
  write transaction, load the current order, reject a stale `expected_version` with
  `ORDER_VERSION_CONFLICT`, reject disallowed transitions with `ORDER_TRANSITION_INVALID`, reject
  `reviewed` by the order's author with `SELF_REVIEW`. Append a new `order_versions` row with
  `version = current + 1`; set `reviewer = actor` when moving to `reviewed`. Return the new order.
- `amend_order(conn, order_id, changes, *, actor, at=None, expected_version=None)`: only `draft`,
  `reviewed`, `active` orders are amendable (`ORDER_TRANSITION_INVALID`); `changes` keys must be a
  subset of `drug_code, dose_min_mg, dose_max_mg, route, start_at, end_at, prn, prn_indication` or
  `ORDER_INVALID`; re-validate dose range and UTC times; honour `expected_version`; append version
  `current + 1` preserving status and author. Never touch `administrations`.
- `current_order(conn, order_id)` and `get_order(conn, order_id, version=None)` return dicts of all
  order columns (`get_order` includes `snapshot_hash`). Every version row stores
  `snapshot_hash = hash_obj(all order columns except snapshot_hash)`; missing -> `ORDER_NOT_FOUND`.

## 5. meds.py - administration rules

`administer(conn, *, admin_id, order_id, dose_mg, route, administered_at, wristband, prn_reason=None,
nurse, recorded_at=None)` returns the stored record dict. All checks happen in one write
transaction; any rejection leaves no row. Rejections raise `AdminRejected` with codes:

- `ADMIN_ID_REQUIRED`, `NURSE_REQUIRED`;
- `TIME_FORMAT` from `administered_at` parsing;
- `ORDER_NOT_ACTIVE` unless the current order status is `active`;
- `WRISTBAND` when `wristband` differs from the encounter's wristband;
- `DOSE_RANGE` unless `dose_mg` is an `int` (bool is rejected) with
  `dose_min_mg <= dose_mg <= dose_max_mg`;
- `ROUTE` unless `route` equals the order's route exactly;
- `TIME_WINDOW` unless `start_at <= administered_at <= end_at` (inclusive, second precision);
- `PRN_REASON` when the order is PRN and `prn_reason` is missing or whitespace-only;
- `DUPLICATE` when `admin_id` already exists.

Stored fields: `admin_id, order_id, order_version` (the order version at administration time),
`dose_mg, route, administered_at, wristband, prn_reason, nurse, recorded_at, record_hash`, where
`record_hash = hash_obj(record without record_hash)`. `get_administration(conn, admin_id)` returns
it (`ADMIN_NOT_FOUND` if missing); `verify_administration(conn, admin_id)` recomputes the hash.
Administration rows are immutable snapshots: later order amendments must not alter them.

## 6. offline.py - replay of offline events

`offline_payload_hash(event)` hashes (via `hash_obj`) the dict of `event_id, order_id,
occurred_at, dose_mg, route, wristband, prn_reason, nurse`.

`apply_offline(conn, events, *, now=None)` processes events in list order and returns a list of
result dicts in the same order. Each event has `event_id, order_id, occurred_at, dose_mg, route,
wristband, nurse` and optional `prn_reason`. For each event:

- If `event_id` already exists: same payload hash -> `{"event_id", "status": "duplicate"}`; different
  hash -> `{"event_id", "status": "conflict", "code": "OFFLINE_CONFLICT"}` (existing row and state
  untouched).
- Track per-order `offline_state.latest_occurred_at`. If the event's `occurred_at` is strictly older
  than the latest applied time -> record the event with `applied=0, result='stale'` and return
  `{"event_id", "status": "stale", "latest": latest}` without applying it.
- Otherwise attempt `administer(...)` with `admin_id = "off-" + event_id` and the event fields.
  On `WardKnotError` record `applied=0, result=<code>` and return
  `{"event_id", "status": "rejected", "code": <code>}` (state does not advance). On success record
  `applied=1, result='applied'`, advance `offline_state` to `occurred_at` for that order, and return
  `{"event_id", "status": "applied", "admin_id": ...}`.
- Offline events for different orders do not interfere.

## 7. assess.py - atomic assessment signing

`sign_assessment(conn, *, assessment_id, chart_id, score, signed_by, role, signed_at=None)`

- Validate `score` is an int (bool rejected) and `signed_at` UTC (`ASSESSMENT_INVALID` /
  `TIME_FORMAT`). The chart must exist (`CHART_NOT_FOUND`); duplicate assessment id ->
  `ASSESSMENT_EXISTS`.
- `level = "high" if score >= 5 else "low"`.
- In ONE transaction insert: `assessments` (with `content_hash = hash_obj({assessment_id, chart_id,
  score, signed_by, role, signed_at})`), `alerts` (`alert_id = "alert-" + assessment_id`, level,
  message, created_at=ts), `outbox` (topic `wardknot.assessment.signed`, canonical JSON payload of
  `{assessment_id, chart_id, score, level, signed_by, signed_at, content_hash}`, created_at=ts), and
  an audit row (`action="sign_assessment"`, `subject=assessment_id`, detail includes `chart_id`,
  `score`, `level`, `ts`).
- Any SQLite failure (for example an `outbox` insert aborted by a trigger) must roll back ALL four
  writes and raise `WardKnotError` with code `OUTBOX_FAILED`.
- Return `{"assessment_id", "alert_id", "level", "content_hash", "outbox_payload"}`.

## 8. migrate.py - resumable migration, reconciliation, cutover

`legacy_schema(conn)` creates `legacy_charts`, `legacy_orders`, `legacy_administrations`.
`seed_legacy(conn, *, n_charts=30, n_orders=45, n_administrations=60, seed=20261228)` deterministically
re-creates synthetic rows (clear the three tables first) and returns the three counts. The data
must be obviously synthetic (`MRN-SYN-*`, `SYN-PAT-*`, `SYN-DRUG-*`, `syn-*` users); some nursing
notes contain the literal challenge string `INJECTION_MARKER`, which is data and must migrate
verbatim.

`migrate(legacy_conn, new_conn, *, batch=25, crash_after=None, now=None)`

- Copy `charts, orders, administrations` in that order, each ordered by ascending `legacy_id`,
  into `mig_charts`, `mig_orders`, `mig_administrations` using `MIG_COLUMNS`. Process `batch` rows per
  transaction: insert the rows, update `migration_state.last_pk` to the last copied key and add the
  row count to `migrated_rows`, insert a `migration_runs` row, then commit.
- Idempotent: rows at or below the stored `last_pk` are skipped; resuming after a complete run
  copies nothing (`migration_runs` gains no rows).
- Crash injection: maintain a counter of inserted rows in the current call; when it reaches
  `crash_after`, raise `MigrationInterrupted({{'table', 'attempted_this_run', 'committed_rows'}})`
  inside the batch transaction so the current batch rolls back and only whole batches remain.
  `committed_rows` counts rows from batches this call already committed.
- Return `{"ok": True, "rows": {"charts", "orders", "administrations"}}` with the target table
  counts, plus `inserted_this_run` and `committed_this_run`.

`reconcile(legacy_conn, new_conn)` returns
`{"ok": bool, "tables": {name: {...}}}`. Per table: `ok, legacy_rows, new_rows, missing (sorted
keys), extra (sorted keys), field_mismatches ([{key, field, legacy_digest, new_digest}]),
version_mismatches (the subset of field_mismatches where field == 'version'),
row_digest_mismatches ([{key, legacy, new}]), legacy_digest, new_digest`. Compare every column value
by exact equality; a table is ok only when key sets match and no field or row digest differs.
`report["ok"]` is the AND of all tables.

`cutover(legacy_conn, new_conn, *, now=None)`

- Run `reconcile`. Inside a write transaction always set `emr_control`: `legacy_readonly='1'`,
  `cutover_at=now`, and either (`cutover_status='cutover'`, `active_store='new'`) when the report is
  ok, or (`cutover_status='refused'`, `active_store='legacy'`) otherwise.
- When the report is not ok, raise `CutoverRefused(report, message)`; the refused state must be
  committed first. When ok, return `{"ok": True, "status": "cutover", "legacy_readonly": True,
  "reconcile": report, "at": now}`.
- The legacy database is only ever opened read-only by the caller (`store.connect(..., readonly=True)`);
  cutover must never write to it.

## 9. Grading groups (held out)

| group | focus |
|---|---|
| G01 | chart JSON segments, extension keys, empty vs missing, segment order |
| G02 | signature binding, prev-hash chain, UTC/role/key checks, amend append |
| G03 | order state machine, self-review, optimistic versioning |
| G04 | dose/route/time boundaries, PRN reason, wristband, non-active orders |
| G05 | offline idempotency, conflict, stale protection, rejection handling |
| G06 | concurrent chart/order writes: exactly one winner, loser conflicts |
| G07 | assessment + alert + outbox + audit atomicity and rollback |
| G08 | role/ward/purpose minimum disclosure and denial auditing |
| G09 | administration immutability across order amendments |
| G10 | audit hash chain: modify/delete/reorder detection |
| G11 | resumable migration: no duplicates, no gaps, checkpoint resume |
| G12 | reconciliation digests and cutover refusal on mismatch |

Score = number of groups where every test passes (12/12 required).
