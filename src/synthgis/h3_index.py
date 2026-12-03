"""
H3 spatial indexing for SynthGIS.

Provides Uber's H3 hexagonal spatial indexing for multi-resolution
spatial partitioning, efficient spatial joins, isochrone aggregation,
and regional assembly. Integrates the h3 library (v4 API).
"""

from __future__ import annotations

from typing import Optional

import geopandas as gpd
import h3
import numpy as np
from shapely.geometry import Point, Polygon


class H3Indexer:
    """
    H3 spatial indexer for multi-resolution spatial operations.

    H3 provides a hierarchical hexagonal grid that is ideal for:
    - Multi-resolution spatial partitioning (town → neighborhood → block)
    - Efficient spatial joins (faster than STRtree for large datasets)
    - Isochrone aggregation (drive-time reachability as hex cells)
    - Regional assembly (harmonizing multiple towns at common resolution)
    - SynthCCD integration (dispatch zones as H3 cells)
    """

    def __init__(self, resolution: int = 9):
        """
        Initialize H3 indexer with a given resolution.

        Args:
            resolution: H3 resolution level (0-15). Resolution 9 ≈ 174m
                edge length (~0.1 km² per cell). Resolution 10 ≈ 87m.
        """
        if not 0 <= resolution <= 15:
            raise ValueError("H3 resolution must be between 0 and 15")
        self.resolution = resolution

    def polyfill(self, geometry: Polygon) -> list[str]:
        """
        Fill a polygon with H3 cells at the configured resolution.

        Args:
            geometry: Shapely Polygon to fill.

        Returns:
            List of H3 cell indices (strings) covering the polygon.
        """
        geojson = geometry.__geo_interface__
        return h3.geo_to_cells(geojson, self.resolution)

    def cell_to_polygon(self, h3_index: str) -> Polygon:
        """
        Convert an H3 cell index to a Shapely Polygon.

        Args:
            h3_index: H3 cell index string.

        Returns:
            Shapely Polygon representing the hex cell boundary.
        """
        boundary = h3.cell_to_boundary(h3_index)
        # h3 returns (lat, lon) pairs; shapely expects (x, y) = (lon, lat)
        coords = [(lon, lat) for lat, lon in boundary]
        return Polygon(coords)

    def cells_to_geodataframe(
        self, h3_indices: list[str], crs: str = "EPSG:4326"
    ) -> gpd.GeoDataFrame:
        """
        Convert a list of H3 cell indices to a GeoDataFrame.

        Args:
            h3_indices: List of H3 cell index strings.
            crs: CRS string for the output GeoDataFrame.

        Returns:
            GeoDataFrame with 'h3_index' column and Polygon geometries.
        """
        polygons = [self.cell_to_polygon(h) for h in h3_indices]
        return gpd.GeoDataFrame(
            {"h3_index": h3_indices, "geometry": polygons}, crs=crs
        )

    def point_to_cell(self, point: Point) -> str:
        """
        Convert a Point to its containing H3 cell index.

        Args:
            point: Shapely Point (x=lon, y=lat in WGS84).

        Returns:
            H3 cell index string containing the point.
        """
        return h3.latlng_to_cell(point.y, point.x, self.resolution)

    def cell_center(self, h3_index: str) -> Point:
        """
        Get the center point of an H3 cell.

        Args:
            h3_index: H3 cell index string.

        Returns:
            Shapely Point at the cell center (lon, lat).
        """
        lat, lng = h3.cell_to_latlng(h3_index)
        return Point(lng, lat)

    def k_ring(self, h3_index: str, k: int) -> list[str]:
        """
        Get all H3 cells within k rings of the given cell.

        Args:
            h3_index: Center H3 cell index.
            k: Number of rings (1 = immediate neighbors).

        Returns:
            List of H3 cell indices in the k-ring neighborhood.
        """
        return h3.grid_ring(h3_index, k)

    def isochrone_to_h3(
        self,
        reachable_nodes: list[tuple[float, float]],
        origin_cell: Optional[str] = None,
    ) -> gpd.GeoDataFrame:
        """
        Aggregate network isochrone reachable nodes into H3 cells.

        Args:
            reachable_nodes: List of (x, y) coordinates reachable within
                the drive-time threshold.
            origin_cell: Optional H3 cell of the origin point.

        Returns:
            GeoDataFrame of H3 cells covering the reachable area.
        """
        cells = set()
        for x, y in reachable_nodes:
            # Assume coordinates are in WGS84 (lng, lat) for H3
            cell = h3.latlng_to_cell(y, x, self.resolution)
            cells.add(cell)

        cell_list = list(cells)
        if origin_cell and origin_cell not in cell_list:
            cell_list.append(origin_cell)

        return self.cells_to_geodataframe(cell_list)

    def zones_to_h3(
        self, zones: gpd.GeoDataFrame, crs: str = "EPSG:4326"
    ) -> gpd.GeoDataFrame:
        """
        Convert service zone polygons to H3 cells for SynthCCD dispatch.

        Each zone is filled with H3 cells at the configured resolution,
        producing a multi-resolution representation suitable for dispatch
        and spatial joins.

        Args:
            zones: GeoDataFrame of service zone polygons.
            crs: Target CRS for the output (default EPSG:4326 for H3).

        Returns:
            GeoDataFrame with 'h3_index', 'zone_id', and geometry columns.
        """
        records = []
        # Reproject entire zones GeoDataFrame to WGS84 once if needed
        if zones.crs is not None and zones.crs.to_string() != "EPSG:4326":
            zones_wgs84 = zones.to_crs("EPSG:4326")
        else:
            zones_wgs84 = zones

        for _, zone in zones_wgs84.iterrows():
            zone_id = zone.get("zone_id", zone.get("ZoneNum", "unknown"))
            geom = zone.geometry
            cells = self.polyfill(geom)
            for cell in cells:
                records.append({"h3_index": cell, "zone_id": zone_id})

        if not records:
            return gpd.GeoDataFrame(
                columns=["h3_index", "zone_id", "geometry"], crs=crs
            )

        cells_gdf = self.cells_to_geodataframe(
            [r["h3_index"] for r in records], crs=crs
        )
        cells_gdf["zone_id"] = [r["zone_id"] for r in records]
        return cells_gdf

    @staticmethod
    def resolution_edge_length_m(resolution: int) -> float:
        """
        Return the approximate edge length (in meters) for an H3 resolution.

        Args:
            resolution: H3 resolution level (0-15).

        Returns:
            Approximate edge length in meters.
        """
        return h3.average_hexagon_edge_length(resolution, unit="m")


def create_h3_indexer(resolution: int = 9) -> H3Indexer:
    """Factory function to create an H3Indexer."""
    return H3Indexer(resolution=resolution)
