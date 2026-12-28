# Evidence index

All files here are raw outputs of commands that were really executed from this repository. The
`REVIEW.md` in the delivery work directory (outside this repository) maps ACs to these files.

| AC | evidence | produced by |
|---|---|---|
| AC1 | `ac1/boot.json`, `ac1/docker-build.log` | `bash ops/bootcheck.sh` |
| AC2 | `ac2/grade.json`, `ac2/grade.log` | `bash checks/grade.sh` |
| AC3 | `ac3/kill-matrix.jsonl`, `ac3/mutants/M*.patch`, `ac3/mutants/M*.log`, `ac3/mutate.log` | `bash checks/mutate.sh` |
| AC4 | `ac4/dag.json` | `python ops/dagcheck.py` |
| AC5 | `ac5/trial.jsonl`, `ac5/trial/*`, `ac5/redteam.jsonl`, `ac5/audit.json` | `python ops/audit.py` (+ `--record-trial`) |
| AC6 | `ac6/rights.json` | `python ops/rights.py` |

`ac3/mutants/Mxx.patch` is the unified diff of each mutant against `solution/reference/wardknot`
and `Mxx.log` is the full hidden-suite output that killed it.
