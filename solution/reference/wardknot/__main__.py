"""Minimal module entry point: python -m wardknot --version."""
from __future__ import annotations

import sys

from . import __version__


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args and args[0] == "--version":
        print(f"wardknot {__version__}")
        return 0
    print("usage: python -m wardknot --version")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
