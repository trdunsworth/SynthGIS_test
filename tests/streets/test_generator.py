"""
Tests for street network generation in synthgis.streets.generator.

Covers StreetNetworkGenerator, StreetNetwork dataclass, and the
full generation pipeline (arterials, collectors, locals, blocks).
"""

from __future__ import annotations

import geopandas as gpd
import pytest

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
from synthgis.streets.generator import StreetNetwork, StreetNetworkGenerator

# ─── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture
def generator_spec():
    return TownSpec(
        metadata=MetadataConfig(
            name="GenTown",
            state="GT",
            county="Test County",
            municipality="Genville",
            nguid_domain="gentest.local",
        ),
        crs=CRSConfig(),
        extent=ExtentConfig(minx=0, maxx=2000, miny=0, maxy=2000),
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
def street_generator(generator_spec):
    return StreetNetworkGenerator(generator_spec, SeedState.from_master(42))


# ─── StreetNetwork dataclass tests ──────────────────────────────────────────


def test_street_network_dataclass_fields():
    """StreetNetwork should have all expected fields."""
    assert hasattr(StreetNetwork, "arterials")
    assert hasattr(StreetNetwork, "collectors")
    assert hasattr(StreetNetwork, "locals")
    assert hasattr(StreetNetwork, "combined")
    assert hasattr(StreetNetwork, "graph")
    assert hasattr(StreetNetwork, "blocks")


# ─── StreetNetworkGenerator tests ───────────────────────────────────────────


def test_generator_init(generator_spec):
    gen = StreetNetworkGenerator(generator_spec, SeedState.from_master(42))
    assert gen.spec is generator_spec
    assert gen.crs == generator_spec.crs.projected
    assert gen.extent is generator_spec.extent


def test_generate_returns_street_network(street_generator, _generator_spec):
    network = street_generator.generate()
    assert isinstance(network, StreetNetwork)
    assert isinstance(network.arterials, gpd.GeoDataFrame)
    assert isinstance(network.collectors, gpd.GeoDataFrame)
    assert isinstance(network.locals, gpd.GeoDataFrame)
    assert isinstance(network.combined, gpd.GeoDataFrame)
    assert network.combined.crs is not None
    assert network.graph is not None


def test_generate_deterministic(generator_spec):
    """Same seed produces same network structure."""
    n1 = StreetNetworkGenerator(generator_spec, SeedState.from_master(42)).generate()
    n2 = StreetNetworkGenerator(generator_spec, SeedState.from_master(42)).generate()
    assert len(n1.arterials) == len(n2.arterials)
    assert len(n1.combined) == len(n2.combined)


def test_generate_arterials_have_required_fields(street_generator):
    network = street_generator.generate()
    if len(network.arterials) > 0:
        required = ["NGUID", "St_Name", "RoadClass", "SpeedLimit", "geometry"]
        for col in required:
            assert col in network.arterials.columns, f"Missing column: {col}"


def test_generate_combined_has_address_columns(street_generator):
    """Combined streets should have address range columns after generation."""
    network = street_generator.generate()
    addr_cols = ["FromAddr_L", "ToAddr_L", "FromAddr_R", "ToAddr_R", "Parity_L", "Parity_R"]
    for col in addr_cols:
        assert col in network.combined.columns, f"Missing address column: {col}"


def test_generate_address_ranges_valid_direction(street_generator):
    """Address ranges should have From <= To."""
    network = street_generator.generate()
    for _, row in network.combined.iterrows():
        if row["FromAddr_L"] is not None and row["ToAddr_L"] is not None:
            assert row["FromAddr_L"] <= row["ToAddr_L"], (
                f"Left range reversed: {row['FromAddr_L']} > {row['ToAddr_L']}"
            )
        if row["FromAddr_R"] is not None and row["ToAddr_R"] is not None:
            assert row["FromAddr_R"] <= row["ToAddr_R"], (
                f"Right range reversed: {row['FromAddr_R']} > {row['ToAddr_R']}"
            )


def test_generate_all_geometries_valid(street_generator):
    """All generated street geometries should be valid."""
    network = street_generator.generate()
    for _, row in network.combined.iterrows():
        assert row.geometry.is_valid, f"Invalid geometry: {row.geometry.wkt[:100]}"
        assert not row.geometry.is_empty


def test_generate_graph_has_nodes(street_generator):
    network = street_generator.generate()
    assert network.graph.number_of_nodes() > 0


def test_generate_different_seeds_different_output(generator_spec):
    """Different seeds should produce different street networks."""
    n1 = StreetNetworkGenerator(generator_spec, SeedState.from_master(1)).generate()
    n2 = StreetNetworkGenerator(generator_spec, SeedState.from_master(2)).generate()
    # At least the arterial count or names should differ
    assert len(n1.arterials) != len(n2.arterials) or list(n1.arterials["St_Name"]) != list(
        n2.arterials["St_Name"]
    )
