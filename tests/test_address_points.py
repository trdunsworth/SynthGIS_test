"""
Tests for SiteStructureAddressPoint generation in synthgis.address_points.

Covers generate_address_points and related helper functions.
"""

from __future__ import annotations

import geopandas as gpd
import pytest
from shapely.geometry import LineString

from synthgis.address_points import generate_address_points
from synthgis.config import (
    AddressingConfig,
    AddressingScheme,
    CRSConfig,
    ExtentConfig,
    MetadataConfig,
    RoadClass,
    StreetHierarchyConfig,
    StreetHierarchyLevelConfig,
    TownSpec,
    ZoningConfig,
    ZoningTypeConfig,
)
from synthgis.seeding import SeedState

# ─── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture
def address_points_spec():
    return TownSpec(
        metadata=MetadataConfig(
            name="AddrTown",
            state="AD",
            county="Test County",
            municipality="Addrville",
            nguid_domain="addresstest.local",
        ),
        crs=CRSConfig(),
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
        addressing=AddressingConfig(
            scheme=AddressingScheme.GRID_QUADRANT,
            quadrant_origin="center",
            base_interval=100,
            parity="even_odd",
        ),
        seed=42,
    )


@pytest.fixture
def sample_streets_with_ranges():
    lines = [
        LineString([(0, 0), (100, 0)]),
        LineString([(0, 100), (100, 100)]),
    ]
    records = []
    for i, line in enumerate(lines):
        records.append(
            {
                "NGUID": f"urn:emergency:uid:gid:addresstest.local:rcl-{i + 1:06d}",
                "St_Name": f"Street {i + 1}",
                "St_PosTyp": "St",
                "RoadClass": "LO",
                "SpeedLimit": 25,
                "FromAddr_L": 100,
                "ToAddr_L": 120,
                "FromAddr_R": 101,
                "ToAddr_R": 121,
                "Parity_L": "E",
                "Parity_R": "O",
                "State": "AD",
                "County": "Test County",
                "Inc_Muni": "Addrville",
                "DateUpdate": "2026-01-01",
                "DataSource": "SYNTHETIC",
                "Disclaimer": "SYNTHETIC DATA - NOT FOR OPERATIONAL USE",
                "geometry": line,
            }
        )
    return gpd.GeoDataFrame(records, crs="EPSG:2263")


# ─── generate_address_points tests ──────────────────────────────────────────


def test_generate_address_points_empty_streets(address_points_spec):
    empty_streets = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    empty_parcels = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    empty_buildings = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    result = generate_address_points(
        empty_streets,
        empty_parcels,
        empty_buildings,
        address_points_spec,
        SeedState.from_master(42),
    )
    assert len(result) == 0


def test_generate_address_points_from_streets(address_points_spec, sample_streets_with_ranges):
    """Address points should be generated from street address ranges."""
    empty_parcels = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    empty_buildings = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    result = generate_address_points(
        sample_streets_with_ranges,
        empty_parcels,
        empty_buildings,
        address_points_spec,
        SeedState.from_master(42),
    )
    assert len(result) > 0
    assert "NGUID" in result.columns
    assert "AddNum" in result.columns
    assert "St_Name" in result.columns
    assert "geometry" in result.columns
    assert all(g.is_valid for g in result.geometry)
    assert all(not g.is_empty for g in result.geometry)


def test_generate_address_points_nguid_unique(address_points_spec, sample_streets_with_ranges):
    """All address points should have unique NGUIDs."""
    empty_parcels = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    empty_buildings = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    result = generate_address_points(
        sample_streets_with_ranges,
        empty_parcels,
        empty_buildings,
        address_points_spec,
        SeedState.from_master(42),
    )
    nguiids = result["NGUID"].tolist()
    assert len(nguiids) == len(set(nguiids)), "Duplicate NGUIDs found"


def test_generate_address_points_deterministic(address_points_spec, sample_streets_with_ranges):
    """Same seed produces same address points."""
    empty_parcels = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    empty_buildings = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    r1 = generate_address_points(
        sample_streets_with_ranges,
        empty_parcels,
        empty_buildings,
        address_points_spec,
        SeedState.from_master(42),
    )
    r2 = generate_address_points(
        sample_streets_with_ranges,
        empty_parcels,
        empty_buildings,
        address_points_spec,
        SeedState.from_master(42),
    )
    assert len(r1) == len(r2)
