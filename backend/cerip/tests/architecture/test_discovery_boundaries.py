"""
Architecture boundary tests — Phase 1B discovery layer — Task 8.

Proves two guarantees:

1. discovery/ IS ALLOWED to import google-cloud / google-api-python-client.
   (These imports are the whole point of the layer — it's the infrastructure adapter.)

2. inventory/, models/, and validation/ still CANNOT import google.* even after
   Phase 1B is merged.

Method: static AST scan (same approach as test_dependency_boundaries.py).
The discovery/ layer is deliberately NOT in PROTECTED_LAYERS — it is the
adapter layer and is expected to carry provider SDK imports.
"""

from __future__ import annotations

import ast
import pathlib

_ROOT = pathlib.Path(__file__).parent.parent.parent  # backend/cerip/


def _imports_google(path: pathlib.Path) -> bool:
    """Return True if the file imports any google.* top-level package."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] == "google":
                    return True
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if module.split(".")[0] == "google":
                return True
    return False


def test_protected_layers_do_not_import_google() -> None:
    """
    models/, validation/, and inventory/ must never import google.*.

    This confirms that Phase 1B did not accidentally pull a cloud SDK import
    into a protected layer.
    """
    protected = ["models", "validation", "inventory"]
    violations: list[str] = []
    for layer in protected:
        layer_dir = _ROOT / layer
        if not layer_dir.is_dir():
            continue
        for py_file in sorted(layer_dir.rglob("*.py")):
            if _imports_google(py_file):
                rel = py_file.relative_to(_ROOT.parent)
                violations.append(str(rel))

    assert not violations, (
        "Protected layer(s) imported google.*:\n"
        + "\n".join(f"  {v}" for v in violations)
    )


def test_discovery_gcp_auth_references_google() -> None:
    """
    discovery/gcp/auth.py MUST reference google (lazy import inside a function).

    This test would catch an accidental removal of the GCP auth implementation.
    We check the source text rather than the AST because the import is inside
    a function body (lazy import pattern) and AST walk still finds it.
    """
    auth_file = _ROOT / "discovery" / "gcp" / "auth.py"
    assert auth_file.exists(), f"Expected {auth_file} to exist."
    source = auth_file.read_text(encoding="utf-8")
    assert "google.auth" in source, (
        f"{auth_file.relative_to(_ROOT.parent)} does not reference 'google.auth'. "
        "The GCP authenticator must import the google-auth SDK."
    )


def test_discovery_gcp_collector_references_googleapiclient() -> None:
    """
    discovery/gcp/collector.py MUST reference googleapiclient.

    Sanity check that the collector actually uses the GCP SDK rather than
    being replaced with a stub that would pass the other tests but do nothing.
    """
    collector_file = _ROOT / "discovery" / "gcp" / "collector.py"
    assert collector_file.exists(), f"Expected {collector_file} to exist."
    source = collector_file.read_text(encoding="utf-8")
    assert "googleapiclient" in source, (
        f"{collector_file.relative_to(_ROOT.parent)} does not reference 'googleapiclient'. "
        "The GCP collector must import google-api-python-client."
    )


def test_discovery_does_not_bypass_inventory_ports() -> None:
    """
    discovery/ must not import cerip.persistence directly.

    Persistence access must go through InventoryService (and therefore through
    the port contracts).  Bypassing the ports would break the hexagonal
    architecture guarantee from Phase 1A.
    """
    discovery_dir = _ROOT / "discovery"
    violations: list[str] = []

    if not discovery_dir.is_dir():
        return

    for py_file in sorted(discovery_dir.rglob("*.py")):
        try:
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if module.startswith("cerip.persistence"):
                    rel = py_file.relative_to(_ROOT.parent)
                    violations.append(f"{rel}:{node.lineno} imports {module!r}")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("cerip.persistence"):
                        rel = py_file.relative_to(_ROOT.parent)
                        violations.append(f"{rel}:{node.lineno} imports {alias.name!r}")

    assert not violations, (
        "discovery/ must not import cerip.persistence directly.\n"
        "Route all persistence through InventoryService:\n"
        + "\n".join(f"  {v}" for v in violations)
    )
