"""Generate the empty-submission skeleton from the reference package (AST based)."""
from __future__ import annotations

import ast
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
REF = REPO / "solution" / "reference" / "wardknot"
OUT = REPO / "environment" / "workspace" / "wardknot"
INFRA = {"__init__.py", "__main__.py", "errors.py", "canonical.py", "store.py"}
DOMAIN = {"chart.py", "orders.py", "meds.py", "offline.py", "assess.py", "access.py", "audit.py", "migrate.py"}


class Stubber(ast.NodeTransformer):
    def __init__(self, module_name: str):
        self.module_name = module_name

    def _stub_body(self, node, qualname: str):
        doc = None
        if node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant) and isinstance(node.body[0].value.value, str):
            doc = node.body[0]
        raise_node = ast.Raise(
            exc=ast.Call(
                func=ast.Name(id="NotImplementedError", ctx=ast.Load()),
                args=[ast.Constant(value=f"implement {self.module_name}.{qualname}")],
                keywords=[],
            ),
            cause=None,
        )
        node.body = ([doc] if doc is not None else []) + [raise_node]
        return node

    def visit_FunctionDef(self, node):
        return self._stub_body(node, node.name)

    def visit_AsyncFunctionDef(self, node):
        return self._stub_body(node, node.name)

    def visit_ClassDef(self, node):
        new_body = []
        for child in node.body:
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                new_body.append(self._stub_body(child, node.name + "." + child.name))
            else:
                new_body.append(child)
        node.body = new_body
        return node


def stub_source(src: str, module_name: str) -> str:
    tree = ast.parse(src)
    tree = Stubber(module_name).visit(tree)
    ast.fix_missing_locations(tree)
    text = ast.unparse(tree)
    header = "# Skeleton: implement every function below according to docs/SPEC.md.\n"
    return header + text + "\n"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for name in sorted(INFRA | DOMAIN):
        src = (REF / name).read_text(encoding="utf-8")
        if name in INFRA:
            (OUT / name).write_text(src, encoding="utf-8")
        else:
            (OUT / name).write_text(stub_source(src, name[:-3]), encoding="utf-8")
    print(f"SKELETON_OK files={len(INFRA | DOMAIN)} domain={len(DOMAIN)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
