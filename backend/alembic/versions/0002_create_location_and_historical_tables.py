"""Create locations, monitoring stations, historical observations, forecasts, and ingestion metadata tables.

Revision ID: 0002_location_historical_tables
Revises: 0001_initial_tables
Create Date: 2026-12-23
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0002_location_historical_tables"
down_revision = "0001_initial_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "locations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("canonical_key", sa.String(length=255), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("display_name", sa.String(length=350), nullable=True),
        sa.Column("city", sa.String(length=120), nullable=True),
        sa.Column("district", sa.String(length=120), nullable=True),
        sa.Column("state", sa.String(length=120), nullable=False),
        sa.Column(
            "country", sa.String(length=80), nullable=False, server_default="India"
        ),
        sa.Column(
            "country_code", sa.String(length=4), nullable=False, server_default="IN"
        ),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column(
            "location_type",
            sa.String(length=50),
            nullable=False,
            server_default="locality",
        ),
        sa.Column("geocoding_provider", sa.String(length=40), nullable=True),
        sa.Column(
            "created_at",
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
        sa.CheckConstraint(
            "latitude >= -90.0 AND latitude <= 90.0", name="ck_locations_lat"
        ),
        sa.CheckConstraint(
            "longitude >= -180.0 AND longitude <= 180.0", name="ck_locations_lon"
        ),
    )
    op.create_index("ix_locations_id", "locations", ["id"], unique=False)
    op.create_index(
        "ix_locations_canonical_key", "locations", ["canonical_key"], unique=True
    )
    op.create_index("ix_locations_name", "locations", ["name"], unique=False)
    op.create_index("ix_locations_city", "locations", ["city"], unique=False)
    op.create_index("ix_locations_district", "locations", ["district"], unique=False)
    op.create_index("ix_locations_state", "locations", ["state"], unique=False)
    op.create_index(
        "ix_locations_country_code", "locations", ["country_code"], unique=False
    )
    op.create_index(
        "ix_locations_city_state", "locations", ["city", "state"], unique=False
    )
    op.create_index(
        "ix_locations_name_country",
        "locations",
        ["name", "country_code"],
        unique=False,
    )

    op.create_table(
        "monitoring_stations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "location_id",
            sa.Integer(),
            sa.ForeignKey("locations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("provider_station_id", sa.String(length=160), nullable=False),
        sa.Column("upstream_provider", sa.String(length=80), nullable=True),
        sa.Column("station_name", sa.String(length=255), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("city", sa.String(length=120), nullable=True),
        sa.Column("district", sa.String(length=120), nullable=True),
        sa.Column("state", sa.String(length=120), nullable=True),
        sa.Column("owner", sa.String(length=200), nullable=True),
        sa.Column(
            "monitor_type",
            sa.String(length=32),
            nullable=False,
            server_default="unknown",
        ),
        sa.Column("is_monitor", sa.Boolean(), nullable=True),
        sa.Column("is_mobile", sa.Boolean(), nullable=True),
        sa.Column("available_pollutants", sa.JSON(), nullable=False),
        sa.Column("station_metadata", sa.JSON(), nullable=False),
        sa.Column(
            "metadata_last_seen_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column(
            "created_at",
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
        sa.CheckConstraint(
            "latitude >= -90.0 AND latitude <= 90.0", name="ck_stations_lat"
        ),
        sa.CheckConstraint(
            "longitude >= -180.0 AND longitude <= 180.0", name="ck_stations_lon"
        ),
        sa.CheckConstraint(
            "monitor_type IN ('government', 'community', 'private', 'unknown')",
            name="ck_stations_monitor_type",
        ),
        sa.UniqueConstraint(
            "provider",
            "provider_station_id",
            name="uq_monitoring_station_provider_ext_id",
        ),
    )
    op.create_index(
        "ix_monitoring_stations_id", "monitoring_stations", ["id"], unique=False
    )
    op.create_index(
        "ix_monitoring_stations_location_id",
        "monitoring_stations",
        ["location_id"],
        unique=False,
    )
    op.create_index(
        "ix_monitoring_stations_provider",
        "monitoring_stations",
        ["provider"],
        unique=False,
    )
    op.create_index(
        "ix_monitoring_stations_station_name",
        "monitoring_stations",
        ["station_name"],
        unique=False,
    )
    op.create_index(
        "ix_monitoring_stations_city", "monitoring_stations", ["city"], unique=False
    )
    op.create_index(
        "ix_monitoring_stations_state", "monitoring_stations", ["state"], unique=False
    )
    op.create_index(
        "ix_monitoring_stations_monitor_type",
        "monitoring_stations",
        ["monitor_type"],
        unique=False,
    )
    op.create_index(
        "ix_stations_location_provider",
        "monitoring_stations",
        ["location_id", "provider"],
        unique=False,
    )
    op.create_index(
        "ix_stations_city_state",
        "monitoring_stations",
        ["city", "state"],
        unique=False,
    )
    op.create_index(
        "ix_stations_coords",
        "monitoring_stations",
        ["latitude", "longitude"],
        unique=False,
    )

    op.create_table(
        "air_quality_observations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("observation_key", sa.String(length=64), nullable=False),
        sa.Column(
            "location_id",
            sa.Integer(),
            sa.ForeignKey("locations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "station_id",
            sa.Integer(),
            sa.ForeignKey("monitoring_stations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("sensor_id", sa.String(length=100), nullable=True),
        sa.Column("pollutant", sa.String(length=24), nullable=False),
        sa.Column("value", sa.Float(), nullable=True),
        sa.Column("unit", sa.String(length=24), nullable=False, server_default=""),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("observation_category", sa.String(length=32), nullable=False),
        sa.Column("measurement_type", sa.String(length=48), nullable=False),
        sa.Column(
            "data_quality_status",
            sa.String(length=32),
            nullable=False,
            server_default="valid",
        ),
        sa.Column("source_attribution", sa.String(length=200), nullable=True),
        sa.Column("source_license", sa.String(length=200), nullable=True),
        sa.Column(
            "ingested_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "observation_category IN ('ground_station', 'gridded_modelled')",
            name="ck_aq_obs_category",
        ),
        sa.CheckConstraint(
            "data_quality_status IN ('valid', 'missing', 'invalid_rejected', 'raw_unverified')",
            name="ck_aq_obs_quality_status",
        ),
    )
    op.create_index(
        "ix_air_quality_observations_id",
        "air_quality_observations",
        ["id"],
        unique=False,
    )
    op.create_index(
        "ix_air_quality_observations_observation_key",
        "air_quality_observations",
        ["observation_key"],
        unique=True,
    )
    op.create_index(
        "ix_air_quality_observations_location_id",
        "air_quality_observations",
        ["location_id"],
        unique=False,
    )
    op.create_index(
        "ix_air_quality_observations_station_id",
        "air_quality_observations",
        ["station_id"],
        unique=False,
    )
    op.create_index(
        "ix_air_quality_observations_pollutant",
        "air_quality_observations",
        ["pollutant"],
        unique=False,
    )
    op.create_index(
        "ix_air_quality_observations_observed_at",
        "air_quality_observations",
        ["observed_at"],
        unique=False,
    )
    op.create_index(
        "ix_air_quality_observations_provider",
        "air_quality_observations",
        ["provider"],
        unique=False,
    )
    op.create_index(
        "ix_air_quality_observations_observation_category",
        "air_quality_observations",
        ["observation_category"],
        unique=False,
    )
    op.create_index(
        "ix_air_quality_observations_data_quality_status",
        "air_quality_observations",
        ["data_quality_status"],
        unique=False,
    )
    op.create_index(
        "ix_aq_obs_loc_pol_ts",
        "air_quality_observations",
        ["location_id", "pollutant", "observed_at"],
        unique=False,
    )
    op.create_index(
        "ix_aq_obs_station_pol_ts",
        "air_quality_observations",
        ["station_id", "pollutant", "observed_at"],
        unique=False,
    )
    op.create_index(
        "ix_aq_obs_provider_cat_ts",
        "air_quality_observations",
        ["provider", "observation_category", "observed_at"],
        unique=False,
    )

    op.create_table(
        "weather_observations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("observation_key", sa.String(length=64), nullable=False),
        sa.Column(
            "location_id",
            sa.Integer(),
            sa.ForeignKey("locations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "station_id",
            sa.Integer(),
            sa.ForeignKey("monitoring_stations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("temperature_2m", sa.Float(), nullable=True),
        sa.Column("relative_humidity_2m", sa.Float(), nullable=True),
        sa.Column("wind_speed_10m", sa.Float(), nullable=True),
        sa.Column("wind_direction_10m", sa.Float(), nullable=True),
        sa.Column("surface_pressure", sa.Float(), nullable=True),
        sa.Column("precipitation", sa.Float(), nullable=True),
        sa.Column(
            "wind_speed_unit",
            sa.String(length=16),
            nullable=False,
            server_default="km/h",
        ),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column(
            "source_type",
            sa.String(length=48),
            nullable=False,
            server_default="gridded_reanalysis",
        ),
        sa.Column("weather_latitude", sa.Float(), nullable=True),
        sa.Column("weather_longitude", sa.Float(), nullable=True),
        sa.Column("distance_km", sa.Float(), nullable=True),
        sa.Column(
            "ingested_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_weather_observations_id", "weather_observations", ["id"], unique=False
    )
    op.create_index(
        "ix_weather_observations_observation_key",
        "weather_observations",
        ["observation_key"],
        unique=True,
    )
    op.create_index(
        "ix_weather_observations_location_id",
        "weather_observations",
        ["location_id"],
        unique=False,
    )
    op.create_index(
        "ix_weather_observations_station_id",
        "weather_observations",
        ["station_id"],
        unique=False,
    )
    op.create_index(
        "ix_weather_observations_observed_at",
        "weather_observations",
        ["observed_at"],
        unique=False,
    )
    op.create_index(
        "ix_weather_observations_source",
        "weather_observations",
        ["source"],
        unique=False,
    )
    op.create_index(
        "ix_weather_loc_ts",
        "weather_observations",
        ["location_id", "observed_at"],
        unique=False,
    )
    op.create_index(
        "ix_weather_station_ts",
        "weather_observations",
        ["station_id", "observed_at"],
        unique=False,
    )
    op.create_index(
        "ix_weather_source_ts",
        "weather_observations",
        ["source", "observed_at"],
        unique=False,
    )

    op.create_table(
        "forecast_observations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("forecast_key", sa.String(length=64), nullable=False),
        sa.Column(
            "location_id",
            sa.Integer(),
            sa.ForeignKey("locations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("forecast_for", sa.DateTime(timezone=True), nullable=False),
        sa.Column("horizon_hours", sa.Integer(), nullable=True),
        sa.Column("pm25", sa.Float(), nullable=True),
        sa.Column("pm10", sa.Float(), nullable=True),
        sa.Column("no2", sa.Float(), nullable=True),
        sa.Column("o3", sa.Float(), nullable=True),
        sa.Column("co_mg", sa.Float(), nullable=True),
        sa.Column("so2", sa.Float(), nullable=True),
        sa.Column("naqi_predicted", sa.Integer(), nullable=True),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("model_name", sa.String(length=64), nullable=True),
        sa.Column(
            "ingested_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_forecast_observations_id", "forecast_observations", ["id"], unique=False
    )
    op.create_index(
        "ix_forecast_observations_forecast_key",
        "forecast_observations",
        ["forecast_key"],
        unique=True,
    )
    op.create_index(
        "ix_forecast_observations_location_id",
        "forecast_observations",
        ["location_id"],
        unique=False,
    )
    op.create_index(
        "ix_forecast_observations_issued_at",
        "forecast_observations",
        ["issued_at"],
        unique=False,
    )
    op.create_index(
        "ix_forecast_observations_forecast_for",
        "forecast_observations",
        ["forecast_for"],
        unique=False,
    )
    op.create_index(
        "ix_forecast_observations_provider",
        "forecast_observations",
        ["provider"],
        unique=False,
    )
    op.create_index(
        "ix_forecast_loc_target",
        "forecast_observations",
        ["location_id", "forecast_for"],
        unique=False,
    )
    op.create_index(
        "ix_forecast_loc_issued_target",
        "forecast_observations",
        ["location_id", "issued_at", "forecast_for"],
        unique=False,
    )

    op.create_table(
        "ingestion_metadata",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("provider", sa.String(length=48), nullable=False),
        sa.Column("dataset_kind", sa.String(length=32), nullable=False),
        sa.Column(
            "location_id",
            sa.Integer(),
            sa.ForeignKey("locations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "station_id",
            sa.Integer(),
            sa.ForeignKey("monitoring_stations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("requested_start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("requested_end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("downloaded_start_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("downloaded_end_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("missing_date_ranges", sa.JSON(), nullable=False),
        sa.Column("checkpoint_state", sa.JSON(), nullable=False),
        sa.Column(
            "records_upserted", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column(
            "fetch_status",
            sa.String(length=32),
            nullable=False,
            server_default="queued",
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "last_successful_ingestion_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column(
            "created_at",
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
        sa.CheckConstraint(
            "dataset_kind IN ('air_quality', 'weather', 'forecast')",
            name="ck_ingestion_dataset_kind",
        ),
        sa.CheckConstraint(
            "fetch_status IN ('queued', 'running', 'interrupted', 'success', 'partial', 'empty', 'unavailable', 'error')",
            name="ck_ingestion_fetch_status",
        ),
    )
    op.create_index(
        "ix_ingestion_metadata_id", "ingestion_metadata", ["id"], unique=False
    )
    op.create_index(
        "ix_ingestion_metadata_job_id", "ingestion_metadata", ["job_id"], unique=False
    )
    op.create_index(
        "ix_ingestion_metadata_provider",
        "ingestion_metadata",
        ["provider"],
        unique=False,
    )
    op.create_index(
        "ix_ingestion_metadata_dataset_kind",
        "ingestion_metadata",
        ["dataset_kind"],
        unique=False,
    )
    op.create_index(
        "ix_ingestion_metadata_location_id",
        "ingestion_metadata",
        ["location_id"],
        unique=False,
    )
    op.create_index(
        "ix_ingestion_metadata_station_id",
        "ingestion_metadata",
        ["station_id"],
        unique=False,
    )
    op.create_index(
        "ix_ingestion_metadata_fetch_status",
        "ingestion_metadata",
        ["fetch_status"],
        unique=False,
    )
    op.create_index(
        "ix_ingestion_loc_provider_kind",
        "ingestion_metadata",
        ["location_id", "provider", "dataset_kind"],
        unique=False,
    )
    op.create_index(
        "ix_ingestion_station_provider",
        "ingestion_metadata",
        ["station_id", "provider"],
        unique=False,
    )
    op.create_index(
        "ix_ingestion_last_success",
        "ingestion_metadata",
        ["last_successful_ingestion_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_table("ingestion_metadata")
    op.drop_table("forecast_observations")
    op.drop_table("weather_observations")
    op.drop_table("air_quality_observations")
    op.drop_table("monitoring_stations")
    op.drop_table("locations")
