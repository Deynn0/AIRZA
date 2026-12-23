"""Create core user, household, and anomaly_detections tables.

Revision ID: 0001_initial_tables
Revises:
Create Date: 2026-12-23
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0001_initial_tables"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=100), nullable=False),
        sa.Column("hashed_password", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_index("ix_users_id", "users", ["id"], unique=False)
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "households",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("household_name", sa.String(length=100), nullable=True),
        sa.Column("city", sa.String(length=100), nullable=False),
        sa.Column("room_area", sa.Float(), nullable=False),
        sa.Column("ceiling_height", sa.Float(), nullable=True),
        sa.Column("occupants", sa.Integer(), nullable=False),
        sa.Column("windows_count", sa.Integer(), nullable=True),
        sa.Column("ventilation_type", sa.String(length=20), nullable=True),
        sa.Column("has_purifier", sa.Boolean(), nullable=True),
        sa.Column("purifier_cadr", sa.Float(), nullable=True),
        sa.Column("smoking_inside", sa.Boolean(), nullable=True),
        sa.Column("cooking_inside", sa.Boolean(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=True,
        ),
    )
    op.create_index("ix_households_id", "households", ["id"], unique=False)
    op.create_index("ix_households_user_id", "households", ["user_id"], unique=True)

    op.create_table(
        "anomaly_detections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("dedup_key", sa.String(length=255), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("location", sa.String(length=120), nullable=True),
        sa.Column("city", sa.String(length=100), nullable=True),
        sa.Column("state", sa.String(length=100), nullable=True),
        sa.Column("station_id", sa.String(length=120), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("pm25", sa.Float(), nullable=True),
        sa.Column("pm10", sa.Float(), nullable=True),
        sa.Column("no2", sa.Float(), nullable=True),
        sa.Column("o3", sa.Float(), nullable=True),
        sa.Column("co_mg", sa.Float(), nullable=True),
        sa.Column("so2", sa.Float(), nullable=True),
        sa.Column("temperature_2m", sa.Float(), nullable=True),
        sa.Column("relative_humidity_2m", sa.Float(), nullable=True),
        sa.Column("wind_speed_10m", sa.Float(), nullable=True),
        sa.Column("wind_direction_10m", sa.Float(), nullable=True),
        sa.Column("surface_pressure", sa.Float(), nullable=True),
        sa.Column("precipitation", sa.Float(), nullable=True),
        sa.Column("anomaly_score", sa.Float(), nullable=False),
        sa.Column("score_threshold_used", sa.Float(), nullable=False),
        sa.Column("risk_level", sa.String(length=32), nullable=False),
        sa.Column("anomaly_category", sa.String(length=64), nullable=False),
        sa.Column("detection_status", sa.String(length=120), nullable=False),
        sa.Column("drivers", sa.JSON(), nullable=False),
        sa.Column("model_version", sa.String(length=64), nullable=True),
        sa.Column(
            "is_confirmed_incident",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column(
            "verification_status",
            sa.String(length=32),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("verification_label", sa.String(length=64), nullable=True),
        sa.Column("verification_notes", sa.Text(), nullable=True),
        sa.Column("verification_evidence", sa.Text(), nullable=True),
        sa.Column("verified_by", sa.String(length=120), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "detected_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_anomaly_detections_id", "anomaly_detections", ["id"], unique=False
    )
    op.create_index(
        "ix_anomaly_detections_dedup_key",
        "anomaly_detections",
        ["dedup_key"],
        unique=True,
    )
    op.create_index(
        "ix_anomaly_detections_timestamp",
        "anomaly_detections",
        ["timestamp"],
        unique=False,
    )
    op.create_index(
        "ix_anomaly_detections_location",
        "anomaly_detections",
        ["location"],
        unique=False,
    )
    op.create_index(
        "ix_anomaly_detections_city", "anomaly_detections", ["city"], unique=False
    )
    op.create_index(
        "ix_anomaly_detections_station_id",
        "anomaly_detections",
        ["station_id"],
        unique=False,
    )
    op.create_index(
        "ix_anomaly_detections_anomaly_category",
        "anomaly_detections",
        ["anomaly_category"],
        unique=False,
    )
    op.create_index(
        "ix_anomaly_detections_verification_status",
        "anomaly_detections",
        ["verification_status"],
        unique=False,
    )
    op.create_index(
        "ix_anomaly_station_timestamp",
        "anomaly_detections",
        ["station_id", "timestamp"],
        unique=False,
    )
    op.create_index(
        "ix_anomaly_city_verification_ts",
        "anomaly_detections",
        ["city", "verification_status", "timestamp"],
        unique=False,
    )
    op.create_index(
        "ix_anomaly_category_score",
        "anomaly_detections",
        ["anomaly_category", "anomaly_score"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_table("anomaly_detections")
    op.drop_table("households")
    op.drop_table("users")
