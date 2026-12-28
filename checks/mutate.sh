#!/usr/bin/env bash
# Run the 32-mutant kill matrix; tee the output into evidence/ac3/mutate.log.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "${HERE}/.." && pwd)"
PY="${PYTHON:-}"
if [ -z "${PY}" ]; then
  for cand in python3 python python.exe python3.exe; do
    if command -v "${cand}" >/dev/null 2>&1 && "${cand}" -c 'import sys' >/dev/null 2>&1; then PY="${cand}"; break; fi
  done
fi
mkdir -p "${REPO}/evidence/ac3"
"${PY}" "${REPO}/checks/mutate.py" "$@" 2>&1 | tee "${REPO}/evidence/ac3/mutate.log"
