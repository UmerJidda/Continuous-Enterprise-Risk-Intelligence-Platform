"""
Composition root.

This is the only place in the system that knows about:
  - SqlAlchemy*Repository concrete classes
  - SessionLocal / Session factory
  - InventoryService constructor arguments

Usage in FastAPI (Phase 1B):

    from cerip.bootstrap import build_inventory_service
    from cerip.persistence.database import get_session

    def get_inventory_service(db: Session = Depends(get_db)):
        return build_inventory_service(db)

Usage in tests that need a real DB:

    from cerip.bootstrap import build_inventory_service
    service = build_inventory_service(db_session)

Usage in tests that do NOT need a DB:

    # Inject fakes directly — do not use this module at all.
    from cerip.tests.fakes import FakeAssetRepository, ...
    service = InventoryService(FakeAssetRepository(), ...)
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from cerip.inventory.service import InventoryService
from cerip.persistence.repositories import (
    SqlAlchemyAssetHistoryRepository,
    SqlAlchemyAssetRepository,
    SqlAlchemyDiscoveryRunRepository,
)


def build_inventory_service(db: Session) -> InventoryService:
    """
    Wire a fully-configured InventoryService from a SQLAlchemy Session.

    This is the single wiring point.  Everything outside this function
    sees only the InventoryService interface and repository port contracts.
    """
    return InventoryService(
        asset_repo=SqlAlchemyAssetRepository(db),
        history_repo=SqlAlchemyAssetHistoryRepository(db),
        run_repo=SqlAlchemyDiscoveryRunRepository(db),
    )
