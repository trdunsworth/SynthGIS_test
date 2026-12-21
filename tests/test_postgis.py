"""
Tests for PostGIS loader (synthgis.export.postgis).

Tests table name mapping and class structure without requiring a live
PostGIS database.
"""

from __future__ import annotations

import pytest

from synthgis.config import (
    ExtentConfig,
    RoadClass,
    StreetHierarchyConfig,
    StreetHierarchyLevelConfig,
    TownSpec,
    ZoningConfig,
    ZoningTypeConfig,
)
from synthgis.export.postgis import (
    NENA_TABLES,
    PostGISLoader,
    load_to_postgis,
)

# ─── NENA_TABLES tests ──────────────────────────────────────────────────────


def test_nena_tables_not_empty():
    assert len(NENA_TABLES) > 0


def test_nena_tables_key_layers():
    expected_layers = [
        "RoadCenterLine",
        "SiteStructureAddressPoint",
        "PsapPolygon",
        "FirePolygon",
        "PolicePolygon",
        "EmsPolygon",
        "ProvisioningPolygon",
        "SchoolPolygon",
    ]
    for layer in expected_layers:
        assert layer in NENA_TABLES, f"Missing layer mapping: {layer}"


def test_nena_tables_table_names():
    """Table names should follow ng911_* naming convention."""
    for _layer_name, table_name in NENA_TABLES.items():
        assert table_name.startswith("ng911_"), f"Table {table_name} doesn't start with ng911_"


# ─── PostGISLoader class tests ─────────────────────────────────────────────


def _make_minimal_spec() -> TownSpec:
    return TownSpec(
        extent=ExtentConfig(minx=0, maxx=1000, miny=0, maxy=1000),
        street_hierarchy=StreetHierarchyConfig(
            arterial=StreetHierarchyLevelConfig(
                target_length_km=5,
                spacing_m=500,
                road_class=RoadClass.STATE_HIGHWAY,
                speed_mph=45,
            ),
            collector=StreetHierarchyLevelConfig(
                target_length_km=10,
                spacing_m=200,
                road_class=RoadClass.COUNTY,
                speed_mph=35,
            ),
            local=StreetHierarchyLevelConfig(
                target_length_km=25,
                spacing_m=100,
                road_class=RoadClass.LOCAL,
                speed_mph=25,
            ),
            cul_de_sac=StreetHierarchyLevelConfig(
                target_length_km=2,
                spacing_m=50,
                road_class=RoadClass.LOCAL,
                speed_mph=15,
            ),
        ),
        zoning=ZoningConfig(
            residential=ZoningTypeConfig(
                proportion=1.0,
                min_parcel_sqm=100,
                max_parcel_sqm=10000,
                setback_m=5,
                building_coverage=0.4,
                floors=[1, 2],
            ),
            commercial=ZoningTypeConfig(
                proportion=0.0,
                min_parcel_sqm=1000,
                max_parcel_sqm=10000,
                setback_m=10,
                building_coverage=0.5,
                floors=[1, 3],
            ),
            industrial=ZoningTypeConfig(
                proportion=0.0,
                min_parcel_sqm=5000,
                max_parcel_sqm=50000,
                setback_m=15,
                building_coverage=0.6,
                floors=[1, 2],
            ),
            civic=ZoningTypeConfig(
                proportion=0.0,
                min_parcel_sqm=2000,
                max_parcel_sqm=20000,
                setback_m=10,
                building_coverage=0.4,
                floors=[1, 3],
            ),
        ),
        seed=42,
    )


def test_loader_init():
    spec = _make_minimal_spec()
    try:
        loader = PostGISLoader("postgresql://user:pass@localhost/db", spec)
        assert loader.connection_string == "postgresql://user:pass@localhost/db"
        assert loader.spec is spec
    except ModuleNotFoundError:
        # geoalchemy2/sqlalchemy may not be fully importable in this env
        pytest.skip("PostGIS dependencies not available")


def test_loader_close():
    spec = _make_minimal_spec()
    try:
        loader = PostGISLoader("postgresql://user:pass@localhost/db", spec)
        loader.close()
    except ModuleNotFoundError:
        pytest.skip("PostGIS dependencies not available")


# ─── load_to_postgis tests ──────────────────────────────────────────────────


def test_load_to_postgis_function():
    """load_to_postgis should be importable and callable."""
    assert callable(load_to_postgis)
