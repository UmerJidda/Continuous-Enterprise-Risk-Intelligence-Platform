"""Unit tests for the discovery CLI — Task 7 (CLI coverage)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from cerip.discovery.cli import cmd_discover_gcp, main


class TestMain:
    def test_missing_provider_shows_help(self):
        with pytest.raises(SystemExit) as exc_info:
            main([])
        assert exc_info.value.code != 0

    def test_gcp_subcommand_requires_project_id(self):
        with pytest.raises(SystemExit):
            main(["gcp"])

    def test_gcp_subcommand_calls_cmd_discover_gcp(self):
        with patch("cerip.discovery.cli.cmd_discover_gcp", return_value=0) as mock_cmd:
            result = main(["gcp", "--project-id", "my-project"])
        mock_cmd.assert_called_once_with("my-project")
        assert result == 0


class TestCmdDiscoverGcp:
    def test_missing_database_url_returns_1(self, monkeypatch, capsys):
        monkeypatch.delenv("DATABASE_URL", raising=False)
        code = cmd_discover_gcp("my-project")
        assert code == 1
        captured = capsys.readouterr()
        assert "DATABASE_URL" in captured.err

    def test_successful_discovery_returns_0(self, monkeypatch, capsys):
        monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")

        mock_run = MagicMock()
        mock_run.status.value = "completed"
        mock_run.id = "run-123"
        mock_run.completed_at = None
        mock_run.account_id = "my-project"

        from cerip.models.enums import DiscoveryStatus

        mock_run.status = DiscoveryStatus.COMPLETED

        mock_result = MagicMock()
        mock_result.run = mock_run
        mock_result.assets_discovered = 2
        mock_result.assets_created = 2
        mock_result.assets_updated = 0
        mock_result.errors = []
        mock_result.success = True

        mock_service = MagicMock()
        mock_service.run.return_value = mock_result

        mock_session = MagicMock()

        with patch("cerip.discovery.cli._build_gcp_service", return_value=(mock_service, mock_session)):
            code = cmd_discover_gcp("my-project")

        assert code == 0
        captured = capsys.readouterr()
        assert "Found 2 Compute Instance" in captured.out
        assert "Persisted 2 Asset" in captured.out

    def test_pipeline_init_failure_returns_1(self, monkeypatch, capsys):
        monkeypatch.setenv("DATABASE_URL", "postgresql://dummy/dummy")

        with patch(
            "cerip.discovery.cli._build_gcp_service",
            side_effect=Exception("auth failed"),
        ):
            code = cmd_discover_gcp("my-project")

        assert code == 1
        captured = capsys.readouterr()
        assert "auth failed" in captured.err

    def test_failed_result_returns_1(self, monkeypatch, capsys):
        monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")

        from cerip.models.enums import DiscoveryStatus

        mock_run = MagicMock()
        mock_run.status = DiscoveryStatus.FAILED
        mock_run.id = "run-fail"
        mock_run.completed_at = None

        mock_result = MagicMock()
        mock_result.run = mock_run
        mock_result.assets_discovered = 0
        mock_result.assets_created = 0
        mock_result.assets_updated = 0
        mock_result.errors = ["API timeout"]
        mock_result.success = False

        mock_service = MagicMock()
        mock_service.run.return_value = mock_result
        mock_session = MagicMock()

        with patch("cerip.discovery.cli._build_gcp_service", return_value=(mock_service, mock_session)):
            code = cmd_discover_gcp("my-project")

        assert code == 1
        captured = capsys.readouterr()
        assert "API timeout" in captured.out

    def test_output_shows_project_id(self, monkeypatch, capsys):
        monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")

        from cerip.models.enums import DiscoveryStatus

        mock_run = MagicMock()
        mock_run.status = DiscoveryStatus.COMPLETED
        mock_run.id = "run-xyz"
        mock_run.completed_at = None

        mock_result = MagicMock()
        mock_result.run = mock_run
        mock_result.assets_discovered = 0
        mock_result.assets_created = 0
        mock_result.assets_updated = 0
        mock_result.errors = []
        mock_result.success = True

        mock_service = MagicMock()
        mock_service.run.return_value = mock_result
        mock_session = MagicMock()

        with patch("cerip.discovery.cli._build_gcp_service", return_value=(mock_service, mock_session)):
            cmd_discover_gcp("acme-prod-42")

        captured = capsys.readouterr()
        assert "acme-prod-42" in captured.out

    def test_unexpected_exception_in_run_returns_1(self, monkeypatch, capsys):
        monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")

        mock_service = MagicMock()
        mock_service.run.side_effect = RuntimeError("unexpected crash")
        mock_session = MagicMock()

        with patch("cerip.discovery.cli._build_gcp_service", return_value=(mock_service, mock_session)):
            code = cmd_discover_gcp("my-project")

        assert code == 1
        captured = capsys.readouterr()
        assert "unexpected crash" in captured.err
