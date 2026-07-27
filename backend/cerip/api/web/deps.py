"""
FastAPI dependency providers for the web layer.

Centralised here so all page handlers use the same wiring.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from cerip.bootstrap import build_inventory_service
from cerip.inventory.service import InventoryService
from cerip.persistence.database import get_db


def _get_inventory_service(db: Session = Depends(get_db)) -> InventoryService:
    return build_inventory_service(db)


InventoryServiceDep = Annotated[InventoryService, Depends(_get_inventory_service)]
