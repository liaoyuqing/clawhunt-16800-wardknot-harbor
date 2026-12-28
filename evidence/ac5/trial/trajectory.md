# WardKnot T1 模型试做记录（隔离）

- trial_id: T1
- model: deepseek-v4.1-flash via DeepSeek Harness fresh-context subagent (runtime default)
- isolation: fresh subagent; separate directory containing only instruction.md, docs/SPEC.md and the empty skeleton; no access to reference solution or hidden tests
- prompt_sha256: c52a420a4004157d51d06de72679ae3083e74a2c6d105f7da46386954087a41d
- started_utc: 2026-12-28T09:51:54.399Z
- trial_root: tools/_tmp/wardknot-trial-16800-20261228T095044Z
- note: full tool-call stream is retained by the DSH runtime; this file records the reproducible trace available to the parent (metadata, final report, hidden-suite log, changed-file hashes under evidence/ac5/trial/).

## 子代理最终回复（原文）

## WardKnot 隔离试用最终结果

**结论：八个领域模块均已实现，包可正常导入；环境检查、端到端种子迁移与自测全部通过，退出码均为 0。** 全程 Python 3.11.9 标准库、无网络、无安装包、仅写入试用目录。

### 变更文件
仅修改 `workspace/wardknot/` 下 8 个骨架文件：
- `chart.py`、`audit.py`、`access.py`、`orders.py`、`meds.py`、`offline.py`、`assess.py`、`migrate.py`

未修改基础设施与规范文件（修改时间仍为 17:46:54）：`errors.py`、`canonical.py`、`store.py`、`__init__.py`、`__main__.py`、`docs/SPEC.md`、`check_env.py`、`seed_data.py`。临时自测脚本保留在包外的 `<试用目录>/_selftest.py`；生成的临时数据库与 `__pycache__` 已清理。

### 实现内容（对应 12 个评分分组）
1. **chart**：有序分段校验（`{}` 与缺失区分、`x-*` 原样保留）、保留插入顺序的紧凑 `payload_json`、对完整签名对象做 HMAC-SHA256、版本链与 `prev_hash`、`expected_version` 乐观锁、只追加不更新、`verify_chart` 按 `not_found / version_gap / prev_hash / content_hash / signature` 检出篡改。
2. **audit**：`append_audit` 在调用方已有事务时直接加入，否则自开事务；同步维护 `audit_anchor`；`verify_audit` 检出 `modify / delete（含尾删）/ reorder`，空日志合法。
3. **access**：按 `POLICY` 的 role/ward/purpose 最小披露；四类拒绝先持久化 `access_denied` 审计再抛 `AccessDenied`；医生全量、护士/药师按允许段返回并列出 `redacted`、审计员仅元数据；成功读取写 `read_chart` 审计。
4. **orders**：`draft→reviewed→active→completed/stopped` 状态机、禁止自审、乐观版本冲突（`BEGIN IMMEDIATE` 串行化并发）、创建校验（就诊/归属/重复/剂量/UTC）、修订字段子集与剂量时间复验、`snapshot_hash` 覆盖除自身外全部列、处方版本保留历史。
5. **meds**：单写事务内按规范顺序校验并拒绝（`ADMIN_ID_REQUIRED`、`NURSE_REQUIRED`、`TIME_FORMAT`、`ORDER_NOT_ACTIVE`、`WRISTBAND`、`DOSE_RANGE` 含 bool/float 拒绝、`ROUTE` 精确、`TIME_WINDOW` 双端闭区间、`PRN_REASON`、`DUPLICATE`）；存储 `order_version` 与 `record_hash`，给药记录为不可变快照。
6. **offline**：按事件 ID 幂等：同载荷 `duplicate`，异载荷 `conflict/OFFLINE_CONFLICT`；严格更早事件记 `stale` 不改状态；其余经 `administer("off-"+event_id)`；拒绝事件记录 `applied=0` 与错误码且不推进状态；按订单独立维护 `offline_state`，每事件原子提交。
7. **assess**：整数评分（拒绝 bool）、UTC 校验、病历存在与重复评估校验、`high >= 5`；同一事务写入评估、告警、outbox、审计；任何 SQLite 失败（含触发器 ABORT / ROLLBACK）整体回滚并抛 `WardKnotError("OUTBOX_FAILED")`。
8. **migrate**：确定性合成种子数据（`MRN-SYN-*`、`SYN-PAT-*`、`SYN-DRUG-*`、`syn-*` 用户；护理备注同时包含 `INJECTION_MARKER` 字面量与完整标记文本并原样迁移）；按 `legacy_id` 升序、每批事务复制并更新 `migration_state`、写 `migration_runs`；`crash_after` 计数触发 `MigrationInterrupted({table, attempted_this_run, committed_rows})` 回滚当前批；断点续跑无重复无缺口且完整后不再新增运行记录；`reconcile` 输出缺失/多余键、字段/版本/行摘要差异及表级摘要；`cutover` 先提交 `emr_control`（`legacy_readonly='1'`、`cutover_at`、`cutover/new` 或 `refused/legacy`），不一致时提交拒绝状态后抛 `CutoverRefused`，且从不写 legacy 库。

