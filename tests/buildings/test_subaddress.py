"""
Tests for sub-address generation in synthgis.buildings.subaddress.

Covers SubAddress, SubAddressGenerator, and generate_subaddresses.
"""

from __future__ import annotations

import geopandas as gpd
import pytest
from shapely.geometry import Point

from synthgis.buildings.subaddress import (
    SubAddress,
    SubAddressGenerator,
    generate_subaddresses,
)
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
def subaddress_spec():
    return TownSpec(
        metadata=MetadataConfig(
            name="SubAddrTown",
            state="SA",
            county="Test County",
            municipality="SubAddrville",
            nguid_domain="subaddresstest.local",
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
def sample_building_series():
    gdf = gpd.GeoDataFrame(
        [
            {
                "building_id": 0,
                "parcel_id": 0,
                "zone_type": "residential",
                "floors": 2,
                "building_type": "house",
                "geometry": Point(0, 0),
            }
        ],
        crs="EPSG:2263",
    )
    return gdf.iloc[0]


# ─── SubAddress tests ───────────────────────────────────────────────────────


def test_subaddress_defaults():
    sub = SubAddress()
    assert sub.building is None
    assert sub.floor is None
    assert sub.unit is None
    assert sub.room is None
    assert sub.seat is None
    assert sub.place_type == "ST"
    assert sub.placement == "ENT"


def test_subaddress_full():
    sub = SubAddress(
        building="Bldg A",
        floor="2",
        unit="201",
        room="10",
        seat="WS-001",
        place_type="U",
        placement="ENT",
    )
    assert sub.building == "Bldg A"
    assert sub.floor == "2"
    assert sub.unit == "201"
    assert sub.place_type == "U"


# ─── SubAddressGenerator tests ──────────────────────────────────────────────


def test_generator_init(subaddress_spec):
    gen = SubAddressGenerator(subaddress_spec, SeedState.from_master(42))
    assert gen.spec is subaddress_spec


def test_generate_for_building_house(sample_building_series, subaddress_spec):
    """A house should produce at least one sub-address."""
    gen = SubAddressGenerator(subaddress_spec, SeedState.from_master(42))
    subs = gen.generate_for_building(sample_building_series)
    assert len(subs) >= 1
    assert subs[0].place_type in ("ST", "B", "U")


def test_generate_for_building_apartment(subaddress_spec):
    """An apartment with multiple floors should produce multiple units."""
    gen = SubAddressGenerator(subaddress_spec, SeedState.from_master(42))
    apt = gpd.GeoDataFrame(
        [
            {
                "building_id": 0,
                "parcel_id": 0,
                "zone_type": "residential",
                "floors": 3,
                "building_type": "apartment",
                "geometry": Point(0, 0),
            }
        ],
        crs="EPSG:2263",
    ).iloc[0]
    subs = gen.generate_for_building(apt)
    assert len(subs) >= 4  # ~4 units per floor * 3 floors


def test_generate_for_building_deterministic(sample_building_series, subaddress_spec):
    """Same seed produces same sub-addresses."""
    gen1 = SubAddressGenerator(subaddress_spec, SeedState.from_master(42))
    gen2 = SubAddressGenerator(subaddress_spec, SeedState.from_master(42))
    s1 = gen1.generate_for_building(sample_building_series)
    s2 = gen2.generate_for_building(sample_building_series)
    assert len(s1) == len(s2)
    for a, b in zip(s1, s2, strict=False):
        assert a.unit == b.unit
        assert a.floor == b.floor


# ─── generate_subaddresses tests ────────────────────────────────────────────


def test_generate_subaddresses_empty(subaddress_spec):
    empty = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    result = generate_subaddresses(empty, subaddress_spec, SeedState.from_master(42))
    assert result == []


def test_generate_subaddresses_multiple(sample_building_series, subaddress_spec):
    buildings = gpd.GeoDataFrame([sample_building_series], crs="EPSG:2263")
    result = generate_subaddresses(buildings, subaddress_spec, SeedState.from_master(42))
    assert len(result) == 1
    assert len(result[0]) >= 1
