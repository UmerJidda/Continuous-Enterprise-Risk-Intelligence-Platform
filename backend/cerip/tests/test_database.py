"""Unit tests for cerip.persistence.database."""

from __future__ import annotations

import pytest


class TestGetDatabaseUrl:
    def test_raises_when_env_not_set(self, monkeypatch):
        monkeypatch.delenv("DATABASE_URL", raising=False)
        from cerip.persistence.database import _get_database_url
        with pytest.raises(RuntimeError, match="DATABASE_URL"):
            _get_database_url()

    def test_returns_url_when_env_set(self, monkeypatch):
        monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost/db")
        from cerip.persistence.database import _get_database_url
        assert _get_database_url() == "postgresql://u:p@localhost/db"


class TestGetSession:
    def test_raises_before_init_db(self, monkeypatch):
        import cerip.persistence.database as db_module
        original = db_module._SessionLocal
        db_module._SessionLocal = None
        try:
            with pytest.raises(RuntimeError, match="init_db"):
                db_module.get_session()
        finally:
            db_module._SessionLocal = original


class TestInitDb:
    def test_init_db_sets_session_local(self, monkeypatch):
        import cerip.persistence.database as db_module
        from unittest.mock import patch, MagicMock

        monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
        original_engine = db_module._engine
        original_session = db_module._SessionLocal

        with patch("cerip.persistence.database.create_engine") as mock_create:
            mock_engine = MagicMock()
            mock_create.return_value = mock_engine
            db_module.init_db()
            assert db_module._SessionLocal is not None

        db_module._engine = original_engine
        db_module._SessionLocal = original_session


class TestGetDb:
    def test_get_db_yields_and_closes(self, monkeypatch):
        from unittest.mock import MagicMock, patch
        import cerip.persistence.database as db_module

        mock_session = MagicMock()
        with patch.object(db_module, "get_session", return_value=mock_session):
            gen = db_module.get_db()
            session = next(gen)
            assert session is mock_session
            try:
                next(gen)
            except StopIteration:
                pass
            mock_session.close.assert_called_once()
