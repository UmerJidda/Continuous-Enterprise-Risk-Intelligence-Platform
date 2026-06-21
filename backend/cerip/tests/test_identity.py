"""Tests for the asset identity engine."""

import hashlib

import pytest

from cerip.models.enums import AssetType, CloudProvider
from cerip.validation.identity import generate_asset_id


class TestGenerateAssetId:
    # ------------------------------------------------------------------
    # Determinism — same inputs must always produce the same output
    # ------------------------------------------------------------------

    def test_deterministic_same_call(self):
        id1 = generate_asset_id("aws", "ec2_instance", "i-0123456789abcdef0")
        id2 = generate_asset_id("aws", "ec2_instance", "i-0123456789abcdef0")
        assert id1 == id2

    def test_deterministic_canonical_example(self):
        """The worked example from the ADR must produce a stable hash."""
        result = generate_asset_id("aws", "ec2_instance", "i-0123456789abcdef0")
        expected = hashlib.sha256(
            "aws|ec2_instance|i-0123456789abcdef0".encode("utf-8")
        ).hexdigest()
        assert result == expected

    def test_output_is_64_hex_chars(self):
        result = generate_asset_id("aws", "s3_bucket", "my-bucket")
        assert len(result) == 64
        assert all(c in "0123456789abcdef" for c in result)

    # ------------------------------------------------------------------
    # Case normalisation
    # ------------------------------------------------------------------

    def test_provider_case_normalised(self):
        lower = generate_asset_id("aws", "ec2_instance", "i-abc")
        upper = generate_asset_id("AWS", "ec2_instance", "i-abc")
        mixed = generate_asset_id("Aws", "ec2_instance", "i-abc")
        assert lower == upper == mixed

    def test_asset_type_case_normalised(self):
        lower = generate_asset_id("aws", "ec2_instance", "i-abc")
        upper = generate_asset_id("aws", "EC2_INSTANCE", "i-abc")
        assert lower == upper

    def test_native_id_whitespace_stripped(self):
        clean = generate_asset_id("aws", "ec2_instance", "i-abc")
        padded = generate_asset_id("aws", "ec2_instance", "  i-abc  ")
        assert clean == padded

    # ------------------------------------------------------------------
    # Different inputs produce different outputs
    # ------------------------------------------------------------------

    def test_different_provider_different_id(self):
        aws = generate_asset_id("aws", "ec2_instance", "i-abc")
        gcp = generate_asset_id("gcp", "ec2_instance", "i-abc")
        assert aws != gcp

    def test_different_asset_type_different_id(self):
        ec2 = generate_asset_id("aws", "ec2_instance", "my-resource")
        s3 = generate_asset_id("aws", "s3_bucket", "my-resource")
        assert ec2 != s3

    def test_different_native_id_different_id(self):
        a = generate_asset_id("aws", "ec2_instance", "i-001")
        b = generate_asset_id("aws", "ec2_instance", "i-002")
        assert a != b

    # ------------------------------------------------------------------
    # Enum inputs accepted alongside string inputs
    # ------------------------------------------------------------------

    def test_accepts_enum_provider(self):
        str_result = generate_asset_id("aws", "ec2_instance", "i-abc")
        enum_result = generate_asset_id(CloudProvider.AWS, "ec2_instance", "i-abc")
        assert str_result == enum_result

    def test_accepts_enum_asset_type(self):
        str_result = generate_asset_id("aws", "ec2_instance", "i-abc")
        enum_result = generate_asset_id("aws", AssetType.EC2_INSTANCE, "i-abc")
        assert str_result == enum_result

    def test_accepts_both_enums(self):
        str_result = generate_asset_id("aws", "ec2_instance", "i-abc")
        enum_result = generate_asset_id(CloudProvider.AWS, AssetType.EC2_INSTANCE, "i-abc")
        assert str_result == enum_result

    # ------------------------------------------------------------------
    # Validation — invalid inputs raise ValueError
    # ------------------------------------------------------------------

    def test_empty_provider_raises(self):
        with pytest.raises(ValueError, match="provider"):
            generate_asset_id("", "ec2_instance", "i-abc")

    def test_whitespace_only_provider_raises(self):
        with pytest.raises(ValueError, match="provider"):
            generate_asset_id("   ", "ec2_instance", "i-abc")

    def test_empty_asset_type_raises(self):
        with pytest.raises(ValueError, match="asset_type"):
            generate_asset_id("aws", "", "i-abc")

    def test_empty_native_id_raises(self):
        with pytest.raises(ValueError, match="native_id"):
            generate_asset_id("aws", "ec2_instance", "")

    def test_whitespace_only_native_id_raises(self):
        with pytest.raises(ValueError, match="native_id"):
            generate_asset_id("aws", "ec2_instance", "   ")

    def test_separator_in_provider_raises(self):
        with pytest.raises(ValueError, match="provider"):
            generate_asset_id("aw|s", "ec2_instance", "i-abc")

    def test_separator_in_native_id_raises(self):
        with pytest.raises(ValueError, match="native_id"):
            generate_asset_id("aws", "ec2_instance", "i-ab|c")
