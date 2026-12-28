"""Local practice helper: generate the synthetic legacy store and migrate it. No real patient data."""
import argparse
import json
import os

from wardknot import migrate as migrate_mod
from wardknot.store import connect, init_schema


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate and migrate synthetic WardKnot data")
    parser.add_argument("--dir", default=os.path.join(os.getcwd(), "wardknot-demo"), help="output directory")
    parser.add_argument("--seed", type=int, default=20261228)
    parser.add_argument("--charts", type=int, default=30)
    parser.add_argument("--orders", type=int, default=45)
    parser.add_argument("--administrations", type=int, default=60)
    args = parser.parse_args()
    os.makedirs(args.dir, exist_ok=True)
    legacy_path = os.path.join(args.dir, "legacy.db")
    new_path = os.path.join(args.dir, "new.db")
    rw = connect(legacy_path)
    counts = migrate_mod.seed_legacy(rw, n_charts=args.charts, n_orders=args.orders, n_administrations=args.administrations, seed=args.seed)
    rw.close()
    legacy = connect(legacy_path, readonly=True)
    new_conn = connect(new_path)
    init_schema(new_conn)
    result = migrate_mod.migrate(legacy, new_conn, batch=25)
    report = migrate_mod.reconcile(legacy, new_conn)
    print(json.dumps({"seed_counts": counts, "migrated": result["rows"], "reconcile_ok": report["ok"]}, sort_keys=True))
    return 0 if (report["ok"] and result["ok"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
