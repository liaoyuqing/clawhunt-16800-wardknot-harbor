#!/usr/bin/env bash
# Harbor reference solution: copy the complete reference modules over the skeleton.
set -euo pipefail
WORKSPACE="${WARDKNOT_WORKSPACE:-/workspace}"
SOLDIR="${WARDKNOT_SOLUTION_DIR:-/solution}"
cp "${SOLDIR}/reference/wardknot/"*.py "${WORKSPACE}/wardknot/"
cd "${WORKSPACE}"
python check_env.py
