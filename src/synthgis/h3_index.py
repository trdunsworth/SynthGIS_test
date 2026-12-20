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
import pandas as pd
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union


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

    # ------------------------------------------------------------------
    # Town partitioning into H3 grid
    # ------------------------------------------------------------------

    def partition_town(
        self,
        extent: tuple[float, float, float, float] | Polygon,
        crs: str = "EPSG:4326",
    ) -> gpd.GeoDataFrame:
        """
        Partition a town extent into H3 cells.

        Each cell represents a hexagonal area at the configured
        resolution, suitable for spatial operations, aggregation,
        and multi-resolution analysis.

        Args:
            extent: Bounding box (minx, miny, maxx, maxy) or Polygon
                defining the town area to partition.
            crs: CRS of the input extent (will be reprojected to WGS84
                for H3 computation, then output in the target crs).

        Returns:
            GeoDataFrame with 'h3_index', 'cell_area_m2', and geometry
            columns for each H3 cell covering the extent.
        """
        if isinstance(extent, tuple):
            geom = box(*extent)
        elif hasattr(extent, "__iter__") and len(extent) == 4:
            # numpy array or list from total_bounds
            geom = box(*extent)
        else:
            geom = extent

        # H3 operates on lat/lng (EPSG:4326). Reproject input to WGS84.
        input_crs = crs if crs else "EPSG:4326"
        if input_crs != "EPSG:4326":
            geom_gdf = gpd.GeoDataFrame(geometry=[geom], crs=input_crs)
            geom_gdf = geom_gdf.to_crs("EPSG:4326")
            geom = geom_gdf.geometry.iloc[0]

        cells = self.polyfill(geom)
        gdf = self.cells_to_geodataframe(cells, crs="EPSG:4326")

        # Compute cell area in square meters (approximate)
        edge_m = self.resolution_edge_length_m(self.resolution)
        # Hexagon area = (3*sqrt(3)/2) * edge^2
        cell_area = (3 * np.sqrt(3) / 2) * edge_m**2
        gdf["cell_area_m2"] = cell_area
        gdf["resolution"] = self.resolution

        if crs != "EPSG:4326":
            gdf = gdf.to_crs(crs)

        return gdf

    def multi_resolution_partition(
        self,
        extent: tuple[float, float, float, float] | Polygon,
        resolutions: list[int] | None = None,
        base_crs: str = "EPSG:4326",
    ) -> dict[int, gpd.GeoDataFrame]:
        """
        Partition a town extent into H3 cells at multiple resolutions.

        Useful for regional assembly where towns need to be harmonized
        at a common resolution, or for multi-scale spatial analysis.

        Args:
            extent: Bounding box or Polygon defining the area.
            resolutions: List of H3 resolutions (default: [6, 8, 10, 12]).
            base_crs: Target CRS for output GeoDataFrames.

        Returns:
            Dictionary mapping resolution -> GeoDataFrame of H3 cells.
        """
        if resolutions is None:
            resolutions = [6, 8, 10, 12]

        result: dict[int, gpd.GeoDataFrame] = {}
        for res in resolutions:
            indexer = H3Indexer(resolution=res)
            result[res] = indexer.partition_town(extent, crs=base_crs)

        return result

    # ------------------------------------------------------------------
    # Spatial join using H3
    # ------------------------------------------------------------------

    def spatial_join(
        self,
        points: gpd.GeoDataFrame,
        target_gdf: gpd.GeoDataFrame,
        target_column: str = "zone_id",
    ) -> gpd.GeoDataFrame:
        """
        Efficient spatial join using H3 cells as an intermediate index.

        Points are assigned to H3 cells, then joined to target features
        that intersect those cells. Much faster than STRtree for large
        datasets.

        Args:
            points: GeoDataFrame of point features.
            target_gdf: GeoDataFrame of target polygons to join against.
            target_column: Column name from target_gdf to transfer.

        Returns:
            Points GeoDataFrame with an added target_column from the
            joined target feature.
        """
        if len(points) == 0:
            points[target_column] = None
            return points

        # Ensure points are in WGS84 for H3
        if points.crs is not None and points.crs.to_string() != "EPSG:4326":
            points_wgs84 = points.to_crs("EPSG:4326")
        else:
            points_wgs84 = points

        # Assign each point to an H3 cell
        points_wgs84 = points_wgs84.copy()
        points_wgs84["h3_index"] = [
            self.point_to_cell(pt) for pt in points_wgs84.geometry
        ]

        # Get unique cells and polyfill target zones
        unique_cells = points_wgs84["h3_index"].unique()
        cell_polys = {}
        for cell in unique_cells:
            cell_polys[cell] = self.cell_to_polygon(cell)

        cells_gdf = gpd.GeoDataFrame(
            {"h3_index": list(cell_polys.keys()),
             "geometry": list(cell_polys.values())},
            crs="EPSG:4326",
        )

        # Spatial join: cells to target zones
        if target_gdf.crs is not None and target_gdf.crs.to_string() != "EPSG:4326":
            target_wgs84 = target_gdf.to_crs("EPSG:4326")
        else:
            target_wgs84 = target_gdf

        cells_joined = gpd.sjoin(
            cells_gdf,
            target_wgs84[[target_column, "geometry"]],
            how="inner",
            predicate="intersects",
        )

        # Map cell -> target value
        cell_to_target = cells_joined.groupby("h3_index")[target_column].first().to_dict()

        # Assign to points
        points[target_column] = points_wgs84["h3_index"].map(cell_to_target)

        return points

    # ------------------------------------------------------------------
    # SynthCCD dispatch cells
    # ------------------------------------------------------------------

    def synthccd_dispatch_cells(
        self,
        stations: gpd.GeoDataFrame,
        zones: gpd.GeoDataFrame,
        service: str = "fire",
        crs: str = "EPSG:4326",
    ) -> gpd.GeoDataFrame:
        """
        Generate SynthCCD dispatch cells combining stations and zones.

        Creates H3 cells covering each response zone, annotated with
        the nearest station for SynthCCD incident dispatch simulation.

        Args:
            stations: GeoDataFrame of station points with 'service' column.
            zones: GeoDataFrame of response zone polygons.
            service: Service type filter (fire, police, ems).
            crs: Target CRS for output.

        Returns:
            GeoDataFrame with 'h3_index', 'zone_id', 'station_id',
            'service', and geometry columns.
        """
        service_stations = stations[
            stations.get("service", stations.get("ServiceType", "")) == service
        ] if "service" in stations.columns or "ServiceType" in stations.columns else stations

        if len(zones) == 0:
            return gpd.GeoDataFrame(
                columns=["h3_index", "zone_id", "station_id", "service", "geometry"],
                crs=crs,
            )

        # Convert zones to H3 cells
        zone_cells = self.zones_to_h3(zones, crs="EPSG:4326")

        if len(zone_cells) == 0:
            return gpd.GeoDataFrame(
                columns=["h3_index", "zone_id", "station_id", "service", "geometry"],
                crs=crs,
            )

        # Find nearest station for each cell centroid
        if len(service_stations) > 0:
            if service_stations.crs is not None and service_stations.crs.to_string() != "EPSG:4326":
                stations_wgs84 = service_stations.to_crs("EPSG:4326")
            else:
                stations_wgs84 = service_stations

            station_coords = np.array([
                [pt.x, pt.y] for pt in stations_wgs84.geometry
            ])
            station_ids = stations_wgs84.index.astype(str).tolist()

            records = []
            for _, cell in zone_cells.iterrows():
                centroid = cell.geometry.centroid
                # Find nearest station
                dists = np.sqrt(
                    (station_coords[:, 0] - centroid.x) ** 2 +
                    (station_coords[:, 1] - centroid.y) ** 2
                )
                nearest_idx = int(np.argmin(dists))
                records.append({
                    "h3_index": cell["h3_index"],
                    "zone_id": cell["zone_id"],
                    "station_id": station_ids[nearest_idx],
                    "service": service,
                    "geometry": cell.geometry,
                })
        else:
            records = []
            for _, cell in zone_cells.iterrows():
                records.append({
                    "h3_index": cell["h3_index"],
                    "zone_id": cell["zone_id"],
                    "station_id": None,
                    "service": service,
                    "geometry": cell.geometry,
                })

        result = gpd.GeoDataFrame(records, crs="EPSG:4326")
        if crs != "EPSG:4326":
            result = result.to_crs(crs)
        return result

    # ------------------------------------------------------------------
    # ISO 3166-style hierarchical parent/child
    # ------------------------------------------------------------------

    def cell_to_parent(self, h3_index: str) -> str:
        """Get the parent H3 cell (one resolution coarser)."""
        return h3.cell_to_parent(h3_index)

    def cell_to_children(self, h3_index: str) -> list[str]:
        """Get child H3 cells (one resolution finer)."""
        return h3.cell_to_children(h3_index)

    def compact_cells(self, h3_indices: list[str]) -> list[str]:
        """
        Compact a list of H3 cells to the coarsest possible representation.

        Args:
            h3_indices: List of H3 cell indices.

        Returns:
            Compacted list of H3 cell indices.
        """
        return h3.compact_cells(h3_indices)

    def uncompact_cells(
        self,
        h3_indices: list[str],
        target_resolution: int,
    ) -> list[str]:
        """
        Uncompact cells to a target resolution.

        Args:
            h3_indices: List of compact H3 cell indices.
            target_resolution: Target resolution to uncompact to.

        Returns:
            List of H3 cell indices at target_resolution.
        """
        return h3.uncompact_cells(h3_indices, target_resolution)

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
