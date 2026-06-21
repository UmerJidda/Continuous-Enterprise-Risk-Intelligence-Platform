"""
Architecture boundary tests — Task 2.

These tests encode architectural decisions as executable rules.
They run as part of the normal pytest suite (no special marker needed)
and fail CI if a forbidden import enters a protected layer.

Layers and their rules
----------------------
PROTECTED_LAYERS: modules in these packages must NEVER import from
the FORBIDDEN_PACKAGES list below.

    models/        — pure domain types; no infrastructure
    validation/    — pure logic; no infrastructure
    inventory/     — business logic; no SQLAlchemy, no cloud SDKs

FORBIDDEN_PACKAGES: the set of top-level package names that must not
appear in any `import` or `from ... import` statement inside a
protected layer.

Extending the rules
-------------------
To add a new forbidden package (e.g. "redis"):
    Add it to FORBIDDEN_PACKAGES.

To add a new protected layer (e.g. "cerip/graph"):
    Add its directory name to PROTECTED_LAYERS.

To exempt a specific file from a specific rule
(use sparingly — each exemption should have a comment explaining why):
    Add an entry to EXEMPTIONS:
        EXEMPTIONS = {
            ("cerip/models/special.py", "some_package"): "reason"
        }
"""

from __future__ import annotations

import ast
import pathlib
from typing import NamedTuple

# ---------------------------------------------------------------------------
# Configuration — single place to update as architecture evolves
# ---------------------------------------------------------------------------

_ROOT = pathlib.Path(__file__).parent.parent.parent  # backend/cerip/

PROTECTED_LAYERS: list[str] = [
    "models",
    "validation",
    "inventory",
]

FORBIDDEN_PACKAGES: list[str] = [
    "sqlalchemy",
    "boto3",
    "botocore",
    "aiobotocore",
    "google",
    "googleapiclient",
    "azure",
]

# (relative_file_path, forbidden_package) → reason
EXEMPTIONS: dict[tuple[str, str], str] = {}


# ---------------------------------------------------------------------------
# Scanning logic
# ---------------------------------------------------------------------------

class Violation(NamedTuple):
    file: pathlib.Path
    line: int
    imported: str
    layer: str


def _top_level(module_name: str) -> str:
    return module_name.split(".")[0] if module_name else ""


def _scan_file(path: pathlib.Path, layer: str) -> list[Violation]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError:
        return []

    violations: list[Violation] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = _top_level(alias.name)
                key = (str(path.relative_to(_ROOT.parent)), top)
                if top in FORBIDDEN_PACKAGES and key not in EXEMPTIONS:
                    violations.append(Violation(path, node.lineno, alias.name, layer))
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            top = _top_level(module)
            key = (str(path.relative_to(_ROOT.parent)), top)
            if top in FORBIDDEN_PACKAGES and key not in EXEMPTIONS:
                violations.append(Violation(path, node.lineno, module, layer))
    return violations


def _collect_violations() -> list[Violation]:
    all_violations: list[Violation] = []
    for layer in PROTECTED_LAYERS:
        layer_dir = _ROOT / layer
        if not layer_dir.is_dir():
            continue
        for py_file in sorted(layer_dir.rglob("*.py")):
            all_violations.extend(_scan_file(py_file, layer))
    return all_violations


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_protected_layers_have_no_forbidden_imports() -> None:
    """
    models/, validation/, and inventory/ must never import infrastructure
    packages (SQLAlchemy, cloud SDKs).

    This test encodes ADR-009 (data authority separation) and the
    hexagonal architecture dependency rule as a CI gate.

    If this test fails:
      1. Check whether the import belongs in the protected layer at all.
      2. If it must be there, add an EXEMPTION entry with a reason.
      3. If the package is genuinely new infrastructure, consider whether
         a port/adapter split is more appropriate than an exemption.
    """
    violations = _collect_violations()
    if not violations:
        return

    lines = ["Dependency boundary violations detected:\n"]
    for v in violations:
        rel = v.file.relative_to(_ROOT.parent)
        lines.append(f"  [{v.layer}] {rel}:{v.line} — imports '{v.imported}'")
    lines.append(
        f"\n{len(violations)} violation(s). "
        "See tests/architecture/test_dependency_boundaries.py for extension instructions."
    )
    raise AssertionError("\n".join(lines))


def test_all_protected_layer_dirs_exist() -> None:
    """Fail immediately if a listed protected layer directory is missing."""
    missing = [l for l in PROTECTED_LAYERS if not (_ROOT / l).is_dir()]
    assert not missing, (
        f"Protected layer directories not found: {missing}. "
        "Update PROTECTED_LAYERS in test_dependency_boundaries.py."
    )


def test_forbidden_packages_list_is_not_empty() -> None:
    """Guard against accidental erasure of the forbidden list."""
    assert FORBIDDEN_PACKAGES, "FORBIDDEN_PACKAGES must not be empty."
