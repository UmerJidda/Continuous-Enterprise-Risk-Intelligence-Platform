"""
Asset Identity Engine.

Produces a deterministic, stable, opaque identifier for any cloud asset
given three inputs: provider, asset_type, and native_id.

Design:
  - SHA-256 over a canonical string built from the normalised inputs.
  - Normalisation is case-folding + strip — never truncate or hash individual
    components separately (that would allow collisions across provider/type
    combinations with identical native_ids).
  - The separator character ("|") is chosen because it cannot appear in any
    of the three inputs as defined in CERIP's input validation rules.
  - Output is the full 64-character lowercase hex digest — no truncation,
    as truncation introduces collision probability.
  - Pure function: no I/O, no side effects, no global state.

The contract: for the same (provider, asset_type, native_id) triple, this
function MUST return the same string across all Python versions, platforms,
and invocations.  SHA-256 over a UTF-8 encoded string satisfies this.
"""

from __future__ import annotations

import hashlib
import re

from cerip.models.enums import AssetType, CloudProvider

_SEPARATOR = "|"
# Characters that cannot appear in any component — guards against injection.
_SEPARATOR_PATTERN = re.compile(re.escape(_SEPARATOR))


def _validate_component(value: str, field_name: str) -> str:
    """Strip whitespace, reject empty strings and separator characters."""
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{field_name} must not be empty or whitespace-only")
    if _SEPARATOR_PATTERN.search(stripped):
        raise ValueError(
            f"{field_name} must not contain the separator character '{_SEPARATOR}'"
        )
    return stripped


def generate_asset_id(
    provider: str | CloudProvider,
    asset_type: str | AssetType,
    native_id: str,
) -> str:
    """
    Return a deterministic SHA-256 asset identifier.

    Args:
        provider:   CloudProvider enum value or its string equivalent.
        asset_type: AssetType enum value or its string equivalent.
        native_id:  Provider-native resource identifier (ARN, resource path, etc.).

    Returns:
        64-character lowercase hex SHA-256 digest.

    Raises:
        ValueError: if any input is empty, whitespace-only, or contains
                    the internal separator character.

    Example:
        >>> generate_asset_id("aws", "ec2_instance", "i-0123456789abcdef0")
        'e3b0...'  # stable, deterministic
    """
    # Accept both enum instances and raw strings.
    provider_str = provider.value if isinstance(provider, CloudProvider) else str(provider)
    asset_type_str = asset_type.value if isinstance(asset_type, AssetType) else str(asset_type)

    # Normalise: lowercase + strip.  This ensures that "AWS" and "aws" produce
    # the same ID, which matters when different discovery workers may emit
    # slightly different casing for the same provider.
    p = _validate_component(provider_str.lower(), "provider")
    t = _validate_component(asset_type_str.lower(), "asset_type")
    n = _validate_component(native_id.strip(), "native_id")

    canonical = f"{p}{_SEPARATOR}{t}{_SEPARATOR}{n}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
