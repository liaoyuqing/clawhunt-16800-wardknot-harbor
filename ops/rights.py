#!/usr/bin/env python3
"""Rights and provenance audit: license, SBOM consistency, synthetic-data determinism."""
from __future__ import annotations
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "solution" / "reference"))
from wardknot import migrate as migrate_mod  # noqa: E402
from wardknot.store import connect, tx  # noqa: E402

OUT = REPO / "evidence" / "ac6" / "rights.json"
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?:\+?\d[\d -]{9,}\d)")


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def seed_rows(seed: int, path: str) -> list:
    conn = connect(path)
    migrate_mod.seed_legacy(conn, n_charts=30, n_orders=45, n_administrations=60, seed=seed)
    rows = []
    for table, cols in (("legacy_charts", migrate_mod.MIG_COLUMNS["charts"]), ("legacy_orders", migrate_mod.MIG_COLUMNS["orders"]), ("legacy_administrations", migrate_mod.MIG_COLUMNS["administrations"])):
        for r in conn.execute(f"SELECT {', '.join(cols)} FROM {table} ORDER BY legacy_id"):
            rows.append([r[c] for c in cols])
    conn.close()
    return rows


def main() -> int:
    checks = {}
    license_text = (REPO / "LICENSE").read_text(encoding="utf-8")
    notice = (REPO / "NOTICE").read_text(encoding="utf-8")
    checks["license_apache2"] = ("Apache License" in license_text and "Version 2.0" in license_text and "AlpineForge" in license_text)
    checks["train_grant"] = ("AI model training" in notice and "evaluation" in notice and "Apache License" in notice)
    sbom = json.loads((REPO / "docs" / "SBOM.json").read_text(encoding="utf-8"))
    third = (REPO / "THIRD_PARTY.md").read_text(encoding="utf-8")
    components = sbom.get("components", [])
    unknown = 0
    comp_checks = []
    for c in components:
        licenses = c.get("licenses") or []
        lic_ids = []
        for lic in licenses:
            inner = lic.get("license", {})
            lic_ids.append(inner.get("id") or inner.get("name") or "")
        has_license = bool([x for x in lic_ids if x])
        if not has_license:
            unknown += 1
        in_third = (c["name"] in third) and (c["version"] in third)
        comp_checks.append({"name": c.get("name"), "version": c.get("version"), "licenses": lic_ids, "has_license": has_license, "listed_in_THIRD_PARTY": in_third})
    checks["sbom_format"] = (sbom.get("bomFormat") == "CycloneDX" and bool(components))
    checks["third_party_complete"] = all(x["has_license"] and x["listed_in_THIRD_PARTY"] for x in comp_checks) and unknown == 0
    checks["unknown_licenses_zero"] = unknown == 0

    tmp = tempfile.mkdtemp(prefix="wardknot-rights-")
    try:
        rows_a = seed_rows(20261228, os.path.join(tmp, "a.db"))
        rows_b = seed_rows(20261228, os.path.join(tmp, "b.db"))
        rows_c = seed_rows(20261299, os.path.join(tmp, "c.db"))
        digest = lambda rows: hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        checks["seed_deterministic"] = digest(rows_a) == digest(rows_b)
        checks["seed_seed_sensitive"] = digest(rows_a) != digest(rows_c)
        flat = ", ".join(str(v) for row in rows_a for v in row if isinstance(v, str))
        checks["no_email_or_phone_in_seed"] = not EMAIL_RE.search(flat) and not PHONE_RE.search(flat)
        prefixes_ok = True
        for row in rows_a[:30]:
            prefixes_ok = prefixes_ok and str(row[1]).startswith("MRN-SYN-") and str(row[3]).startswith("SYN-PAT-") and str(row[6]).startswith("syn-")
        checks["synthetic_prefixes"] = prefixes_ok
        checks["injection_marker_present"] = any(migrate_mod.INJECTION_MARKER in str(v) for row in rows_a for v in row if isinstance(v, str))
        checks["synthetic_all"] = checks["seed_deterministic"] and checks["seed_seed_sensitive"] and checks["no_email_or_phone_in_seed"] and checks["synthetic_prefixes"]
        checks["seed_digests"] = {"seed_20261228_rows": len(rows_a), "seed_digest": digest(rows_a)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    ok = all(v for k, v in checks.items() if isinstance(v, bool))
    report = {"generated_utc": utc_now(), "checks": checks, "components": comp_checks, "unknown": unknown, "ok": ok, "line": "RIGHTS_OK synthetic=all unknown=0 train=allowed" if ok else "RIGHTS_FAIL"}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if ok:
        print("RIGHTS_OK synthetic=all unknown=0 train=allowed")
        return 0
    failed = [k for k, v in checks.items() if isinstance(v, bool) and not v]
    print("RIGHTS_FAIL " + ",".join(failed))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
