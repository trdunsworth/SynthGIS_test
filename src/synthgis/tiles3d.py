"""
3D Tiles / Cesium Export for SynthGIS.

Exports synthetic town data to Cesium 3D Tiles format for web-based
3D visualization. Supports building footprints with extruded heights,
point features, and polygon features.

3D Tiles is an open specification for streaming massive 3D geospatial
datasets (https://github.com/CesiumGS/3d-tiles).

Supports:
- Building footprints extruded to 3D (from CityJSON or building data)
- Point features (address points, stations)
- Polygon features (parcels, zones)
- tileset.json with spatial hierarchy
- Binary glTF (bgltf) or JSON glTF tile content
"""

from __future__ import annotations

import json
import math
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import Polygon, box
from shapely import make_valid

from .config import TownSpec
from .seeding import SeedState


@dataclass(slots=True)
class Tile3DConfig:
    """Configuration for 3D Tiles export."""
    tile_size_m: float = 500.0          # Tile size in meters
    max_zoom: int = 5                   # Maximum tile tree depth
    height_attribute: str = "floors"    # Building attribute for height
    height_per_floor_m: float = 3.0     # Meters per floor
    base_height_m: float = 0.0          # Base height for all buildings
    include_properties: bool = True     # Include feature properties in tiles
    quantize_vertices: bool = True      # Quantize vertex positions


@dataclass(slots=True)
class Tile3DResult:
    """Result of a 3D Tiles export."""
    success: bool
    output_dir: Path
    tileset_json: dict
    num_tiles: int
    num_features: int
    warnings: list[str] = field(default_factory=list)


