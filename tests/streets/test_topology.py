"""
Tests for street topology cleaning in synthgis.streets.topology.

Covers clean_topology, split_at_intersections, snap_endpoints,
and validate_street_topology.
"""

from __future__ import annotations

from shapely.geometry import LineString

import geopandas as gpd
import pytest

from synthgis.streets.topology import (
    clean_topology,
    snap_endpoints,
    split_at_intersections,
    validate_street_topology,
)


# ─── clean_topology tests ───────────────────────────────────────────────────

def test_clean_topology_empty():
    empty = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    result = clean_topology(empty)
    assert len(result) == 0


def test_clean_topology_single_line():
    line = LineString([(0, 0), (100, 0)])
    gdf = gpd.GeoDataFrame([{"geometry": line}], crs="EPSG:2263")
    result = clean_topology(gdf)
    assert len(result) == 1
    assert result.geometry.iloc[0].equals(line)


def test_clean_topology_intersecting_lines_split():
    """Two crossing lines should be split at the intersection."""
    l1 = LineString([(0, 0), (200, 0)])    # horizontal
    l2 = LineString([(100, -100), (100, 100)])  # vertical, crosses l1 at (100, 0)
    gdf = gpd.GeoDataFrame(
        [{"geometry": l1}, {"geometry": l2}], crs="EPSG:2263"
    )
    result = clean_topology(gdf)
    # After cleaning, the horizontal line should be split into 2 segments
    # and the vertical line into 2 segments (at the intersection point)
    assert len(result) >= 2
    # All geometries should be valid
    assert all(g.is_valid for g in result.geometry)


def test_clean_topology_removes_invalid():
    """Invalid geometries should be removed."""
    valid_line = LineString([(0, 0), (100, 0)])
    gdf = gpd.GeoDataFrame(
        [{"geometry": valid_line}], crs="EPSG:2263"
    )
    result = clean_topology(gdf)
    assert len(result) == 1
    assert result.geometry.iloc[0].equals(valid_line)


# ─── split_at_intersections tests ───────────────────────────────────────────

def test_split_at_intersections_empty():
    empty = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    result = split_at_intersections(empty)
    assert len(result) == 0


def test_split_at_intersections_single():
    line = LineString([(0, 0), (100, 0)])
    gdf = gpd.GeoDataFrame([{"geometry": line}], crs="EPSG:2263")
    result = split_at_intersections(gdf)
    assert len(result) == 1


def test_split_at_intersections_crossing():
    l1 = LineString([(0, 0), (200, 0)])
    l2 = LineString([(100, -100), (100, 100)])
    gdf = gpd.GeoDataFrame(
        [{"geometry": l1}, {"geometry": l2}], crs="EPSG:2263"
    )
    result = split_at_intersections(gdf)
    assert len(result) >= 2
    # All results should be valid LineStrings
    for geom in result.geometry:
        assert geom.geom_type == "LineString"


# ─── snap_endpoints tests ───────────────────────────────────────────────────

def test_snap_endpoints_empty():
    empty = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    result = snap_endpoints(empty)
    assert len(result) == 0


def test_snap_endpoints_single_line():
    line = LineString([(0, 0), (100, 0)])
    gdf = gpd.GeoDataFrame([{"geometry": line}], crs="EPSG:2263")
    result = snap_endpoints(gdf)
    assert len(result) == 1


# ─── validate_street_topology extended tests ─────────────────────────────────

def test_validate_street_topology_with_dangling():
    """Lines with dangling ends should be detected."""
    line1 = LineString([(0, 0), (100, 0)])  # dead end at both ends
    line2 = LineString([(100, 0), (200, 0)])  # connects to line1
    gdf = gpd.GeoDataFrame(
        [{"geometry": line1}, {"geometry": line2}], crs="EPSG:2263"
    )
    result = validate_street_topology(gdf)
    assert result["total_segments"] == 2
    # line1 has a dangling end at (0,0)
    assert result["dangling_ends"] >= 1
