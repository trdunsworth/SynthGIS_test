"""
Tests for school polygon generation in synthgis.schools.

Covers generate_schools function and SchoolConfig.
"""

from __future__ import annotations

import geopandas as gpd
import pytest
from shapely.geometry import Polygon, box

from synthgis.config import SchoolConfig, TownSpec
from synthgis.schools import generate_schools
from synthgis.seeding import SeedState

# ─── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture
def school_spec():
    from synthgis.config import (
        AddressingConfig,
        AddressingScheme,
        CRSConfig,
        ExtentConfig,
        MetadataConfig,
        OperationalConfig,
        RoadClass,
        StreetHierarchyConfig,
        StreetHierarchyLevelConfig,
        ZoningConfig,
        ZoningTypeConfig,
    )

    return TownSpec(
        metadata=MetadataConfig(
            name="SchoolTown",
            state="SC",
            county="Test County",
            municipality="Schoolville",
            nguid_domain="schooltest.local",
        ),
        crs=CRSConfig(),
        extent=ExtentConfig(minx=0, maxx=10000, miny=0, maxy=10000),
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
        operational=OperationalConfig(
            schools=SchoolConfig(
                enabled=True, count_per_zone=1, min_students=100, max_students=500
            ),
        ),
        seed=42,
    )


@pytest.fixture
def sample_zones():
    """Sample fire zones for school placement context."""
    polys = [
        Polygon([(0, 0), (5000, 0), (5000, 5000), (0, 5000)]),
        Polygon([(5000, 0), (10000, 0), (10000, 5000), (5000, 5000)]),
        Polygon([(0, 5000), (5000, 5000), (5000, 10000), (0, 10000)]),
        Polygon([(5000, 5000), (10000, 5000), (10000, 10000), (5000, 10000)]),
    ]
    return gpd.GeoDataFrame(
        [{"zone_id": i, "geometry": p} for i, p in enumerate(polys)], crs="EPSG:2263"
    )


# ─── SchoolConfig tests ─────────────────────────────────────────────────────


def test_school_config_defaults():
    config = SchoolConfig()
    assert config.enabled is True
    assert config.count_per_zone == 1
    assert config.min_students == 100
    assert config.max_students == 2000


def test_school_config_custom_values():
    """Test SchoolConfig with custom values."""
    config = SchoolConfig(
        enabled=False,
        count_per_zone=3,
        min_students=200,
        max_students=1500,
    )
    assert config.enabled is False
    assert config.count_per_zone == 3
    assert config.min_students == 200
    assert config.max_students == 1500


# ─── generate_schools tests ─────────────────────────────────────────────────


def test_generate_schools_disabled(school_spec):
    """Disabled schools should return empty GeoDataFrame."""
    school_spec.operational.schools.enabled = False
    result = generate_schools(
        school_spec,
        gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263"),
        gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263"),
        SeedState.from_master(42),
    )
    assert len(result) == 0


def test_generate_schools_with_zones(school_spec, sample_zones):
    """Schools should be generated when zones are provided."""
    streets = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    result = generate_schools(
        school_spec,
        sample_zones,
        streets,
        SeedState.from_master(42),
    )
    assert len(result) > 0
    assert "NGUID" in result.columns
    assert "Name" in result.columns
    assert "SchoolType" in result.columns
    assert "GradeRange" in result.columns
    assert "Capacity" in result.columns
    assert "Students" in result.columns
    assert all(g.is_valid for g in result.geometry)
    assert all(g.geom_type == "Polygon" for g in result.geometry)


def test_generate_schools_nguid_unique(school_spec, sample_zones):
    """All schools should have unique NGUIDs."""
    streets = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    result = generate_schools(
        school_spec,
        sample_zones,
        streets,
        SeedState.from_master(42),
    )
    nguiids = result["NGUID"].tolist()
    assert len(nguiids) == len(set(nguiids)), "Duplicate NGUIDs found"


def test_generate_schools_deterministic(school_spec, sample_zones):
    """Same seed produces same schools."""
    streets = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    r1 = generate_schools(school_spec, sample_zones, streets, SeedState.from_master(42))
    r2 = generate_schools(school_spec, sample_zones, streets, SeedState.from_master(42))
    assert len(r1) == len(r2)
    assert list(r1["NGUID"]) == list(r2["NGUID"])


def test_generate_schools_within_extent(school_spec, sample_zones):
    """Schools should be within the town extent."""
    streets = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    result = generate_schools(
        school_spec,
        sample_zones,
        streets,
        SeedState.from_master(42),
    )
    extent_box = box(0, 0, 10000, 10000)
    for _, school in result.iterrows():
        assert school.geometry.within(extent_box), (
            f"School outside extent: {school.geometry.wkt[:100]}"
        )


def test_generate_schools_capacity_range(school_spec, sample_zones):
    """School capacity should be within configured range."""
    streets = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    result = generate_schools(
        school_spec,
        sample_zones,
        streets,
        SeedState.from_master(42),
    )
    min_students = school_spec.operational.schools.min_students
    max_students = school_spec.operational.schools.max_students
    for _, school in result.iterrows():
        assert min_students <= school["Capacity"] <= max_students
