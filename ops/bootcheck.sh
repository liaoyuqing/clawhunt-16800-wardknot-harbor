#!/usr/bin/env bash
# Cold-boot reproducibility check: build pinned image, run 3 non-root/offline/read-only boots.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "${HERE}/.." && pwd)"
PY="${PYTHON:-}"
if [ -z "${PY}" ]; then
  for cand in python3 python python.exe python3.exe; do
    if command -v "${cand}" >/dev/null 2>&1 && "${cand}" -c 'import sys' >/dev/null 2>&1; then
      PY="${cand}"
      break
    fi
  done
fi
if [ -z "${PY}" ]; then
  echo "ENV_READY_FAIL python-not-found"
  exit 1
fi
exec "${PY}" "${REPO}/ops/bootcheck.py"
