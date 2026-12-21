"""
Tests for land use zoning assignment in synthgis.parcels.zoning.

Covers ZoningAssigner and assign_zoning convenience function.
"""

from __future__ import annotations

import geopandas as gpd
import pytest
from shapely.geometry import Polygon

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
from synthgis.parcels.zoning import ZoningAssigner, assign_zoning
from synthgis.seeding import SeedState

# ─── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture
def zoning_spec():
    return TownSpec(
        metadata=MetadataConfig(
            name="ZoneTown",
            state="ZT",
            county="Test County",
            municipality="Zoneville",
            nguid_domain="zonetest.local",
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
                proportion=0.7,
                min_parcel_sqm=400,
                max_parcel_sqm=2000,
                setback_m=6,
                building_coverage=0.35,
                floors=[1, 2],
            ),
            commercial=ZoningTypeConfig(
                proportion=0.2,
                min_parcel_sqm=1000,
                max_parcel_sqm=10000,
                setback_m=10,
                building_coverage=0.5,
                floors=[1, 3],
            ),
            industrial=ZoningTypeConfig(
                proportion=0.05,
                min_parcel_sqm=5000,
                max_parcel_sqm=50000,
                setback_m=15,
                building_coverage=0.6,
                floors=[1, 2],
            ),
            civic=ZoningTypeConfig(
                proportion=0.05,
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
def sample_blocks_zoning():
    polys = [
        Polygon([(0, 0), (100, 0), (100, 100), (0, 100)]),
        Polygon([(100, 0), (200, 0), (200, 100), (100, 100)]),
        Polygon([(0, 100), (100, 100), (100, 200), (0, 200)]),
        Polygon([(100, 100), (200, 100), (200, 200), (100, 200)]),
    ]
    return gpd.GeoDataFrame(
        [{"block_id": i, "geometry": p} for i, p in enumerate(polys)],
        crs="EPSG:2263",
    )


# ─── ZoningAssigner tests ───────────────────────────────────────────────────


def test_zoning_assigner_init(zoning_spec):
    assigner = ZoningAssigner(zoning_spec, SeedState.from_master(42))
    assert assigner.spec is zoning_spec
    assert assigner.zoning_config is zoning_spec.zoning


def test_assign_to_blocks(zoning_spec, sample_blocks_zoning):
    """assign_to_blocks should add zone_type column to all blocks."""
    assigner = ZoningAssigner(zoning_spec, SeedState.from_master(42))
    # Need streets for arterial detection
    from shapely.geometry import LineString

    arterials = gpd.GeoDataFrame(
        [{"geometry": LineString([(0, 0), (200, 0)]), "RoadClass": "SH"}], crs="EPSG:2263"
    )
    result = assigner.assign_to_blocks(sample_blocks_zoning, arterials)
    assert "zone_type" in result.columns
    assert len(result) == len(sample_blocks_zoning)
    assert all(
        z in ("residential", "commercial", "industrial", "civic") for z in result["zone_type"]
    )


def test_assign_to_blocks_no_streets_raises(zoning_spec, sample_blocks_zoning):
    """assign_to_blocks with unit_type='blocks' requires streets."""
    from synthgis.parcels.zoning import assign_zoning

    with pytest.raises(ValueError, match="streets required"):
        assign_zoning(
            sample_blocks_zoning, zoning_spec, SeedState.from_master(42), unit_type="blocks"
        )


def test_assign_to_parcels(zoning_spec):
    """assign_to_parcels should add zone_type column."""
    assigner = ZoningAssigner(zoning_spec, SeedState.from_master(42))
    parcels = gpd.GeoDataFrame(
        [{"parcel_id": 0, "geometry": Polygon([(0, 0), (50, 0), (50, 50), (0, 50)])}],
        crs="EPSG:2263",
    )
    result = assigner.assign_to_parcels(parcels)
    assert "zone_type" in result.columns


def test_assign_zoning_convenience_function(zoning_spec, sample_blocks_zoning):
    """assign_zoning convenience function should work for blocks."""
    from shapely.geometry import LineString

    arterials = gpd.GeoDataFrame(
        [{"geometry": LineString([(0, 0), (200, 0)]), "RoadClass": "SH"}], crs="EPSG:2263"
    )
    result = assign_zoning(
        sample_blocks_zoning,
        zoning_spec,
        SeedState.from_master(42),
        unit_type="blocks",
        streets=arterials,
    )
    assert "zone_type" in result.columns


def test_assign_zoning_convenience_function_parcels(zoning_spec):
    """assign_zoning convenience function should work for parcels."""
    parcels = gpd.GeoDataFrame(
        [{"parcel_id": 0, "geometry": Polygon([(0, 0), (50, 0), (50, 50), (0, 50)])}],
        crs="EPSG:2263",
    )
    result = assign_zoning(
        parcels,
        zoning_spec,
        SeedState.from_master(42),
        unit_type="parcels",
    )
    assert "zone_type" in result.columns


def test_assign_zoning_invalid_unit_type(zoning_spec, sample_blocks_zoning):
    """Invalid unit_type should raise ValueError."""
    with pytest.raises(ValueError, match="Unknown unit_type"):
        assign_zoning(
            sample_blocks_zoning, zoning_spec, SeedState.from_master(42), unit_type="invalid"
        )


def test_zoning_deterministic(zoning_spec, sample_blocks_zoning):
    """Same seed produces same zone assignments."""
    from shapely.geometry import LineString

    arterials = gpd.GeoDataFrame(
        [{"geometry": LineString([(0, 0), (200, 0)]), "RoadClass": "SH"}], crs="EPSG:2263"
    )
    r1 = assign_zoning(
        sample_blocks_zoning,
        zoning_spec,
        SeedState.from_master(42),
        unit_type="blocks",
        streets=arterials,
    )
    r2 = assign_zoning(
        sample_blocks_zoning,
        zoning_spec,
        SeedState.from_master(42),
        unit_type="blocks",
        streets=arterials,
    )
    assert list(r1["zone_type"]) == list(r2["zone_type"])
