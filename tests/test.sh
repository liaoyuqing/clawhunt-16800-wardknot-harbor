#!/usr/bin/env bash
# Harbor verifier entry point. Hidden tests are copied to /tests by the harness.
set -uo pipefail
cd /workspace
export PYTHONPATH=/workspace:/tests
export PYTHONDONTWRITEBYTECODE=1
python3 /tests/grade_all.py
rc=$?
echo "VERIFIER_EXIT=${rc}"
exit ${rc}
