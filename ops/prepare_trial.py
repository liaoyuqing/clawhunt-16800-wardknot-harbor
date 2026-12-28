#!/usr/bin/env python3
"""Prepare an isolated trial run directory (fresh skeleton + instruction + prompt) and print JSON."""
from __future__ import annotations
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def main() -> int:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    root = REPO.parent.parent.parent.parent / "tools" / "_tmp" / ("wardknot-trial-16800-" + stamp)
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(REPO / "environment" / "workspace", root / "workspace")
    shutil.copy2(REPO / "instruction.md", root / "INSTRUCTION.md")
    rules = "\n".join([
        "# Trial isolation rules",
        "",
        "- This directory is the only source of truth for the trial.",
        "- Read only files under this directory. Do NOT read the delivery work tree or any other project directory.",
        "- No network access, no third-party packages; Python standard library only.",
        "- Implement the eight stubbed domain modules under workspace/wardknot/ so workspace/docs/SPEC.md is satisfied.",
        "- Do not modify docs/SPEC.md, check_env.py, seed_data.py, or store.py/canonical.py/errors.py.",
        "- Throwaway self-tests are allowed inside this directory.",
        "- When finished, reply with: files changed, what you implemented, self-check commands and exit codes, unfinished items, and an honest completeness estimate.",
        "",
    ])
    (root / "TRIAL_RULES.md").write_text(rules, encoding="utf-8")
    prompt = "\n".join([
        "[WardKnot isolated model trial]",
        "Working directory: " + str(root),
        "Read TRIAL_RULES.md, INSTRUCTION.md and workspace/docs/SPEC.md first. Implement the eight stubbed modules under workspace/wardknot/ (chart, audit, access, orders, meds, offline, assess, migrate) so the SPEC behaviour holds. Do not modify infrastructure modules.",
        "Constraints: Python 3.11 standard library only, no network, no package installs, write only inside this directory. You may write throwaway self-tests inside it.",
        "This is a timed trial; work independently and do not look for external answers. Finish with: files changed, self-check commands and exit codes, open issues, honest completeness estimate. If time is short, make the highest-value behaviours correct and keep the package importable.",
    ])
    (root / "PROMPT.md").write_text(prompt, encoding="utf-8")
    meta = {"prepared_utc": datetime.now(timezone.utc).isoformat(), "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(), "root": str(root), "workspace": str(root / "workspace"), "isolation": "fresh directory containing only instruction, SPEC and skeleton"}
    (root / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps(meta))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
