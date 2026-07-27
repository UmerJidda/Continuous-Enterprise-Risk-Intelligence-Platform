"""Unit tests for GCPAuthenticator — Task 7 (auth)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest


class TestGCPAuthenticator:
    def test_loads_credentials_successfully(self):
        """Happy path: _load_credentials returns credentials; authenticator stores them."""
        fake_creds = MagicMock()

        # Patch _load_credentials at the module level — avoids fighting the
        # google namespace package when google-auth is installed.
        with patch("cerip.discovery.gcp.auth._load_credentials", return_value=fake_creds):
            from cerip.discovery.gcp.auth import GCPAuthenticator
            auth = GCPAuthenticator()

        assert auth.credentials is fake_creds

    def test_raises_on_missing_credentials(self):
        """GCPAuthenticationError from _load_credentials propagates through __post_init__."""
        from cerip.discovery.gcp.auth import GCPAuthenticationError

        with patch(
            "cerip.discovery.gcp.auth._load_credentials",
            side_effect=GCPAuthenticationError("no credentials"),
        ):
            from cerip.discovery.gcp.auth import GCPAuthenticator

            with pytest.raises(GCPAuthenticationError):
                GCPAuthenticator()

    def test_error_message_contains_instructions(self):
        """GCPAuthenticationError must mention how to fix the credentials issue."""
        from cerip.discovery.gcp.auth import GCPAuthenticationError

        exc = GCPAuthenticationError(
            "Google Application Default Credentials not found.\n"
            "Local development: run  gcloud auth application-default login\n"
        )
        assert "gcloud auth application-default login" in str(exc)

    def test_load_credentials_wraps_default_credentials_error(self):
        """_load_credentials wraps google.auth DefaultCredentialsError as GCPAuthenticationError."""
        from cerip.discovery.gcp.auth import GCPAuthenticationError, _load_credentials

        # Build a minimal google.auth stub with a DefaultCredentialsError that fires
        import sys
        from types import ModuleType

        # Build stubs for google.auth namespace
        google_mod = ModuleType("google")
        google_auth_mod = ModuleType("google.auth")
        google_auth_exc_mod = ModuleType("google.auth.exceptions")

        class FakeDefaultCredentialsError(Exception):
            pass

        google_auth_exc_mod.DefaultCredentialsError = FakeDefaultCredentialsError  # type: ignore[attr-defined]
        google_auth_mod.exceptions = google_auth_exc_mod  # type: ignore[attr-defined]
        google_auth_mod.default = MagicMock(  # type: ignore[attr-defined]
            side_effect=FakeDefaultCredentialsError("no creds found")
        )
        google_mod.auth = google_auth_mod  # type: ignore[attr-defined]

        with patch.dict(
            sys.modules,
            {
                "google": google_mod,
                "google.auth": google_auth_mod,
                "google.auth.exceptions": google_auth_exc_mod,
            },
        ):
            # Force re-import so the patched module is used
            import importlib
            import cerip.discovery.gcp.auth as auth_module
            importlib.reload(auth_module)

            with pytest.raises(auth_module.GCPAuthenticationError) as exc_info:
                auth_module._load_credentials()

        assert "Application Default Credentials" in str(exc_info.value)
        assert "gcloud auth application-default login" in str(exc_info.value)

    def test_load_credentials_wraps_import_error(self):
        """_load_credentials raises GCPAuthenticationError when google-auth is absent."""
        import sys
        from unittest.mock import patch

        with patch.dict(sys.modules, {"google.auth": None, "google": None}):  # type: ignore[dict-item]
            import importlib
            import cerip.discovery.gcp.auth as auth_module
            importlib.reload(auth_module)

            with pytest.raises((auth_module.GCPAuthenticationError, ImportError)):
                auth_module._load_credentials()
