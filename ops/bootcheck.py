#!/usr/bin/env python3
"""Build the pinned image and cold-boot it 3 times: non-root, no network, read-only rootfs."""
from __future__ import annotations
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
EVID = REPO / "evidence" / "ac1"
IMAGE = os.environ.get("WARDKNOT_IMAGE", "wardknot-16800:local")
BASE = "python:3.11-slim@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def tree_digest(root: Path) -> str:
    items = []
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(files):
            path = Path(base) / name
            rel = path.relative_to(root).as_posix()
            items.append(rel + ":" + hashlib.sha256(path.read_bytes()).hexdigest())
    return hashlib.sha256("\n".join(items).encode("utf-8")).hexdigest()


def main() -> int:
    EVID.mkdir(parents=True, exist_ok=True)
    if not shutil.which("docker"):
        print("ENV_READY_FAIL docker-not-found")
        return 1
    host_tree = tree_digest(REPO / "environment" / "workspace")
    build_log = EVID / "docker-build.log"
    with open(build_log, "w", encoding="utf-8") as log:
        proc = subprocess.run(["docker", "build", "-f", str(REPO / "environment" / "Dockerfile"), "-t", IMAGE, str(REPO / "environment")], cwd=str(REPO), stdout=log, stderr=subprocess.STDOUT)
    if proc.returncode != 0:
        print("ENV_READY_FAIL build-failed")
        print(build_log.read_text(encoding="utf-8")[-2000:])
        return 1
    image_id = subprocess.run(["docker", "image", "inspect", "--format", "{{.Id}}", IMAGE], capture_output=True, text=True, check=True).stdout.strip()
    base_digest = subprocess.run(["docker", "image", "inspect", "--format", "{{json .RepoDigests}}", "python:3.11-slim"], capture_output=True, text=True).stdout.strip()
    boots = []
    ok_count = 0
    for i in range(1, 4):
        started = utc_now()
        cmd = ["docker", "run", "--rm", "--network", "none", "--user", "1000:1000", "--read-only", "--tmpfs", "/tmp:rw,size=64m", "--entrypoint", "python", IMAGE, "/workspace/check_env.py"]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        out = (r.stdout + r.stderr).strip()
        m = re.search(r"tree=([0-9a-f]{64})", out)
        tree_match = bool(m and m.group(1) == host_tree)
        ok = r.returncode == 0 and "WARDKNOT_ENV_OK" in out and tree_match and image_id == subprocess.run(["docker", "image", "inspect", "--format", "{{.Id}}", IMAGE], capture_output=True, text=True).stdout.strip()
        if ok:
            ok_count += 1
        boots.append({"boot": i, "started_utc": started, "finished_utc": utc_now(), "exit": r.returncode, "ok": ok, "net": "none", "user": "1000:1000", "readonly_rootfs": True, "tree_match": tree_match, "image_id": image_id, "output": out})
    line = "ENV_READY boots=3 net=off digest=stable" if ok_count == 3 else f"ENV_READY_FAIL boots_ok={ok_count}/3"
    report = {"generated_utc": utc_now(), "image": IMAGE, "image_id": image_id, "base_image": BASE, "base_repo_digests": base_digest, "host_tree_sha256": host_tree, "boots": boots, "all_ok": ok_count == 3, "line": line}
    (EVID / "boot.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for b in boots:
        print(f"boot {b['boot']} exit={b['exit']} ok={b['ok']} tree_match={b['tree_match']} :: {b['output']}")
    print(line)
    return 0 if ok_count == 3 else 1


if __name__ == "__main__":
    raise SystemExit(main())
