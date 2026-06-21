"""
Transaction atomicity tests — Task 1.

These tests prove that all repository operations within a single
InventoryService call share one SQLAlchemy Session and therefore one
database transaction.  A failure in any repository rolls back all
prior writes made in the same call.

Architecture being validated
-----------------------------
bootstrap.build_inventory_service(db) passes the SAME Session object
to all three repository constructors.  Repositories use flush() only —
never commit().  The caller (FastAPI request handler, or the test
fixture) owns the transaction boundary.

This means:

    process_asset()   →  asset_repo.upsert() + history_repo.record()
    mark_asset_deleted() → asset_repo.mark_deleted() + history_repo.record()

...are each atomic.  If history_repo.record() raises after
asset_repo.upsert() has already flushed, rolling back the session
reverts the asset write too.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker, Session

from cerip.inventory.ports import AssetHistoryEntry, AssetHistoryRepositoryPort
from cerip.inventory.service import InventoryService
from cerip.models.enums import ChangeType
from cerip.persistence.orm import AssetORM, Base
from cerip.persistence.repositories import (
    SqlAlchemyAssetHistoryRepository,
    SqlAlchemyAssetRepository,
    SqlAlchemyDiscoveryRunRepository,
)
from cerip.validation.identity import generate_asset_id


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

class _BrokenHistoryRepo:
    """History repository that always raises on record()."""

    def record(
        self,
        asset_id: str,
        change_type: ChangeType,
        old_value: dict | None,
        new_value: dict | None,
    ) -> AssetHistoryEntry:
        raise RuntimeError("SIMULATED history write failure")

    def list_for_asset(self, asset_id: str, limit: int = 50) -> list[AssetHistoryEntry]:
        return []


def _make_isolated_session() -> tuple[Session, Engine]:
    """
    Create a fresh in-memory SQLite engine + session completely independent
    of the conftest fixture.  Used so we can control commit/rollback manually.
    """
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def fk_on(conn, _):  # type: ignore[misc]
        conn.cursor().execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    Session_: sessionmaker[Session] = sessionmaker(bind=engine)
    return Session_(), engine


# ---------------------------------------------------------------------------
# Task 1a — Prove all repos share the same Session identity
# ---------------------------------------------------------------------------

class TestSharedSession:
    def test_all_repos_share_session_object(self, db_session: Session) -> None:
        """
        build_inventory_service passes one Session to all three repos.
        All three must hold identical object references (same id()).
        """
        from cerip.bootstrap import build_inventory_service
        from cerip.persistence.repositories import (
            SqlAlchemyAssetRepository,
            SqlAlchemyAssetHistoryRepository,
            SqlAlchemyDiscoveryRunRepository,
        )

        svc = build_inventory_service(db_session)
        # Narrow to concrete types so mypy knows about ._db
        assert isinstance(svc._assets, SqlAlchemyAssetRepository)
        assert isinstance(svc._history, SqlAlchemyAssetHistoryRepository)
        assert isinstance(svc._runs, SqlAlchemyDiscoveryRunRepository)
        assert id(svc._assets._db) == id(db_session), "asset_repo has wrong session"
        assert id(svc._history._db) == id(db_session), "history_repo has wrong session"
        assert id(svc._runs._db) == id(db_session), "run_repo has wrong session"

    def test_repos_use_flush_not_commit(self) -> None:
        """
        Repositories must call flush() (stage into session) but never
        commit() (which would create an independent transaction boundary).
        """
        import inspect
        import cerip.persistence.repositories as r

        for cls in [
            r.SqlAlchemyAssetRepository,
            r.SqlAlchemyAssetHistoryRepository,
            r.SqlAlchemyDiscoveryRunRepository,
        ]:
            src = inspect.getsource(cls)
            commit_calls = src.count(".commit()")
            assert commit_calls == 0, (
                f"{cls.__name__} calls commit() {commit_calls} time(s). "
                "Repositories must never commit — the caller owns the transaction."
            )


# ---------------------------------------------------------------------------
# Task 1b — Rollback proof: history failure reverts asset write
# ---------------------------------------------------------------------------

class TestAtomicRollback:
    def test_history_failure_reverts_asset_write(self) -> None:
        """
        Scenario:
            1. asset_repo.upsert() flushes successfully (visible in identity map).
            2. history_repo.record() raises RuntimeError.
            3. Caller rolls back the session.

        Assert:
            - Asset is NOT present in a subsequent session.
            - No history entry exists.

        This proves that flush()-only repositories participate correctly
        in caller-owned transaction semantics.
        """
        db, engine = _make_isolated_session()

        asset_id = generate_asset_id("aws", "ec2_instance", "i-atomic-test")

        svc = InventoryService(
            asset_repo=SqlAlchemyAssetRepository(db),
            history_repo=_BrokenHistoryRepo(),
            run_repo=SqlAlchemyDiscoveryRunRepository(db),
        )

        with pytest.raises(RuntimeError, match="SIMULATED history write failure"):
            svc.process_asset(
                provider="aws",
                asset_type="ec2_instance",
                native_id="i-atomic-test",
                name="atomicity-probe",
                region="us-east-1",
                account_id=None,
                metadata={},
            )

        # Asset is in the session identity map (flush was called) but NOT committed
        in_map = db.get(AssetORM, asset_id)
        assert in_map is not None, (
            "Asset should be in session identity map (flush happened) "
            "but not yet committed to the DB."
        )

        # Roll back the session — this is what the caller (FastAPI exception
        # handler or test fixture) does on error
        db.rollback()

        # Open a brand-new session against the same engine — no identity map cache
        Session2 = sessionmaker(bind=engine)
        db2 = Session2()
        try:
            post_rollback = db2.get(AssetORM, asset_id)
            assert post_rollback is None, (
                f"Asset {asset_id!r} must not exist after rollback. "
                "If this fails, a repository called commit() directly."
            )
        finally:
            db2.close()

        db.close()
        engine.dispose()

    def test_successful_call_is_visible_after_commit(self) -> None:
        """
        Counterpart to the rollback test: a successful process_asset()
        followed by an explicit commit IS visible in a new session.
        """
        db, engine = _make_isolated_session()

        svc = InventoryService(
            asset_repo=SqlAlchemyAssetRepository(db),
            history_repo=SqlAlchemyAssetHistoryRepository(db),
            run_repo=SqlAlchemyDiscoveryRunRepository(db),
        )

        asset, _ = svc.process_asset(
            provider="aws",
            asset_type="ec2_instance",
            native_id="i-commit-test",
            name="commit-probe",
            region="us-east-1",
            account_id=None,
            metadata={},
        )
        db.commit()

        Session2 = sessionmaker(bind=engine)
        db2 = Session2()
        try:
            found = db2.get(AssetORM, asset.asset_id)
            assert found is not None, "Asset must persist after explicit commit."
            assert found.name == "commit-probe"
        finally:
            db2.close()

        db.close()
        engine.dispose()

    def test_partial_update_rollback(self) -> None:
        """
        Scenario: mark_asset_deleted() calls mark_deleted() then record().
        If history write fails, the asset state must NOT flip to DELETED.
        """
        db, engine = _make_isolated_session()

        # First insert the asset with a clean setup
        real_history = SqlAlchemyAssetHistoryRepository(db)
        svc_create = InventoryService(
            asset_repo=SqlAlchemyAssetRepository(db),
            history_repo=real_history,
            run_repo=SqlAlchemyDiscoveryRunRepository(db),
        )
        asset, _ = svc_create.process_asset(
            provider="aws",
            asset_type="ec2_instance",
            native_id="i-partial-update",
            name="probe",
            region=None,
            account_id=None,
            metadata={},
        )
        db.commit()

        # Now try to delete with a broken history repo
        svc_delete = InventoryService(
            asset_repo=SqlAlchemyAssetRepository(db),
            history_repo=_BrokenHistoryRepo(),
            run_repo=SqlAlchemyDiscoveryRunRepository(db),
        )

        with pytest.raises(RuntimeError, match="SIMULATED history write failure"):
            svc_delete.mark_asset_deleted(asset.asset_id)

        db.rollback()

        Session2 = sessionmaker(bind=engine)
        db2 = Session2()
        try:
            from cerip.models.enums import AssetState
            found = db2.get(AssetORM, asset.asset_id)
            assert found is not None
            assert found.state == AssetState.ACTIVE.value, (
                f"Asset state should still be ACTIVE after rollback, got {found.state!r}."
            )
        finally:
            db2.close()

        db.close()
        engine.dispose()
