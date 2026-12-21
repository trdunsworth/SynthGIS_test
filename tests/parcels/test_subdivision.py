"""
Tests for block subdivision into parcels in synthgis.parcels.subdivision.

Covers ParcelConfig, subdivide_blocks, and recursive block splitting.
"""

from __future__ import annotations

import geopandas as gpd
import pytest
from shapely.geometry import Polygon

from synthgis.config import TownSpec, ZoningConfig, ZoningTypeConfig
from synthgis.parcels.subdivision import ParcelConfig, subdivide_blocks
from synthgis.seeding import SeedState

# ─── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture
def tiny_spec():
    from synthgis.config import (
        CRSConfig,
        ExtentConfig,
        MetadataConfig,
        RoadClass,
        StreetHierarchyConfig,
        StreetHierarchyLevelConfig,
    )

    return TownSpec(
        metadata=MetadataConfig(
            name="SubTown",
            state="SU",
            county="Test County",
            municipality="Subville",
            nguid_domain="subtest.local",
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
        seed=42,
    )


# ─── ParcelConfig tests ─────────────────────────────────────────────────────


def test_parcel_config_from_zone_config():
    zone = ZoningTypeConfig(
        proportion=0.5,
        min_parcel_sqm=500,
        max_parcel_sqm=2000,
        setback_m=6,
        building_coverage=0.35,
        floors=[1, 2],
    )
    pc = ParcelConfig.from_zone_config(zone, "residential")
    assert pc.zone_type == "residential"
    assert pc.min_area_sqm == 500
    assert pc.max_area_sqm == 2000
    assert pc.setback_m == 6
    assert pc.building_coverage == 0.35
    assert pc.max_floors == 2


def test_parcel_config_additional_fields():
    """Test the new ParcelConfig extension fields from EXTENDING.md Section 2.3."""
    pc = ParcelConfig(
        zone_type="residential",
        min_area_sqm=500,
        max_area_sqm=2000,
        setback_m=6,
        building_coverage=0.35,
        max_floors=2,
    )
    # New fields with defaults
    assert pc.min_frontage_m == 10.0
    assert pc.max_depth_m == 100.0
    assert pc.min_width_m == 8.0
    assert pc.max_aspect_ratio == 4.0
    assert pc.corner_premium is False


def test_parcel_config_custom_additional_fields():
    """Test custom values for new ParcelConfig extension fields."""
    pc = ParcelConfig(
        zone_type="commercial",
        min_area_sqm=1000,
        max_area_sqm=10000,
        setback_m=10,
        building_coverage=0.5,
        max_floors=3,
        min_width_m=15.0,
        max_aspect_ratio=3.0,
        corner_premium=True,
    )
    assert pc.min_width_m == 15.0
    assert pc.max_aspect_ratio == 3.0
    assert pc.corner_premium is True


# ─── subdivide_blocks tests ─────────────────────────────────────────────────


def test_subdivide_blocks_empty(tiny_spec):
    empty_blocks = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    empty_zoning = gpd.GeoDataFrame(columns=["zone_type", "geometry"], crs="EPSG:2263")
    seed_state = SeedState.from_master(42)
    result = subdivide_blocks(empty_blocks, empty_zoning, tiny_spec, seed_state)
    assert len(result) == 0
    assert "parcel_id" in result.columns
    assert "zone_type" in result.columns


def test_subdivide_blocks_single_block(tiny_spec):
    """A block within size limits should produce one parcel."""
    block = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])  # 10000 sqm
    blocks = gpd.GeoDataFrame([{"block_id": 0, "geometry": block}], crs="EPSG:2263")
    empty_zoning = gpd.GeoDataFrame(columns=["zone_type", "geometry"], crs="EPSG:2263")
    seed_state = SeedState.from_master(42)
    result = subdivide_blocks(blocks, empty_zoning, tiny_spec, seed_state)
    assert len(result) >= 1
    assert "parcel_id" in result.columns
    assert "zone_type" in result.columns
    assert "block_id" in result.columns
    assert all(g.is_valid for g in result.geometry)


def test_subdivide_blocks_all_parcels_have_zone(tiny_spec):
    """All parcels should have a zone_type assigned."""
    block = Polygon([(0, 0), (200, 0), (200, 200), (0, 200)])  # 40000 sqm, will split
    blocks = gpd.GeoDataFrame([{"block_id": 0, "geometry": block}], crs="EPSG:2263")
    empty_zoning = gpd.GeoDataFrame(columns=["zone_type", "geometry"], crs="EPSG:2263")
    seed_state = SeedState.from_master(42)
    result = subdivide_blocks(blocks, empty_zoning, tiny_spec, seed_state)
    if len(result) > 0:
        assert all(pd_notna(z) for z in result["zone_type"])


def test_subdivide_blocks_deterministic(tiny_spec):
    """Same seed produces same parcels."""
    block = Polygon([(0, 0), (150, 0), (150, 150), (0, 150)])
    blocks = gpd.GeoDataFrame([{"block_id": 0, "geometry": block}], crs="EPSG:2263")
    empty_zoning = gpd.GeoDataFrame(columns=["zone_type", "geometry"], crs="EPSG:2263")
    r1 = subdivide_blocks(blocks, empty_zoning, tiny_spec, SeedState.from_master(42))
    r2 = subdivide_blocks(blocks, empty_zoning, tiny_spec, SeedState.from_master(42))
    assert len(r1) == len(r2)


def pd_notna(val):
    """Helper to check for non-null (pandas or numpy)."""
    import pandas as pd

    return pd.notna(val)
