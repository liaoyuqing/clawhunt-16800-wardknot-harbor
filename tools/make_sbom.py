#!/usr/bin/env python3
"""Generate docs/SBOM.json (CycloneDX 1.5, deterministic serial) from the real pinned artifacts."""
from __future__ import annotations
import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BASE_DIGEST = "460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d"


def tree_digest(root: Path) -> str:
    items = []
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(files):
            p = Path(base) / name
            items.append(p.relative_to(root).as_posix() + ":" + hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest())
    return hashlib.sha256("\n".join(items).encode("utf-8")).hexdigest()


def main() -> int:
    ws = tree_digest(REPO / "environment" / "workspace")
    ref = tree_digest(REPO / "solution" / "reference" / "wardknot")
    tests = tree_digest(REPO / "tests")
    app_serial = str(uuid.uuid5(uuid.NAMESPACE_URL, "https://clawhunt.local/wardknot-harbor/1.0.0"))
    sbom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": "urn:uuid:" + app_serial,
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "tools": [{"name": "wardknot-make-sbom", "version": "1.0"}],
            "component": {
                "type": "application", "bom-ref": "wardknot-harbor@1.0.0", "name": "wardknot-harbor", "version": "1.0.0",
                "licenses": [{"license": {"id": "Apache-2.0"}}],
                "properties": [
                    {"name": "workspace_tree_sha256", "value": ws},
                    {"name": "reference_tree_sha256", "value": ref},
                    {"name": "tests_tree_sha256", "value": tests},
                ],
            },
        },
        "components": [
            {
                "type": "container", "bom-ref": "python:3.11-slim", "name": "python", "version": "3.11-slim",
                "licenses": [{"license": {"id": "PSF-2.0"}}],
                "hashes": [{"alg": "SHA-256", "content": BASE_DIGEST}],
                "externalReferences": [{"type": "distribution", "url": "https://hub.docker.com/_/python"}],
                "properties": [{"name": "dockerRepoDigest", "value": "python@sha256:" + BASE_DIGEST}, {"name": "distro", "value": "Debian 12 bookworm-slim"}],
            },
            {
                "type": "library", "bom-ref": "cpython@3.11.18", "name": "CPython", "version": "3.11.18",
                "licenses": [{"license": {"id": "PSF-2.0"}}],
                "externalReferences": [{"type": "website", "url": "https://www.python.org/"}],
                "properties": [{"name": "bundledIn", "value": "python:3.11-slim"}, {"name": "usage", "value": "interpreter and standard library only"}],
            },
            {
                "type": "library", "bom-ref": "sqlite@3.40.1", "name": "SQLite", "version": "3.40.1",
                "licenses": [{"license": {"name": "Public Domain"}}],
                "externalReferences": [{"type": "website", "url": "https://www.sqlite.org/"}],
                "properties": [{"name": "bundledIn", "value": "python:3.11-slim"}, {"name": "hostVersionUsedForEvidence", "value": "3.46.1"}],
            },
        ],
    }
    out = REPO / "docs" / "SBOM.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(sbom, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"SBOM_OK components={len(sbom['components'])} file=docs/SBOM.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
