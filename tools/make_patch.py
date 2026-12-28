"""Generate solution/reference.patch (unified diff from empty skeleton to reference)."""
import difflib
import pathlib

REPO = pathlib.Path(__file__).resolve().parent.parent
SRC = REPO / "environment" / "workspace" / "wardknot"
REF = REPO / "solution" / "reference" / "wardknot"
OUT = REPO / "solution" / "reference.patch"


def main() -> int:
    chunks = []
    changed = 0
    for ref_file in sorted(REF.glob("*.py")):
        name = ref_file.name
        old = (SRC / name).read_text(encoding="utf-8").splitlines(keepends=True)
        new = ref_file.read_text(encoding="utf-8").splitlines(keepends=True)
        if old == new:
            continue
        changed += 1
        rel = "wardknot/" + name
        diff = list(difflib.unified_diff(old, new, fromfile="a/" + rel, tofile="b/" + rel, n=3))
        chunks.append("diff --git a/" + rel + " b/" + rel + "\n")
        chunks.extend(diff)
    OUT.write_text("".join(chunks), encoding="utf-8")
    print(f"PATCH_OK files_changed={changed} bytes={OUT.stat().st_size}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
