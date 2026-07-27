"""
GCP Authentication — Task 1.

Uses Google Application Default Credentials (ADC) so the same code path
works for local development (gcloud auth application-default login),
CI/CD (Workload Identity / service account JSON), and GCE-hosted workers
(metadata server credentials).

Why ADC over explicit service account key files:
  - ADC is the Google-recommended approach: one code path, multiple credential
    sources without branching on environment.
  - Avoids storing long-lived key material in application code or config files.
  - On GCE/GKE the metadata server provides short-lived tokens automatically;
    no credentials file needed at all.

GCPAuthenticator holds a single google.auth.credentials.Credentials object.
Callers obtain it via .credentials and pass it to the relevant API client.
The object is created once and reused — google-auth handles token refresh.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class GCPAuthenticator:
    """
    Wraps Google Application Default Credentials.

    Raises GCPAuthenticationError on construction if no credentials can be
    found, so callers fail fast with a useful message rather than getting an
    opaque 401 later.

    Use GCPAuthenticator() for ADC (CLI, gcloud).
    Use GCPAuthenticator.from_service_account_info(info) for a JSON key dict.
    """

    _credentials: object = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._credentials = _load_credentials()
        logger.debug(
            "GCP credentials loaded: type=%s", type(self._credentials).__name__
        )

    @classmethod
    def from_service_account_info(cls, info: dict) -> "GCPAuthenticator":
        """
        Build an authenticator from a parsed service-account JSON dict.

        Used by the web UI when the user uploads a key file.
        Credentials are held only in process memory — never written to disk.
        """
        try:
            from google.oauth2 import service_account  # type: ignore[import]
        except ImportError as exc:
            raise GCPAuthenticationError(
                "google-auth is not installed. Add 'google-auth' to requirements.txt."
            ) from exc

        try:
            creds = service_account.Credentials.from_service_account_info(
                info,
                scopes=["https://www.googleapis.com/auth/cloud-platform"],
            )
        except Exception as exc:  # noqa: BLE001
            raise GCPAuthenticationError(
                f"Invalid service account JSON: {exc}"
            ) from exc

        instance = cls.__new__(cls)
        instance._credentials = creds
        logger.debug("GCP credentials loaded from service account info")
        return instance

    @property
    def credentials(self) -> object:
        """Return the raw google.auth credentials object."""
        return self._credentials


class GCPAuthenticationError(RuntimeError):
    """Raised when Application Default Credentials cannot be resolved."""


def _load_credentials() -> object:
    """
    Load ADC credentials, mapping google-auth errors to GCPAuthenticationError.

    google.auth.default() searches:
      1. GOOGLE_APPLICATION_CREDENTIALS env var (path to a service account JSON)
      2. gcloud user credentials (~/.config/gcloud/application_default_credentials.json)
      3. GCE / GKE / Cloud Run metadata server
    """
    try:
        import google.auth  # type: ignore[import]
        import google.auth.exceptions  # type: ignore[import]
    except ImportError as exc:
        raise GCPAuthenticationError(
            "google-auth is not installed. "
            "Add 'google-auth' to requirements.txt and re-install."
        ) from exc

    try:
        credentials, project = google.auth.default(
            scopes=["https://www.googleapis.com/auth/cloud-platform"]
        )
        logger.debug("ADC resolved project=%r", project)
        return credentials
    except google.auth.exceptions.DefaultCredentialsError as exc:
        raise GCPAuthenticationError(
            "Google Application Default Credentials not found.\n"
            "Local development: run  gcloud auth application-default login\n"
            "CI / service account: set GOOGLE_APPLICATION_CREDENTIALS to the "
            "path of your service account key JSON.\n"
            f"Underlying error: {exc}"
        ) from exc
