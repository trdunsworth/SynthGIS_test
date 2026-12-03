"""
Tests for H3 spatial indexing in synthgis.h3_index.

Covers H3Indexer polyfill, cell conversion, k-ring, and zones_to_h3.
"""

from __future__ import annotations

from shapely.geometry import Point, Polygon, box

import geopandas as gpd
import pytest

from synthgis.h3_index import H3Indexer, create_h3_indexer


# ─── H3Indexer tests ─────────────────────────────────────────────────────────

def test_h3_indexer_init():
    """H3Indexer should store the resolution."""
    indexer = H3Indexer(resolution=9)
    assert indexer.resolution == 9


def test_h3_indexer_invalid_resolution():
    """Invalid resolutions should raise ValueError."""
    with pytest.raises(ValueError):
        H3Indexer(resolution=-1)
    with pytest.raises(ValueError):
        H3Indexer(resolution=16)


def test_h3_indexer_point_to_cell():
    """Converting a point to an H3 cell should return a string."""
    indexer = H3Indexer(resolution=9)
    pt = Point(-74.0060, 40.7128)  # NYC approx (lon, lat)
    cell = indexer.point_to_cell(pt)
    assert isinstance(cell, str)
    assert len(cell) > 0


def test_h3_indexer_cell_to_polygon():
    """Converting an H3 cell to a polygon should return a valid Polygon."""
    indexer = H3Indexer(resolution=9)
    pt = Point(-74.0060, 40.7128)
    cell = indexer.point_to_cell(pt)
    poly = indexer.cell_to_polygon(cell)
    assert isinstance(poly, Polygon)
    assert poly.is_valid
    assert not poly.is_empty


def test_h3_indexer_cells_to_geodataframe():
    """Converting cells to GeoDataFrame should work."""
    indexer = H3Indexer(resolution=9)
    cells = ["8a2a1072b2bffff", "8a2a1072b2fffff"]  # example H3 cells
    # Use real cells from a point
    pt = Point(-74.0060, 40.7128)
    cell = indexer.point_to_cell(pt)
    gdf = indexer.cells_to_geodataframe([cell])
    assert len(gdf) == 1
    assert "h3_index" in gdf.columns
    assert gdf.iloc[0]["h3_index"] == cell
    assert gdf.crs is not None


def test_h3_indexer_k_ring():
    """K-ring should return neighboring cells."""
    indexer = H3Indexer(resolution=9)
    pt = Point(-74.0060, 40.7128)
    center_cell = indexer.point_to_cell(pt)
    neighbors = indexer.k_ring(center_cell, k=1)
    assert len(neighbors) == 6  # h3 v4 grid_ring returns 6 neighbors for k=1
    assert center_cell not in neighbors  # center not included in ring


def test_h3_indexer_polyfill():
    """Polyfill should return cells covering a polygon."""
    indexer = H3Indexer(resolution=10)  # finer resolution for small area
    poly = box(-74.01, 40.70, -74.00, 40.72)  # small box in NYC
    cells = indexer.polyfill(poly)
    assert len(cells) > 0
    assert all(isinstance(c, str) for c in cells)


def test_h3_indexer_zones_to_h3():
    """Converting zones to H3 should produce a GeoDataFrame."""
    indexer = H3Indexer(resolution=10)
    polys = [
        Polygon([(0, 0), (1000, 0), (1000, 1000), (0, 1000)]),
        Polygon([(1000, 0), (2000, 0), (2000, 1000), (1000, 1000)]),
    ]
    zones = gpd.GeoDataFrame(
        [{"zone_id": i, "geometry": p} for i, p in enumerate(polys)],
        crs="EPSG:2263",
    )
    result = indexer.zones_to_h3(zones)
    assert len(result) > 0
    assert "h3_index" in result.columns
    assert "zone_id" in result.columns


def test_h3_indexer_isochrone_to_h3():
    """Isochrone aggregation should produce H3 cells."""
    indexer = H3Indexer(resolution=10)
    nodes = [(-74.0, 40.7), (-74.01, 40.71), (-73.99, 40.72)]
    result = indexer.isochrone_to_h3(nodes)
    assert len(result) > 0
    assert "h3_index" in result.columns
    assert "geometry" in result.columns


def test_h3_indexer_resolution_edge_length():
    """Edge length lookup should return reasonable values."""
    length = H3Indexer.resolution_edge_length_m(9)
    assert length > 0
    assert length < 10000  # resolution 9 is ~2.5km


def test_create_h3_indexer():
    """Factory function should return an H3Indexer."""
    indexer = create_h3_indexer(resolution=8)
    assert isinstance(indexer, H3Indexer)
    assert indexer.resolution == 8
