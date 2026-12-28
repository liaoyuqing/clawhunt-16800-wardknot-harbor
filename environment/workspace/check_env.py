"""Environment smoke check: schema creation plus deterministic workspace tree digest."""
import hashlib
import os
import sqlite3
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from wardknot import __version__
from wardknot.store import connect, init_schema

EXPECTED_TABLES = 18


def tree_digest(root: str) -> str:
    items = []
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(files):
            path = os.path.join(base, name)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            with open(path, "rb") as handle:
                digest = hashlib.sha256(handle.read()).hexdigest()
            items.append(rel + ":" + digest)
    return hashlib.sha256("\n".join(items).encode("utf-8")).hexdigest()


def main() -> int:
    workdir = tempfile.mkdtemp(prefix="wardknot-env-")
    conn = connect(os.path.join(workdir, "env.db"))
    init_schema(conn)
    tables = conn.execute("SELECT COUNT(*) AS n FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchone()["n"]
    conn.close()
    if tables != EXPECTED_TABLES:
        print(f"WARDKNOT_ENV_FAIL tables={tables} expected={EXPECTED_TABLES}")
        return 1
    tree = tree_digest(HERE)
    print(f"WARDKNOT_ENV_OK python={sys.version.split()[0]} sqlite={sqlite3.sqlite_version} tables={tables} package={__version__} tree={tree}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