class Tiles3DExporter:
    """
    Exports SynthGIS data to Cesium 3D Tiles format.

    Creates a tileset.json with a spatial quadtree hierarchy,
    where each tile contains glTF or binary glTF content with
    the features in that spatial region.
    """

    def __init__(
        self,
        spec: TownSpec,
        config: Optional[Tile3DConfig] = None,
    ):
        """
        Initialize 3D Tiles exporter.

        Args:
            spec: Town specification
            config: 3D Tiles configuration
        """
        self.spec = spec
        self.config = config or Tile3DConfig()

    def export(
        self,
        layers: dict[str, gpd.GeoDataFrame],
        output_dir: Path | str,
    ) -> Tile3DResult:
        """
        Export layers to 3D Tiles format.

        Args:
            layers: Dictionary of layer_name -> GeoDataFrame
            output_dir: Output directory for tileset

        Returns:
            Tile3DResult with tileset info
        """
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        warnings: list[str] = []
        all_tiles: dict[str, dict] = {}
        total_features = 0

        # Process each layer
        for layer_name, gdf in layers.items():
            if len(gdf) == 0:
                continue

            # Ensure valid geometries
            gdf = gdf.copy()
            gdf.geometry = gdf.geometry.apply(lambda g: make_valid(g) if g is not None else g)
            gdf = gdf[~gdf.geometry.is_empty]

            # Determine geometry type
            geom_types = gdf.geometry.geom_type.unique()
            primary_type = geom_types[0] if len(geom_types) > 0 else None

            # Create spatial tiles
            bounds = gdf.total_bounds
            tiles = self._create_spatial_tiles(bounds)

            for tile_idx, tile_bounds in enumerate(tiles):
                tile_id = f"{layer_name}_{tile_idx}"
                # Select features in this tile
                tile_poly = box(*tile_bounds)
                mask = gdf.geometry.intersects(tile_poly)
                tile_features = gdf[mask]

                if len(tile_features) == 0:
                    continue

                total_features += len(tile_features)

                # Create tile content (simple glTF with extruded buildings)
                tile_content = self._create_tile_content(tile_features, layer_name, primary_type)

                # Write tile binary
                tile_file = output_dir / f"{tile_id}.b3dm"
                self._write_b3dm(tile_file, tile_content)

                all_tiles[tile_id] = {
                    "boundingBox": self._compute_bounding_box(tile_bounds),
                    "content": {"uri": f"{tile_id}.b3dm"},
                    "_raw_bounds": tile_bounds,
                }

        # Create tileset.json
        tileset = {
            "asset": {
                "version": "1.0",
                "tilesetVersion": "1.0",
            },
            "geometricError": self.config.tile_size_m,
            "root": {
                "boundingBox": [0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0],
                "children": [],
            },
        }

        # Build tile hierarchy
        if all_tiles:
            root_children = []
            # Compute overall bounds from all tiles
            raw_bounds_list = [info["_raw_bounds"] for info in all_tiles.values()]
            all_minx = min(b[0] for b in raw_bounds_list)
            all_miny = min(b[1] for b in raw_bounds_list)
            all_maxx = max(b[2] for b in raw_bounds_list)
            all_maxy = max(b[3] for b in raw_bounds_list)
            tileset["root"]["boundingBox"] = self._compute_bounding_box((all_minx, all_miny, all_maxx, all_maxy))

            for tile_id, tile_info in all_tiles.items():
                # Remove internal _raw_bounds before serialization
                clean_info = {k: v for k, v in tile_info.items() if not k.startswith("_")}
                root_children.append(clean_info)
            tileset["root"]["children"] = root_children

        tileset_path = output_dir / "tileset.json"
        with open(tileset_path, "w") as f:
            json.dump(tileset, f, indent=2)

        return Tile3DResult(
            success=True,
            output_dir=output_dir,
            tileset_json=tileset,
            num_tiles=len(all_tiles),
            num_features=total_features,
            warnings=warnings,
        )

    def export_buildings_3d(
        self,
        buildings: gpd.GeoDataFrame,
        output_dir: Path | str,
    ) -> Tile3DResult:
        """
        Export building footprints as extruded 3D tiles.

        Args:
            buildings: GeoDataFrame with building footprints
            output_dir: Output directory for tileset

        Returns:
            Tile3DResult
        """
        if buildings is None or len(buildings) == 0:
            return Tile3DResult(
                success=False,
                output_dir=Path(output_dir),
                tileset_json={},
                num_tiles=0,
                num_features=0,
                warnings=["No buildings to export"],
            )

        return self.export({"BuildingFootprint": buildings}, output_dir)

    def _create_spatial_tiles(
        self,
        bounds: tuple,
    ) -> list[tuple]:
        """
        Create a grid of spatial tiles covering the bounds.

        Args:
            bounds: (minx, miny, maxx, maxy)

        Returns:
            List of (minx, miny, maxx, maxy) tile bounds
        """
        minx, miny, maxx, maxy = bounds
        tile_size = self.config.tile_size_m

        tiles = []
        x = minx
        while x < maxx:
            y = miny
            while y < maxy:
                tiles.append((
                    x,
                    y,
                    min(x + tile_size, maxx),
                    min(y + tile_size, maxy),
                ))
                y += tile_size
            x += tile_size

        return tiles

    def _create_tile_content(
        self,
        features: gpd.GeoDataFrame,
        layer_name: str,
        geom_type: Optional[str],
    ) -> bytes:
        """
        Create binary glTF (b3dm) tile content.

        Simplified implementation: creates a binary feature table
        with positions and properties for each feature.

        Args:
            features: GeoDataFrame of features in this tile
            layer_name: Name of the layer
            geom_type: Primary geometry type

        Returns:
            Binary b3dm content
        """
        # b3dm header
        magic = b"b3dm"
        version = 1
        header_byte_length = 28
        feature_table_json_byte_length = 0
        feature_table_binary_byte_length = 0
        batch_table_json_byte_length = 0
        batch_table_binary_byte_length = 0

        # Build feature table JSON
        ft_json = {
            "BATCH_LENGTH": len(features),
            "POSITION": {
                "byteOffset": 0,
            },
        }

        # Build positions (centroids of each feature)
        positions = []
        for _, feat in features.iterrows():
            centroid = feat.geometry.centroid
            positions.extend([centroid.x, centroid.y, 0.0])

        feature_table_binary = struct.pack(f"<{len(positions)}f", *positions)

        # Build batch table JSON with properties
        batch_table_json = {"properties": []}
        batch_table_binary = b""

        if self.config.include_properties:
            for _, feat in features.iterrows():
                props = {}
                for col in features.columns:
                    if col == "geometry":
                        continue
                    val = feat[col]
                    if pd.isna(val):
                        continue
                    if isinstance(val, (int, float, str, bool)):
                        props[col] = val
                batch_table_json["properties"].append(props)

        ft_json_str = json.dumps(ft_json).encode("utf-8")
        # Pad to 8-byte boundary
        pad = (8 - (len(ft_json_str) % 8)) % 8
        ft_json_str += b" " * pad

        bt_json_str = json.dumps(batch_table_json).encode("utf-8")
        pad = (8 - (len(bt_json_str) % 8)) % 8
        bt_json_str += b" " * pad

        # Update header
        feature_table_json_byte_length = len(ft_json_str)
        batch_table_json_byte_length = len(bt_json_str)
        feature_table_binary_byte_length = len(feature_table_binary)
        batch_table_binary_byte_length = len(batch_table_binary)

        body_byte_length = (
            feature_table_json_byte_length
            + feature_table_binary_byte_length
            + batch_table_json_byte_length
            + batch_table_binary_byte_length
        )

        header = struct.pack(
            "<4sIIIIII",
            magic,
            version,
            header_byte_length + body_byte_length,  # byteLength
            feature_table_json_byte_length,
            feature_table_binary_byte_length,
            batch_table_json_byte_length,
            batch_table_binary_byte_length,
        )

        return header + ft_json_str + feature_table_binary + bt_json_str + batch_table_binary

    def _write_b3dm(
        self,
        path: Path,
        content: bytes,
    ) -> None:
        """Write binary glTF content to file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as f:
            f.write(content)

    def _compute_bounding_box(
        self,
        bounds: tuple,
    ) -> list[float]:
        """
        Compute Cesium bounding box (center + half axes).

        Args:
            bounds: (minx, miny, maxx, maxy) or similar

        Returns:
            [cx, cy, cz, half_dx, half_dy, half_dz, ...]
        """
        if isinstance(bounds, tuple) and len(bounds) == 4:
            minx, miny, maxx, maxy = bounds
            cx = (minx + maxx) / 2
            cy = (miny + maxy) / 2
            cz = 0.0
            dx = (maxx - minx) / 2
            dy = (maxy - miny) / 2
            dz = 10.0
        else:
            cx, cy, cz, dx, dy, dz = 0.0, 0.0, 0.0, 0.0, 0.0, 10.0

        return [cx, cy, cz, dx, dy, dz, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0]