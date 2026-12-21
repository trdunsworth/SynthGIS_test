"""
Tests for address range assignment and interpolation in synthgis.streets.addressing.

Covers AddressRange, StreetAddressRanges, assign_address_ranges,
interpolate_address_point, and generate_address_points_for_segment.
"""

from __future__ import annotations

import geopandas as gpd
import numpy as np
from shapely.geometry import LineString, Point

from synthgis.streets.addressing import (
    AddressRange,
    Parity,
    StreetAddressRanges,
    assign_address_ranges,
    generate_address_points_for_segment,
    interpolate_address_point,
)

# ─── AddressRange tests ─────────────────────────────────────────────────────


def test_address_range_contains_even():
    r = AddressRange(from_addr=100, to_addr=110, parity=Parity.EVEN)
    assert r.contains(100)
    assert r.contains(102)
    assert r.contains(110)
    assert not r.contains(101)  # odd
    assert not r.contains(99)  # below range
    assert not r.contains(111)  # above range


def test_address_range_contains_odd():
    r = AddressRange(from_addr=101, to_addr=111, parity=Parity.ODD)
    assert r.contains(101)
    assert r.contains(103)
    assert r.contains(111)
    assert not r.contains(100)  # even
    assert not r.contains(112)  # above range


def test_address_range_contains_both():
    r = AddressRange(from_addr=100, to_addr=110, parity=Parity.BOTH)
    assert r.contains(100)
    assert r.contains(101)
    assert r.contains(105)


def test_address_range_contains_zero():
    r = AddressRange(from_addr=100, to_addr=110, parity=Parity.ZERO)
    assert not r.contains(100)
    assert not r.contains(105)


def test_address_range_reversed():
    r = AddressRange(from_addr=200, to_addr=100, parity=Parity.EVEN)
    assert not r.contains(150)  # reversed range contains nothing


def test_address_range_next_address():
    r = AddressRange(from_addr=100, to_addr=110, parity=Parity.EVEN)
    assert r.next_address(100) == 102
    assert r.next_address(108) == 110
    assert r.next_address(110) is None  # at end


def test_address_range_next_address_odd():
    r = AddressRange(from_addr=101, to_addr=111, parity=Parity.ODD)
    assert r.next_address(101) == 103
    assert r.next_address(109) == 111
    assert r.next_address(111) is None


# ─── StreetAddressRanges tests ──────────────────────────────────────────────


def test_street_address_ranges_get_side():
    left = AddressRange(from_addr=100, to_addr=200, parity=Parity.EVEN)
    right = AddressRange(from_addr=101, to_addr=201, parity=Parity.ODD)
    ranges = StreetAddressRanges(left=left, right=right)
    assert ranges.get_side("L") is left
    assert ranges.get_side("R") is right


# ─── interpolate_address_point tests ────────────────────────────────────────


def test_interpolate_address_point_in_range():
    line = LineString([(0, 0), (100, 0)])
    StreetAddressRanges(
        left=AddressRange(from_addr=100, to_addr=200, parity=Parity.EVEN),
        right=AddressRange(from_addr=101, to_addr=201, parity=Parity.ODD),
    )
    pt = interpolate_address_point(line, 150, 100, 200, Parity.EVEN, "L")
    assert pt is not None
    assert isinstance(pt, Point)
    # Point should be near the middle of the line
    assert abs(pt.x - 50) < 5


def test_interpolate_address_point_out_of_range():
    line = LineString([(0, 0), (100, 0)])
    pt = interpolate_address_point(line, 300, 100, 200, Parity.EVEN, "L")
    assert pt is None


def test_interpolate_address_point_wrong_parity():
    line = LineString([(0, 0), (100, 0)])
    # Address 101 is odd but range is even
    pt = interpolate_address_point(line, 101, 100, 200, Parity.EVEN, "L")
    assert pt is None


def test_interpolate_address_point_offset_side():
    """Left and right offsets should be on opposite sides of the line."""
    line = LineString([(0, 0), (100, 0)])
    pt_l = interpolate_address_point(line, 150, 100, 200, Parity.EVEN, "L", offset_m=10)
    pt_r = interpolate_address_point(line, 151, 101, 201, Parity.ODD, "R", offset_m=10)
    assert pt_l is not None
    assert pt_r is not None
    # Left side (y positive) vs right side (y negative) for a horizontal line going east
    assert pt_l.y > pt_r.y


# ─── assign_address_ranges tests ────────────────────────────────────────────


