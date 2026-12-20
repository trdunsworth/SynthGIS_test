"""
CityJSON export for SynthGIS.

CityJSON is a JSON-based format for 3D city models (https://www.cityjson.org/).
Supports CityJSON 1.1+ with building geometries, attributes, and metadata.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Optional
from datetime import datetime

import geopandas as gpd
import numpy as np
from shapely.geometry import Polygon, MultiPolygon, Point, mapping
from shapely.ops import transform as shapely_transform

from ..config import TownSpec
from ..seeding import SeedState


class CityJSONExporter:
    """
    Export SynthGIS town to CityJSON format.
    
    Generates a CityJSON 1.1 file with:
    - CityObjects (buildings, terrain, streets, parcels)
    - Vertices (shared coordinate array)
    - Geometry (solids, surfaces)
    - Attributes (building properties)
    - Metadata (CRS, bbox, generator info)
    """
    
    def __init__(
        self,
        spec: TownSpec,
        seed_state: SeedState,
        precision: int = 3,
        coordinate_system: str = "EPSG:4326",
    ):
        self.spec = spec
        self.seed_state = seed_state
        self.precision = precision
        self.coordinate_system = coordinate_system
        
        # CityJSON structure
        self.cityjson = {
            "type": "CityJSON",
            "version": "1.1",
            "extensions": [],
            "metadata": {},
            "CityObjects": {},
            "vertices": [],
            "appearance": {},
            "geometry-templates": {},
        }
        
        # Track vertices for reuse (index sharing)
        self._vertex_map = {}  # (x, y, z) rounded -> vertex_index
        self._vertices = []    # List of [x, y, z]
        
    def _round_coord(self, coord: tuple[float, float, float]) -> tuple[float, float, float]:
        """Round coordinate to precision."""
        return tuple(round(c, self.precision) for c in coord)
    
    def _get_or_add_vertex(self, x: float, y: float, z: float) -> int:
        """Get vertex index, adding if new."""
        key = self._round_coord((x, y, z))
        if key in self._vertex_map:
            return self._vertex_map[key]
        idx = len(self._vertices)
        self._vertices.append(list(key))
        self._vertex_map[key] = idx
        return idx
    
    def _add_vertices(self, coords: list[tuple[float, float, float]]) -> list[int]:
        """Add multiple vertices, return indices."""
        return [self._get_or_add_vertex(x, y, z) for x, y, z in coords]
    
    def _polygon_to_surface(self, polygon: Polygon) -> dict:
        """Convert a shapely Polygon (with Z) to CityJSON surface (list of rings)."""
        # Exterior ring
        ext_coords = list(polygon.exterior.coords)
        ext_indices = self._add_vertices(ext_coords)
        
        # Interior rings (holes)
        int_rings = []
        for interior in polygon.interiors:
            int_coords = list(interior.coords)
            int_indices = self._add_vertices(int_coords)
            int_rings.append(int_indices)
        
        # CityJSON surface: [exterior_ring, interior_ring_1, ...]
        return [ext_indices] + int_rings
    
    def _multipolygon_to_solid(self, multipolygon: MultiPolygon) -> dict:
        """Convert a Z-enabled MultiPolygon to CityJSON Solid (list of surfaces)."""
        surfaces = []
        
        for polygon in multipolygon.geoms:
            if isinstance(polygon, Polygon) and not polygon.is_empty:
                # Determine if this is a horizontal face (roof/ground) or vertical (wall)
                # by checking Z variance
                coords = list(polygon.exterior.coords)
                zs = [c[2] for c in coords]
                z_variance = max(zs) - min(zs) if zs else 0
                
                surface = self._polygon_to_surface(polygon)
                surfaces.append(surface)
        
        # CityJSON Solid: list of surfaces (each surface = list of rings)
        return {
            "type": "Solid",
            "lod": 2,
            "boundaries": surfaces,
        }
    
    def _building_to_cityobject(self, building: gpd.GeoDataFrame, idx: int) -> dict:
        """Convert a single 3D building to CityJSON CityObject."""
        # Get geometry from first (and only) row
        geom = building.geometry.iloc[0] if hasattr(building.geometry, 'iloc') else building.geometry
        
        # Extract scalar attributes from the first row, excluding geometry
        attrs = {}
        for col in building.columns:
            if col != 'geometry':
                val = building[col].iloc[0] if hasattr(building[col], 'iloc') else building[col]
                attrs[col] = val
        
        # Convert geometry
        if isinstance(geom, MultiPolygon):
            solid = self._multipolygon_to_solid(geom)
            geometry = [solid]
        elif isinstance(geom, Polygon):
            surface = self._polygon_to_surface(geom)
            geometry = [{
                "type": "MultiSurface",
                "lod": 2,
                "boundaries": [surface],
            }]
        else:
            geometry = []
        
        # Build attributes - only JSON-serializable scalars
        attributes = {}
        for key, value in attrs.items():
            if value is None:
                continue
            # Convert numpy types to Python native
            if isinstance(value, (np.integer,)):
                value = int(value)
            elif isinstance(value, (np.floating,)):
                value = float(value)
            elif isinstance(value, (np.ndarray,)):
                value = value.tolist()
            # Skip geometry objects
            if hasattr(value, '__geo_interface__'):
                continue
            attributes[key] = value
        
        return {
            "type": "Building",
            "geometry": geometry,
            "attributes": attributes,
        }
    
    def _terrain_to_cityobject(self, terrain_gdf: gpd.GeoDataFrame) -> dict:
        """Convert terrain/TIN to CityJSON CityObject."""
        # For now, create a TIN from terrain points if available
        # This is a placeholder - full TIN generation would use Delaunay triangulation
        obj_id = "Terrain_000001"
        
        # If terrain has Z-enabled polygons (e.g., from DEM sampling)
        geom = terrain_gdf.geometry.iloc[0] if len(terrain_gdf) > 0 else None
        
        if geom and isinstance(geom, MultiPolygon):
            solid = self._multipolygon_to_solid(geom)
            geometry = [solid]
        else:
            geometry = []
        
        return {
            "type": "TINRelief",
            "geometry": geometry,
            "attributes": {
                "source": "DEM" if hasattr(self.spec, 'dem_path') else "synthetic",
            },
        }
    
    def _streets_to_cityobjects(self, streets_gdf: gpd.GeoDataFrame) -> dict:
        """Convert street network to CityJSON CityObjects (Road)."""
        objects = {}
        
        for idx, street in streets_gdf.iterrows():
            geom = street.geometry
            if geom.is_empty:
                continue
            
            # Buffer line to create road surface
            from shapely.ops import unary_union
            road_width = street.get('width', 10.0)  # meters
            
            if hasattr(geom, 'buffer'):
                road_poly = geom.buffer(road_width / 2, cap_style=2)
                if isinstance(road_poly, Polygon):
                    # Add Z from street elevation if available
                    z = street.get('ground_elevation', 0.0)
                    coords = [(x, y, z) for x, y in road_poly.exterior.coords]
                    surface = [self._add_vertices(coords)]
                    
                    obj_id = f"Road_{idx:06d}"
                    objects[obj_id] = {
                        "type": "Road",
                        "geometry": [{
                            "type": "MultiSurface",
                            "lod": 1,
                            "boundaries": [surface],
                        }],
                        "attributes": {
                            "name": street.get('name', ''),
                            "road_class": street.get('road_class', ''),
                            "surface_type": street.get('surface', ''),
                        },
                    }
        
        return objects
    
    def export(
        self,
        layers: dict[str, gpd.GeoDataFrame],
        output_path: str | Path,
        metadata_extra: Optional[dict] = None,
    ) -> Path:
        """
        Export all layers to CityJSON file.
        
        Args:
            layers: Dict of layer_name -> GeoDataFrame
                   Expected keys: 'buildings_3d', 'streets', 'parcels', 'terrain', 'addresses'
            output_path: Output .json file path
            metadata_extra: Additional metadata to include
            
        Returns:
            Path to written file
        """
        output_path = Path(output_path)
        
        # Build metadata
        town_name = getattr(self.spec.metadata, 'name', 'Untitled') if hasattr(self.spec, 'metadata') else 'Untitled'
        self.cityjson["metadata"] = {
            "referenceSystem": f"urn:ogc:def:crs:{self.coordinate_system}",
            "geographicalExtent": self._compute_bbox(layers),
            "datasetTitle": f"SynthGIS Town - {town_name}",
            "datasetReferenceDate": datetime.utcnow().isoformat() + "Z",
            "generator": "SynthGIS",
            "generatorVersion": "0.1.0",
            "metadataStandard": "CityJSON 1.1",
            "metadataStandardVersion": "1.1",
        }
        
        if metadata_extra:
            self.cityjson["metadata"].update(metadata_extra)
        
        # Process each layer
        obj_counter = 0
        
        # 1. Buildings (primary 3D objects)
        if 'buildings_3d' in layers and len(layers['buildings_3d']) > 0:
            buildings_gdf = layers['buildings_3d']
            for idx, building in buildings_gdf.iterrows():
                obj_counter += 1
                obj = self._building_to_cityobject(building.to_frame().T, obj_counter)
                self.cityjson["CityObjects"][f"Building_{obj_counter:06d}"] = obj
        
        # 2. Terrain
        if 'terrain' in layers and len(layers['terrain']) > 0:
            obj_counter += 1
            obj = self._terrain_to_cityobject(layers['terrain'])
            self.cityjson["CityObjects"][f"Terrain_{obj_counter:06d}"] = obj
        
        # 3. Streets
        if 'streets' in layers and len(layers['streets']) > 0:
            street_objects = self._streets_to_cityobjects(layers['streets'])
            for obj_id, obj in street_objects.items():
                self.cityjson["CityObjects"][obj_id] = obj
        
        # 4. Parcels (as LandUse)
        if 'parcels' in layers and len(layers['parcels']) > 0:
            parcels_gdf = layers['parcels']
            for idx, parcel in parcels_gdf.iterrows():
                obj_counter += 1
                # Convert parcel to MultiSurface (ground level)
                geom = parcel.geometry
                if geom and not geom.is_empty:
                    if isinstance(geom, Polygon):
                        z = parcel.get('ground_elevation', 0.0)
                        coords = [(x, y, z) for x, y in geom.exterior.coords]
                        surface = [self._add_vertices(coords)]
                        self.cityjson["CityObjects"][f"LandUse_{obj_counter:06d}"] = {
                            "type": "LandUse",
                            "geometry": [{
                                "type": "MultiSurface",
                                "lod": 1,
                                "boundaries": [surface],
                            }],
                            "attributes": {
                                "landuse_type": parcel.get('landuse', parcel.get('zone_type', 'unknown')),
                                "zone_type": parcel.get('zone_type', ''),
                                "area_m2": parcel.geometry.area,
                            },
                        }
        
        # Set vertices array
        self.cityjson["vertices"] = self._vertices
        
        # Write file
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w') as f:
            json.dump(self.cityjson, f, indent=2, separators=(',', ':'))
        
        return output_path
    
    def _compute_bbox(self, layers: dict[str, gpd.GeoDataFrame]) -> list[float]:
        """Compute overall bounding box from all layers."""
        all_bounds = []
        for gdf in layers.values():
            if len(gdf) > 0 and gdf.total_bounds is not None:
                all_bounds.append(gdf.total_bounds)
        
        if not all_bounds:
            return [0, 0, 0, 0, 0, 0]
        
        all_bounds = np.array(all_bounds)
        minx = all_bounds[:, 0].min()
        miny = all_bounds[:, 1].min()
        minz = all_bounds[:, 2].min() if all_bounds.shape[1] > 2 else 0
        maxx = all_bounds[:, 0].max()
        maxy = all_bounds[:, 1].max()
        maxz = all_bounds[:, 3].max() if all_bounds.shape[1] > 3 else 100
        
        return [float(minx), float(miny), float(minz), float(maxx), float(maxy), float(maxz)]


def export_cityjson(
    layers: dict[str, gpd.GeoDataFrame],
    spec: TownSpec,
    seed_state: SeedState,
    output_path: str | Path,
    metadata_extra: Optional[dict] = None,
    precision: int = 3,
    coordinate_system: str = "EPSG:4326",
) -> Path:
    """
    Convenience function to export to CityJSON.
    
    Args:
        layers: Dict of layer_name -> GeoDataFrame
        spec: TownSpec configuration
        seed_state: SeedState for reproducibility
        output_path: Output .json file path
        metadata_extra: Additional metadata
        precision: Decimal precision for coordinates
        coordinate_system: CRS URI (e.g., "EPSG:4326")
        
    Returns:
        Path to written file
    """
    exporter = CityJSONExporter(
        spec=spec,
        seed_state=seed_state,
        precision=precision,
        coordinate_system=coordinate_system,
    )
    return exporter.export(layers, output_path, metadata_extra)