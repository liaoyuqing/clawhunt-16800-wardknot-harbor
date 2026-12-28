#!/usr/bin/env bash
# Grade the reference solution and the empty skeleton against the held-out 12-group suite.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "${HERE}/.." && pwd)"
PY="${PYTHON:-}"
if [ -z "${PY}" ]; then
  if command -v python3 >/dev/null 2>&1; then PY=python3; else PY=python; fi
fi
mkdir -p "${REPO}/evidence/ac2"
"${PY}" "${REPO}/checks/grade.py" --json "${REPO}/evidence/ac2/grade.json" 2>&1 | tee "${REPO}/evidence/ac2/grade.log"