def test_assign_address_ranges_empty():
    """assign_address_ranges should add address range columns."""
    from synthgis.seeding import SeedState

    spec = TownSpec(
        metadata=MetadataConfig(),
        crs=CRSConfig(),
        extent=ExtentConfig_for_test(),
        street_hierarchy=StreetHierarchyConfig_for_test(),
        zoning=ZoningConfig_for_test(),
        addressing=AddressingConfig(
            scheme=AddressingScheme.GRID_QUADRANT,
            quadrant_origin="center",
            base_interval=100,
            parity="even_odd",
        ),
        seed=42,
    )
    seed_state = SeedState.from_master(42)
    blocks = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    # Need at least one street with St_Name for grouping
    from shapely.geometry import LineString

    streets = gpd.GeoDataFrame(
        [{"St_Name": "Main", "geometry": LineString([(0, 0), (100, 0)])}], crs="EPSG:2263"
    )
    result = assign_address_ranges(streets, blocks, spec, seed_state)
    assert "FromAddr_L" in result.columns
    assert "ToAddr_L" in result.columns
    assert "FromAddr_R" in result.columns
    assert "ToAddr_R" in result.columns
    assert "Parity_L" in result.columns
    assert "Parity_R" in result.columns


# Helpers for minimal spec in tests
from synthgis.config import (  # noqa: E402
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


def ExtentConfig_for_test():
    return ExtentConfig(minx=0, maxx=1000, miny=0, maxy=1000)


def StreetHierarchyConfig_for_test():
    return StreetHierarchyConfig(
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
    )


def ZoningConfig_for_test():
    return ZoningConfig(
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
    )


def test_assign_address_ranges_adds_columns(sample_streets):
    """assign_address_ranges should add address range columns."""
    from synthgis.seeding import SeedState

    spec = TownSpec(
        metadata=MetadataConfig(),
        crs=CRSConfig(),
        extent=ExtentConfig_for_test(),
        street_hierarchy=StreetHierarchyConfig_for_test(),
        zoning=ZoningConfig_for_test(),
        addressing=AddressingConfig(
            scheme=AddressingScheme.GRID_QUADRANT,
            quadrant_origin="center",
            base_interval=100,
            parity="even_odd",
        ),
        seed=42,
    )
    seed_state = SeedState.from_master(42)
    blocks = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    result = assign_address_ranges(sample_streets, blocks, spec, seed_state)
    assert "FromAddr_L" in result.columns
    assert "ToAddr_L" in result.columns
    assert "FromAddr_R" in result.columns
    assert "ToAddr_R" in result.columns
    assert "Parity_L" in result.columns
    assert "Parity_R" in result.columns


# ─── generate_address_points_for_segment tests ──────────────────────────────


def test_generate_address_points_for_segment_zero_range():
    """A segment with reversed address range should produce no points."""
    line = LineString([(0, 0), (100, 0)])
    row = gpd.GeoDataFrame(
        [
            {
                "FromAddr_L": 200,
                "ToAddr_L": 100,  # reversed range
                "FromAddr_R": 201,
                "ToAddr_R": 101,  # reversed range
                "Parity_L": "E",
                "Parity_R": "O",
                "St_Name": "Main",
                "St_PosTyp": "St",
                "St_PreDir": None,
                "St_PreTyp": None,
                "St_PosDir": None,
                "geometry": line,
            }
        ],
        crs="EPSG:2263",
    ).iloc[0]
    spec = TownSpec(
        metadata=MetadataConfig(),
        crs=CRSConfig(),
        extent=ExtentConfig_for_test(),
        street_hierarchy=StreetHierarchyConfig_for_test(),
        zoning=ZoningConfig_for_test(),
    )
    rng = np.random.default_rng(42)
    points = generate_address_points_for_segment(row, spec, rng)
    assert len(points) == 0


def test_generate_address_points_for_segment_with_range():
    """A segment with address range should produce points."""
    line = LineString([(0, 0), (100, 0)])
    row = gpd.GeoDataFrame(
        [
            {
                "FromAddr_L": 100,
                "ToAddr_L": 110,
                "FromAddr_R": 101,
                "ToAddr_R": 111,
                "Parity_L": "E",
                "Parity_R": "O",
                "St_Name": "Main",
                "St_PosTyp": "St",
                "St_PreDir": None,
                "St_PreTyp": None,
                "St_PosDir": None,
                "geometry": line,
            }
        ],
        crs="EPSG:2263",
    ).iloc[0]
    spec = TownSpec(
        metadata=MetadataConfig(),
        crs=CRSConfig(),
        extent=ExtentConfig_for_test(),
        street_hierarchy=StreetHierarchyConfig_for_test(),
        zoning=ZoningConfig_for_test(),
    )
    rng = np.random.default_rng(42)
    points = generate_address_points_for_segment(row, spec, rng)
    assert len(points) > 0
    # Each point should have NGUID, AddNum, geometry
    for p in points:
        assert "NGUID" in p
        assert "AddNum" in p
        assert "geometry" in p
        assert p["geometry"] is not None
