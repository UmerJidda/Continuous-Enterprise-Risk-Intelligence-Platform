"""
Jinja2 template registry — imported by pages, not by app.py.

Kept in its own module so the import graph is acyclic:
  app.py  →  web/  →  pages.py  →  templates_registry.py  (no back-edge)
"""

from __future__ import annotations

from pathlib import Path

from fastapi.templating import Jinja2Templates

_BASE = Path(__file__).parent

_templates: Jinja2Templates | None = None


def get_templates() -> Jinja2Templates:
    global _templates
    if _templates is None:
        _templates = Jinja2Templates(directory=str(_BASE / "templates"))
    return _templates
