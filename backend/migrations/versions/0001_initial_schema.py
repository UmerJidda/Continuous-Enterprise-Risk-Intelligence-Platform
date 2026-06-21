"""initial schema: discovery_runs, assets, asset_history

Revision ID: 0001
Revises:
Create Date: 2025-06-21
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- Enums (must be created before tables that use them) ---
    cloud_provider_enum = postgresql.ENUM(
        "aws", "gcp", "github", name="cloud_provider_enum", create_type=False
    )
    discovery_status_enum = postgresql.ENUM(
        "running", "completed", "failed", "partial",
        name="discovery_status_enum", create_type=False,
    )
    asset_type_enum = postgresql.ENUM(
        "ec2_instance", "lambda_function", "rds_instance",
        "s3_bucket", "iam_user", "iam_role", "iam_policy",
        "gce_instance", "cloud_storage_bucket", "gcp_service_account",
        "github_repo", "pipeline",
        name="asset_type_enum", create_type=False,
    )
    asset_state_enum = postgresql.ENUM(
        "active", "deleted", "unknown", name="asset_state_enum", create_type=False
    )
    change_type_enum = postgresql.ENUM(
        "created", "updated", "deleted", name="change_type_enum", create_type=False
    )

    for enum in (
        cloud_provider_enum,
        discovery_status_enum,
        asset_type_enum,
        asset_state_enum,
        change_type_enum,
    ):
        enum.create(op.get_bind(), checkfirst=True)

    # --- discovery_runs ---
    op.create_table(
        "discovery_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("account_id", sa.String(256), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "status",
            sa.String(),
            nullable=False,
            server_default="running",
        ),
        sa.Column("assets_discovered", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("assets_created", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("assets_updated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("assets_deleted", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text(), nullable=True),
    )
    op.create_index("ix_discovery_runs_provider", "discovery_runs", ["provider"])
    op.create_index("ix_discovery_runs_started_at", "discovery_runs", ["started_at"])

    # --- assets ---
    op.create_table(
        "assets",
        sa.Column("asset_id", sa.String(64), primary_key=True),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("asset_type", sa.String(), nullable=False),
        sa.Column("native_id", sa.Text(), nullable=False),
        sa.Column("name", sa.String(512), nullable=True),
        sa.Column("region", sa.String(64), nullable=True),
        sa.Column("account_id", sa.String(256), nullable=True),
        sa.Column("state", sa.String(), nullable=False, server_default="active"),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        sa.Column(
            "first_seen",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "last_seen",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("provider", "native_id", name="uq_assets_provider_native_id"),
    )
    op.create_index("ix_assets_provider_type", "assets", ["provider", "asset_type"])
    op.create_index("ix_assets_account_id", "assets", ["account_id"])
    op.create_index("ix_assets_state", "assets", ["state"])
    op.create_index("ix_assets_last_seen", "assets", ["last_seen"])

    # --- asset_history ---
    op.create_table(
        "asset_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "asset_id",
            sa.String(64),
            sa.ForeignKey("assets.asset_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("change_type", sa.String(), nullable=False),
        sa.Column(
            "old_value",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "new_value",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "timestamp",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_asset_history_asset_id", "asset_history", ["asset_id"])
    op.create_index("ix_asset_history_timestamp", "asset_history", ["timestamp"])
    op.create_index("ix_asset_history_change_type", "asset_history", ["change_type"])


def downgrade() -> None:
    op.drop_table("asset_history")
    op.drop_table("assets")
    op.drop_table("discovery_runs")

    for name in (
        "change_type_enum",
        "asset_state_enum",
        "asset_type_enum",
        "discovery_status_enum",
        "cloud_provider_enum",
    ):
        op.execute(f"DROP TYPE IF EXISTS {name}")
