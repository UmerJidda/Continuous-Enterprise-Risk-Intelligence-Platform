# bootstrap/ — Composition Root

## Rule

`bootstrap/` is the **only** location in the codebase permitted to:

- Import `SqlAlchemy*Repository` concrete classes
- Import `Session` or `Engine` from SQLAlchemy
- Construct repository instances
- Wire repository instances into `InventoryService`

## What belongs here

| Allowed | Example |
|---------|---------|
| Dependency construction | `SqlAlchemyAssetRepository(db)` |
| Dependency wiring | `InventoryService(asset_repo=..., history_repo=..., run_repo=...)` |
| Service assembly | `build_inventory_service(db: Session) -> InventoryService` |

## What does NOT belong here

| Forbidden | Reason |
|-----------|--------|
| Business logic | Belongs in `inventory/service.py` |
| Validation logic | Belongs in `validation/` |
| Persistence queries | Belongs in `persistence/repositories.py` |
| Discovery/scan logic | Belongs in `discovery/` (Phase 1B+) |
| Error handling | Belongs at call sites |

## Why this rule exists

Without a single wiring point, SQLAlchemy `Session` and concrete repository
classes leak throughout the codebase — into services, tests, and API handlers.
This breaks the hexagonal architecture pattern: domain logic starts depending
on infrastructure types.

The composition root pattern enforces the dependency inversion rule: the only
place that knows "which concrete class satisfies this port contract" is the one
place that does the wiring.

## Adding a new service

1. Define port contracts in the service's `ports.py` (Protocol-based).
2. Implement repository classes in `persistence/repositories.py`.
3. Add a `build_<service>_service(db: Session) -> <ServiceClass>` function
   here in `bootstrap/__init__.py`.
4. Call it from FastAPI dependencies or test fixtures.
5. Never import concrete repository classes outside of `bootstrap/` or `persistence/`.

## Architectural test

`cerip/tests/architecture/test_dependency_boundaries.py` enforces that
`inventory/`, `models/`, and `validation/` never import SQLAlchemy.
The composition root is the intentional exception — it is not in those
protected layers.