### 自检命令与退出码
| 命令 | 退出码 | 关键输出 |
|---|---|---|
| `python check_env.py` | 0 | `WARDKNOT_ENV_OK python=3.11.9 sqlite=3.45.1 tables=18 package=1.0.0 tree=d493bf378f84c0e4eecd224c8ce3cc4c7f438813fa0e53ef9a4fef30341b757d` |
| `python seed_data.py --dir <试用目录>\_final_seed` | 0 | `{"migrated":{"administrations":60,"charts":30,"orders":45},"reconcile_ok":true,"seed_counts":{...}}` |
| `python -m compileall -q wardknot` | 0 | 无错误 |
| `python -c "import wardknot.chart, ...(8 个模块)"` | 0 | `IMPORT_ALL_OK` |
| `python _selftest.py`（试用目录根） | 0 | `SUMMARY passed=17 failed=0 total=17` |

自测 17 组覆盖：分段/扩展键/顺序、签名绑定与 6 类篡改、错误密钥、版本缺口、审计链全类篡改及事务加入回滚、访问披露与 9 次拒绝审计及未签名病历、订单校验/状态机/自审/修订、2 线程 chart 签名 + 2 线程 transition + 2 线程 amend 均“恰一成功、另一版本冲突”、给药边界/腕带/PRN/重复、修订后给药快照不变、离线重复/冲突/过期/拒绝/跨订单独立、评估原子回滚（ABORT 触发器）、种子确定性与注入标记、跨表崩溃与续跑（含批边界、首行崩溃）、对账缺行/多行/字段/版本差异、cutover 成功与拒绝且 legacy 文件 SHA-256 前后不变。另有临时边界检查：`crash_after=0` 立即中断且零行零状态；`RAISE(ROLLBACK)` 触发器同样得到 `OUTBOX_FAILED` 且五张表全空、审计链完好。

### 开放问题 / 规范留白处的取舍
1. `verify_chart`：已注册但无签名版本返回 `not_found`；`version` 按“上界过滤”处理（超过最大版本时只校验已有版本，不额外报 gap）。
2. `current_order` 与 `get_order` 都返回全部列（含 `snapshot_hash`）；`get_chart` 额外含 `payload_json`，`sign_chart` 返回规范列出的 9 个键。
3. `migration_state` / `migration_runs` 的 `table_name` 使用逻辑名 `charts/orders/administrations`；状态行在首批次提交时按需 upsert（不预置全零行）。
4. `sign_assessment` 返回的 `outbox_payload` 为 canonical JSON 字符串；审计行使用 `ward=chart.ward`、`purpose='assessment'`；告警文案为 `Assessment <id> scored <score> (<level> risk)`（文案规范未指定）。
5. `administer` 对不存在医嘱让 `current_order` 的 `ORDER_NOT_FOUND` 传播，而非映射为 `AdminRejected`。
6. `access` 将已注册未签名病历按 `CHART_NOT_FOUND` 拒绝并留审计；审计字段非字符串时做字符串化以保证拒绝审计可落库。
7. 非法 `batch`/`crash_after` 入参使用额外的 `MIGRATION_INVALID` 错误码（正常规范调用不会触发）。

### 完整性估计
**约 90%**：12/12 功能分组均已端到端实现并通过 17 组本地自测；剩余风险主要来自上述规范未明确约定的字段命名、返回形态与边界语义，以及无法直接运行的隐藏测试套件对个别措辞的精确断言。
