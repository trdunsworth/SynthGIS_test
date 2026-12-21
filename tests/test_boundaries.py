"""
Tests for boundary generation in synthgis.boundaries.

Covers provisioning boundary, service boundaries (PSAP/fire/police/EMS),
Voronoi partitioning, topology validation, and NGUID assignment.
"""

from __future__ import annotations

import geopandas as gpd
import pytest
from shapely.geometry import box

from synthgis.boundaries import (
    SERVICE_URN,
    BoundaryLayers,
    generate_all_boundaries,
    generate_provisioning_boundary,
    generate_service_boundaries,
    validate_boundary_topology,
)
from synthgis.config import TownSpec
from synthgis.seeding import SeedState

# ─── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture
def tiny_spec():
    from synthgis.config import (
        AddressingConfig,
        AddressingScheme,
        CRSConfig,
        ExtentConfig,
        MetadataConfig,
        RoadClass,
        StreetHierarchyConfig,
        StreetHierarchyLevelConfig,
        ZoningConfig,
        ZoningTypeConfig,
    )

    return TownSpec(
        metadata=MetadataConfig(
            name="TinyTown",
            state="TT",
            county="Test County",
            municipality="Tinyville",
            nguid_domain="tiny.local",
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
def tiny_seed(tiny_spec):
    return SeedState.from_master(tiny_spec.seed or 42)


# ─── generate_provisioning_boundary tests ──────────────────────────────────


def test_generate_provisioning_boundary(tiny_spec, tiny_seed):
    gdf = generate_provisioning_boundary(tiny_spec, tiny_seed.rng("boundaries"))
    assert len(gdf) == 1
    assert gdf.crs is not None
    assert gdf.crs.to_epsg() == 2263
    assert "NGUID" in gdf.columns
    assert gdf.iloc[0]["NGUID"].startswith("urn:emergency:uid:gid:tiny.local:prov-")
    assert gdf.iloc[0]["DataSource"] == "SYNTHETIC"
    geom = gdf.geometry.iloc[0]
    assert geom.is_valid
    assert not geom.is_empty


def test_generate_provisioning_boundary_within_extent(tiny_spec, tiny_seed):
    gdf = generate_provisioning_boundary(tiny_spec, tiny_seed.rng("boundaries"))
    extent_box = box(
        tiny_spec.extent.minx, tiny_spec.extent.miny, tiny_spec.extent.maxx, tiny_spec.extent.maxy
    )
    assert gdf.geometry.iloc[0].within(extent_box)


# ─── generate_service_boundaries tests ─────────────────────────────────────


def test_generate_service_boundaries(tiny_spec, tiny_seed):
    provisioning = generate_provisioning_boundary(tiny_spec, tiny_seed.rng("boundaries"))
    boundaries = generate_service_boundaries(tiny_spec, provisioning, tiny_seed)
    assert "psap" in boundaries
    assert "fire" in boundaries
    assert "police" in boundaries
    assert "ems" in boundaries

    # PSAP count matches config
    assert len(boundaries["psap"]) == tiny_spec.operational.psap_count
    # Other services match response_zones_per_service
    n_zones = tiny_spec.operational.response_zones_per_service
    assert len(boundaries["fire"]) == n_zones
    assert len(boundaries["police"]) == n_zones
    assert len(boundaries["ems"]) == n_zones


def test_generate_service_boundaries_service_urns(tiny_spec, tiny_seed):
    provisioning = generate_provisioning_boundary(tiny_spec, tiny_seed.rng("boundaries"))
    boundaries = generate_service_boundaries(tiny_spec, provisioning, tiny_seed)
    assert boundaries["psap"].iloc[0]["ServiceURN"] == SERVICE_URN["psap"]
    assert boundaries["fire"].iloc[0]["ServiceURN"] == SERVICE_URN["fire"]
    assert boundaries["police"].iloc[0]["ServiceURN"] == SERVICE_URN["police"]
    assert boundaries["ems"].iloc[0]["ServiceURN"] == SERVICE_URN["ems"]


def test_generate_service_boundaries_no_overlaps(tiny_spec, tiny_seed):
    """Voronoi partitions should not overlap within a layer."""
    provisioning = generate_provisioning_boundary(tiny_spec, tiny_seed.rng("boundaries"))
    boundaries = generate_service_boundaries(tiny_spec, provisioning, tiny_seed)
    for name, gdf in boundaries.items():
        if len(gdf) > 1:
            union = gdf.geometry.unary_union
            # Sum of individual areas should equal union area (no overlaps)
            total_area = sum(gdf.geometry.area)
            union_area = union.area
            assert abs(total_area - union_area) < 1.0, f"{name} has overlaps"


def test_generate_service_boundaries_within_provisioning(tiny_spec, tiny_seed):
    """All service boundaries should be within the provisioning boundary."""
    provisioning = generate_provisioning_boundary(tiny_spec, tiny_seed.rng("boundaries"))
    boundaries = generate_service_boundaries(tiny_spec, provisioning, tiny_seed)
    prov_union = provisioning.geometry.unary_union
    for name in ["psap", "fire", "police", "ems"]:
        svc_union = boundaries[name].geometry.unary_union
        assert svc_union.within(prov_union.buffer(0.1)), f"{name} extends outside provisioning"


# ─── generate_all_boundaries tests ──────────────────────────────────────────


def test_generate_all_boundaries_returns_boundary_layers(tiny_spec, tiny_seed):
    layers = generate_all_boundaries(tiny_spec, tiny_seed)
    assert isinstance(layers, BoundaryLayers)
    assert isinstance(layers.provisioning, gpd.GeoDataFrame)
    assert isinstance(layers.psap, gpd.GeoDataFrame)
    assert isinstance(layers.fire, gpd.GeoDataFrame)
    assert isinstance(layers.police, gpd.GeoDataFrame)
    assert isinstance(layers.ems, gpd.GeoDataFrame)


def test_generate_all_boundaries_deterministic(tiny_spec):
    """Same seed produces same boundaries."""
    b1 = generate_all_boundaries(tiny_spec, SeedState.from_master(42))
    b2 = generate_all_boundaries(tiny_spec, SeedState.from_master(42))
    assert len(b1.psap) == len(b2.psap)
    assert len(b1.fire) == len(b2.fire)


# ─── validate_boundary_topology tests ───────────────────────────────────────


def test_validate_boundary_topology_clean(tiny_spec, tiny_seed):
    layers = generate_all_boundaries(tiny_spec, tiny_seed)
    errors = validate_boundary_topology(layers)
    assert errors == [], f"Expected no topology errors, got: {errors}"


def test_validate_boundary_topology_invalid_geometry(tiny_spec, tiny_seed):
    """Injecting an invalid geometry should produce an error."""
    layers = generate_all_boundaries(tiny_spec, tiny_seed)
    # Replace a valid geometry with an invalid one (self-intersecting polygon)
    from shapely.geometry import Polygon

    invalid_poly = Polygon([(0, 0), (10, 10), (0, 10), (10, 0)])  # bowtie = invalid
    layers.psap = layers.psap.copy()
    layers.psap.geometry = layers.psap.geometry.map(lambda _g: invalid_poly)
    errors = validate_boundary_topology(layers)
    assert any("invalid" in e.lower() for e in errors), (
        f"Expected invalid geometry error, got: {errors}"
    )
