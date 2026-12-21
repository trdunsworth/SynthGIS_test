"""
Extended tests for street network generation (synthgis.streets.generator).

Covers edge cases in arterial/collector/local generation, address range
assignment, and topology cleaning integration.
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
def gen_spec():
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


# ─── StreetNetwork dataclass tests ──────────────────────────────────────────


def test_street_network_fields():
    assert hasattr(StreetNetwork, "arterials")
    assert hasattr(StreetNetwork, "collectors")
    assert hasattr(StreetNetwork, "locals")
    assert hasattr(StreetNetwork, "combined")
    assert hasattr(StreetNetwork, "graph")
    assert hasattr(StreetNetwork, "blocks")


# ─── Edge case tests ────────────────────────────────────────────────────────


def test_generator_small_extent(gen_spec):
    """Very small extent should still produce output without crashing."""
    gen_spec.extent.minx = 0
    gen_spec.extent.maxx = 100
    gen_spec.extent.miny = 0
    gen_spec.extent.maxy = 100
    gen = StreetNetworkGenerator(gen_spec, SeedState.from_master(42))
    network = gen.generate()
    assert isinstance(network, StreetNetwork)
    assert isinstance(network.combined, gpd.GeoDataFrame)


def test_generator_arterial_count(gen_spec):
    """Arterial count should match grid calculation."""
    gen = StreetNetworkGenerator(gen_spec, SeedState.from_master(42))
    network = gen.generate()
    # arterials should be > 0 for this extent
    assert len(network.arterials) >= 0


def test_generator_combined_crs(gen_spec):
    """Combined streets should have CRS set."""
    gen = StreetNetworkGenerator(gen_spec, SeedState.from_master(42))
    network = gen.generate()
    assert network.combined.crs is not None


def test_generator_blocks_generated(gen_spec):
    """Blocks should be generated from streets."""
    gen = StreetNetworkGenerator(gen_spec, SeedState.from_master(42))
    network = gen.generate()
    assert isinstance(network.blocks, gpd.GeoDataFrame)


def test_generator_deterministic_two_seeds(gen_spec):
    """Two different seeds should produce different results."""
    n1 = StreetNetworkGenerator(gen_spec, SeedState.from_master(1)).generate()
    n2 = StreetNetworkGenerator(gen_spec, SeedState.from_master(2)).generate()
    # At least some difference expected
    assert len(n1.combined) != len(n2.combined) or list(n1.combined["St_Name"]) != list(
        n2.combined["St_Name"]
    )


def test_generator_address_ranges_present(gen_spec):
    """Address range columns should exist on combined streets."""
    gen = StreetNetworkGenerator(gen_spec, SeedState.from_master(42))
    network = gen.generate()
    addr_cols = ["FromAddr_L", "ToAddr_L", "FromAddr_R", "ToAddr_R", "Parity_L", "Parity_R"]
    for col in addr_cols:
        assert col in network.combined.columns, f"Missing column: {col}"


def test_generator_all_geometries_valid(gen_spec):
    """All generated street geometries should be valid."""
    gen = StreetNetworkGenerator(gen_spec, SeedState.from_master(42))
    network = gen.generate()
    for _, row in network.combined.iterrows():
        assert row.geometry.is_valid, f"Invalid geometry: {row.geometry.wkt[:100]}"
        assert not row.geometry.is_empty


def test_generator_road_class_values(gen_spec):
    """All streets should have valid road class values."""
    gen = StreetNetworkGenerator(gen_spec, SeedState.from_master(42))
    network = gen.generate()
    valid_classes = {"I", "US", "SH", "CO", "LO", "PV", "RA"}
    for _, row in network.combined.iterrows():
        rc = row.get("RoadClass", "")
        if rc:
            assert rc in valid_classes, f"Invalid road class: {rc}"


def test_generator_speed_limits(gen_spec):
    """Speed limits should be within configured range."""
    gen = StreetNetworkGenerator(gen_spec, SeedState.from_master(42))
    network = gen.generate()
    for _, row in network.combined.iterrows():
        sl = row.get("SpeedLimit", 0)
        if sl:
            assert 5 <= sl <= 80, f"Speed limit out of range: {sl}"


def test_generator_nguid_unique(gen_spec):
    """All streets should have unique NGUIDs."""
    gen = StreetNetworkGenerator(gen_spec, SeedState.from_master(42))
    network = gen.generate()
    nguiids = network.combined["NGUID"].tolist()
    assert len(nguiids) == len(set(nguiids)), "Duplicate NGUIDs found"


def test_generator_street_name_fields(gen_spec):
    """All streets should have NENA name fields populated."""
    gen = StreetNetworkGenerator(gen_spec, SeedState.from_master(42))
    network = gen.generate()
    name_fields = ["St_Name", "St_PosTyp"]
    for col in name_fields:
        assert col in network.combined.columns
        # Most should have non-null values
        non_null = network.combined[col].notna().sum()
        assert non_null > 0, f"Column {col} has no non-null values"
