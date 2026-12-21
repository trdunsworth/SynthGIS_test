"""
Tests for 3D building generation in synthgis.buildings.building_3d.

Covers RoofType, Building3DConfig, Building3D, extrusion functions,
generate_buildings_3d, and add_ground_elevation_to_parcels.
"""

from __future__ import annotations

import geopandas as gpd
import pytest
from shapely.geometry import Polygon

from synthgis.buildings.building_3d import (
    Building3D,
    Building3DConfig,
    RoofType,
    add_ground_elevation_to_parcels,
    create_building_3d_config,
    extrude_building,
    extrude_building_flat,
    extrude_building_gabled,
    generate_buildings_3d,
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
def building_3d_spec():
    return TownSpec(
        metadata=MetadataConfig(
            name="Build3DTown",
            state="3D",
            county="Test County",
            municipality="Build3Dville",
            nguid_domain="build3dtest.local",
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
def sample_footprint():
    return Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])  # 100 sqm


# ─── RoofType tests ─────────────────────────────────────────────────────────


def test_roof_type_values():
    assert RoofType.FLAT.value == "flat"
    assert RoofType.GABLED.value == "gabled"
    assert RoofType.HIPPED.value == "hipped"
    assert RoofType.MANSARD.value == "mansard"
    assert RoofType.DOME.value == "dome"


# ─── Building3DConfig tests ─────────────────────────────────────────────────


def test_building_3d_config_defaults():
    config = Building3DConfig()
    assert config.floor_height_m == 3.0
    assert config.ground_elevation_m == 0.0
    assert config.roof_type == RoofType.FLAT
    assert config.roof_pitch_deg == 30.0
    assert config.eaves_overhang_m == 0.5


# ─── create_building_3d_config tests ────────────────────────────────────────


def test_create_building_3d_config(building_3d_spec):
    config = create_building_3d_config(building_3d_spec, "residential")
    assert isinstance(config, Building3DConfig)
    assert config.roof_type == RoofType.GABLED  # residential -> gabled


def test_create_building_3d_config_commercial(building_3d_spec):
    config = create_building_3d_config(building_3d_spec, "commercial")
    assert config.roof_type == RoofType.FLAT  # commercial -> flat


# ─── extrude_building_flat tests ────────────────────────────────────────────


def test_extrude_building_flat(sample_footprint):
    from shapely.geometry import MultiPolygon

    config = Building3DConfig(floor_height_m=3.0, ground_elevation_m=0.0, roof_type=RoofType.FLAT)
    result = extrude_building_flat(sample_footprint, 2, config)
    assert isinstance(result, MultiPolygon)
    assert not result.is_empty


def test_extrude_building_flat_empty():
    from shapely.geometry import Polygon

    empty = Polygon()
    config = Building3DConfig()
    result = extrude_building_flat(empty, 1, config)
    assert result.is_empty


# ─── extrude_building_gabled tests ──────────────────────────────────────────


def test_extrude_building_gabled(sample_footprint):
    config = Building3DConfig(floor_height_m=3.0, ground_elevation_m=0.0, roof_type=RoofType.GABLED)
    result = extrude_building_gabled(sample_footprint, 2, config)
    assert not result.is_empty


# ─── extrude_building tests ─────────────────────────────────────────────────


def test_extrude_building_returns_building3d(sample_footprint):
    config = Building3DConfig(floor_height_m=3.0, ground_elevation_m=0.0)
    result = extrude_building(sample_footprint, 2, config)
    assert isinstance(result, Building3D)
    assert result.floors == 2
    assert result.height_m > 0
    assert result.volume_m3 > 0
    assert result.footprint_2d.equals(sample_footprint)


def test_extrude_building_gabled_roof(sample_footprint):
    config = Building3DConfig(floor_height_m=3.0, ground_elevation_m=0.0, roof_type=RoofType.GABLED)
    result = extrude_building(sample_footprint, 2, config)
    # Gabled roof should add height beyond wall height
    wall_height = 2 * 3.0  # 2 floors * 3m
    assert result.height_m > wall_height


# ─── generate_buildings_3d tests ────────────────────────────────────────────


def test_generate_buildings_3d_empty(building_3d_spec):
    empty = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    result = generate_buildings_3d(empty, building_3d_spec, SeedState.from_master(42))
    assert len(result) == 0


def test_generate_buildings_3d_single(sample_footprint, building_3d_spec):
    buildings = gpd.GeoDataFrame(
        [{"floors": 2, "zone_type": "residential", "geometry": sample_footprint}], crs="EPSG:2263"
    )
    result = generate_buildings_3d(buildings, building_3d_spec, SeedState.from_master(42))
    assert len(result) == 1
    assert "height_m" in result.columns
    assert "volume_m3" in result.columns
    assert "roof_type" in result.columns
    assert "centroid_z" in result.columns


# ─── add_ground_elevation_to_parcels tests ──────────────────────────────────


def test_add_ground_elevation_no_dem():
    parcels = gpd.GeoDataFrame(
        [{"geometry": Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])}], crs="EPSG:2263"
    )
    result = add_ground_elevation_to_parcels(
        parcels, dem_raster=None, seed_state=SeedState.from_master(42)
    )
    assert "ground_elevation" in result.columns
    assert len(result["ground_elevation"]) == 1
