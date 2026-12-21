"""
Tests for building footprint generation in synthgis.buildings.footprints.

Covers BuildingFootprintGenerator and generate_building_footprints.
"""

from __future__ import annotations

import geopandas as gpd
import pytest
from shapely.geometry import Polygon

from synthgis.buildings.footprints import (
    BuildingFootprintGenerator,
    generate_building_footprints,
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
def footprint_spec():
    return TownSpec(
        metadata=MetadataConfig(
            name="BuildTown",
            state="BT",
            county="Test County",
            municipality="Buildville",
            nguid_domain="buildtest.local",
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
def sample_parcels_footprints():
    polys = [
        Polygon([(0, 0), (100, 0), (100, 100), (0, 100)]),  # 10000 sqm
        Polygon([(100, 0), (200, 0), (200, 100), (100, 100)]),  # 10000 sqm
    ]
    return gpd.GeoDataFrame(
        [{"parcel_id": i, "zone_type": "residential", "geometry": p} for i, p in enumerate(polys)],
        crs="EPSG:2263",
    )


# ─── BuildingFootprintGenerator tests ───────────────────────────────────────


def test_generator_init(footprint_spec):
    gen = BuildingFootprintGenerator(footprint_spec, SeedState.from_master(42))
    assert gen.spec is footprint_spec


def test_generate_empty_parcels(footprint_spec):
    empty = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    gen = BuildingFootprintGenerator(footprint_spec, SeedState.from_master(42))
    result = gen.generate(empty)
    assert len(result) == 0


def test_generate_building_footprints(sample_parcels_footprints, footprint_spec):
    """Should produce at least one building per large enough parcel."""
    result = generate_building_footprints(
        sample_parcels_footprints, footprint_spec, SeedState.from_master(42)
    )
    assert len(result) >= 1
    assert "geometry" in result.columns
    assert "building_id" in result.columns
    assert "parcel_id" in result.columns
    assert "zone_type" in result.columns
    assert "floors" in result.columns
    assert "building_type" in result.columns
    assert all(g.is_valid for g in result.geometry)
    assert all(not g.is_empty for g in result.geometry)


def test_generate_buildings_within_parcels(sample_parcels_footprints, footprint_spec):
    """Buildings should be within their parent parcels."""
    result = generate_building_footprints(
        sample_parcels_footprints, footprint_spec, SeedState.from_master(42)
    )
    for _, bldg in result.iterrows():
        parcel_idx = bldg["parcel_id"]
        if parcel_idx >= 0 and parcel_idx < len(sample_parcels_footprints):
            parcel_geom = sample_parcels_footprints.geometry.iloc[parcel_idx]
            assert bldg.geometry.within(parcel_geom), (
                f"Building {bldg['building_id']} not within its parcel"
            )


def test_generate_deterministic(sample_parcels_footprints, footprint_spec):
    """Same seed produces same buildings."""
    r1 = generate_building_footprints(
        sample_parcels_footprints, footprint_spec, SeedState.from_master(42)
    )
    r2 = generate_building_footprints(
        sample_parcels_footprints, footprint_spec, SeedState.from_master(42)
    )
    assert len(r1) == len(r2)


def test_generate_skips_tiny_parcels(footprint_spec):
    """Parcels too small for any building should be skipped."""
    tiny = Polygon([(0, 0), (1, 0), (1, 1), (0, 1)])  # 1 sqm, too small
    parcels = gpd.GeoDataFrame(
        [{"parcel_id": 0, "zone_type": "residential", "geometry": tiny}], crs="EPSG:2263"
    )
    result = generate_building_footprints(parcels, footprint_spec, SeedState.from_master(42))
    assert len(result) == 0
