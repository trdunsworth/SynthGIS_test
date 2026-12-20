"""
3D Building generation and extrusion.

Extends 2D footprints to 3D (Z-enabled) geometries for NENA-REQ-003.1 compliance.
Supports flat, gabled, and hipped roofs. Outputs Z-enabled MultiPolygons
compatible with GeoPackage 3D and CityJSON.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Literal, Optional

import numpy as np
from shapely.geometry import Polygon, MultiPolygon, Point, LinearRing
from shapely.ops import transform, unary_union
from shapely import make_valid, set_precision

from ..config import TownSpec
from ..seeding import SeedState


class RoofType(str, Enum):
    """Roof geometry types."""
    FLAT = "flat"
    GABLED = "gabled"
    HIPPED = "hipped"
    MANSARD = "mansard"
    DOME = "dome"


@dataclass(slots=True)
class Building3DConfig:
    """Configuration for 3D building generation."""
    floor_height_m: float = 3.0
    ground_elevation_m: float = 0.0  # Base elevation (can vary by parcel)
    roof_type: RoofType = RoofType.FLAT
    roof_pitch_deg: float = 30.0  # For gabled/hipped
    eaves_overhang_m: float = 0.5
    wall_thickness_m: float = 0.2
    include_interior: bool = False  # Internal walls/floors (for detailed models)


@dataclass(slots=True)
class Building3D:
    """3D building representation."""
    footprint_2d: Polygon
    floors: int
    config: Building3DConfig
    geometry_3d: MultiPolygon  # Z-enabled MultiPolygon
    height_m: float
    volume_m3: float
    roof_area_m2: float
    wall_area_m2: float
    floor_area_m2: float
    centroid_3d: Point  # (x, y, z)


def create_building_3d_config(spec: TownSpec, zone_type: str) -> Building3DConfig:
    """Create 3D config from town spec and zone.

    Honors the ``buildings_3d:`` block of TownSpec when present
    (floor height, roof pitch, eaves, interior slabs, per-zone roofs).
    """
    b3d = getattr(spec, "buildings_3d", None)
    roof_map = getattr(b3d, "roof_type_by_zone", None) or {}
    return Building3DConfig(
        floor_height_m=float(getattr(b3d, "floor_height_m", 3.0)),
        ground_elevation_m=0.0,  # Will be overridden by parcel elevation
        roof_type=_roof_type_for_zone(zone_type, roof_map),
        roof_pitch_deg=float(getattr(b3d, "roof_pitch_deg", 30.0)),
        eaves_overhang_m=float(getattr(b3d, "eaves_overhang_m", 0.5)),
        include_interior=bool(getattr(b3d, "include_interior", False)),
    )


def _roof_type_for_zone(zone_type: str, roof_map: dict | None = None) -> RoofType:
    """Roof type by zone (spec ``buildings_3d.roof_type_by_zone`` wins)."""
    if roof_map and zone_type in roof_map:
        try:
            return RoofType(str(roof_map[zone_type]).lower())
        except ValueError:
            pass
    mapping = {
        "residential": RoofType.GABLED,
        "commercial": RoofType.FLAT,
        "industrial": RoofType.FLAT,
        "civic": RoofType.HIPPED,
    }
    return mapping.get(zone_type, RoofType.FLAT)


def extrude_building_flat(
    footprint: Polygon,
    floors: int,
    config: Building3DConfig,
) -> MultiPolygon:
    """
    Extrude 2D footprint to 3D with flat roof.
    
    Returns Z-enabled MultiPolygon with:
    - Ground floor (bottom)
    - Vertical walls
    - Roof (top)
    """
    if footprint.is_empty or footprint.area < 1:
        return MultiPolygon()

    z_bottom = config.ground_elevation_m
    z_top = z_bottom + floors * config.floor_height_m
    eaves = config.eaves_overhang_m

    # Expand footprint for eaves overhang
    if eaves > 0:
        roof_footprint = footprint.buffer(eaves, join_style=2)  # mitre
    else:
        roof_footprint = footprint

    polygons = []

    # Ground floor (bottom face)
    ground_coords = [(x, y, z_bottom) for x, y in footprint.exterior.coords]
    if len(ground_coords) >= 4:
        polygons.append(Polygon(ground_coords))

    # Roof (top face) - with eaves overhang
    roof_coords = [(x, y, z_top) for x, y in roof_footprint.exterior.coords]
    if len(roof_coords) >= 4:
        polygons.append(Polygon(roof_coords))

    # Vertical walls
    ext_coords = list(footprint.exterior.coords)
    for i in range(len(ext_coords) - 1):
        x1, y1 = ext_coords[i]
        x2, y2 = ext_coords[i + 1]
        
        # Wall quadrilateral
        wall = Polygon([
            (x1, y1, z_bottom),
            (x2, y2, z_bottom),
            (x2, y2, z_top),
            (x1, y1, z_top),
        ])
        polygons.append(wall)

    # Interior floor slabs (optional)
    if config.include_interior and floors > 1:
        for f in range(1, floors):
            z = z_bottom + f * config.floor_height_m
            floor_coords = [(x, y, z) for x, y in footprint.exterior.coords]
            if len(floor_coords) >= 4:
                polygons.append(Polygon(floor_coords))

    return MultiPolygon([make_valid(set_precision(p, 0.01)) for p in polygons if not p.is_empty])


def extrude_building_gabled(
    footprint: Polygon,
    floors: int,
    config: Building3DConfig,
) -> MultiPolygon:
    """
    Extrude with gabled roof (two sloped planes meeting at ridge).
    
    Ridge runs parallel to the shorter axis of the minimum rotated rectangle.
    Creates proper sloped roof faces with correct geometry.
    """
    if footprint.is_empty or footprint.area < 1:
        return MultiPolygon()

    z_bottom = config.ground_elevation_m
    wall_height = floors * config.floor_height_m
    z_wall_top = z_bottom + wall_height
    pitch_rad = np.deg2rad(config.roof_pitch_deg)
    eaves = config.eaves_overhang_m

    # Get minimum rotated rectangle for orientation
    mbr = footprint.minimum_rotated_rectangle
    mbr_coords = list(mbr.exterior.coords)
    
    # Determine ridge direction (parallel to shorter side)
    side1 = Point(mbr_coords[0]).distance(Point(mbr_coords[1]))
    side2 = Point(mbr_coords[1]).distance(Point(mbr_coords[2]))
    
    if side1 < side2:
        # Ridge parallel to side1 (mbr_coords[0] to mbr_coords[1])
        ridge_vector = np.array(mbr_coords[1]) - np.array(mbr_coords[0])
    else:
        ridge_vector = np.array(mbr_coords[2]) - np.array(mbr_coords[1])
    
    ridge_vector = ridge_vector / np.linalg.norm(ridge_vector)
    # Perpendicular vector (slope direction, pointing from ridge to eaves)
    slope_vector = np.array([-ridge_vector[1], ridge_vector[0]])

    # Roof half-width at eaves
    roof_half_width = max(side1, side2) / 2 + eaves
    ridge_height = roof_half_width * np.tan(pitch_rad)
    z_ridge = z_wall_top + ridge_height

    # Expand footprint for eaves overhang
    if eaves > 0:
        roof_footprint = footprint.buffer(eaves, join_style=2)  # mitre
    else:
        roof_footprint = footprint

    polygons = []

    # Ground floor (bottom face)
    ground_coords = [(x, y, z_bottom) for x, y in footprint.exterior.coords]
    if len(ground_coords) >= 4:
        polygons.append(Polygon(ground_coords))

    # Vertical walls (to wall top)
    ext_coords = list(footprint.exterior.coords)
    for i in range(len(ext_coords) - 1):
        x1, y1 = ext_coords[i]
        x2, y2 = ext_coords[i + 1]
        wall = Polygon([
            (x1, y1, z_bottom),
            (x2, y2, z_bottom),
            (x2, y2, z_wall_top),
            (x1, y1, z_wall_top),
        ])
        polygons.append(wall)

    # Gabled roof: create two sloped roof planes
    # Project roof footprint vertices onto slope direction
    slope_dots = []
    roof_coords_list = list(roof_footprint.exterior.coords)
    for x, y in roof_coords_list:
        dot = x * slope_vector[0] + y * slope_vector[1]
        slope_dots.append(dot)
    
    min_slope = min(slope_dots)
    max_slope = max(slope_dots)
    slope_center = (min_slope + max_slope) / 2

    # Create roof faces by triangulating the roof footprint
    # Split roof footprint vertices into two groups by ridge position
    roof_vertices = []
    for i, (x, y) in enumerate(roof_coords_list):
        dot = x * slope_vector[0] + y * slope_vector[1]
        if dot <= slope_center:
            side = -1  # Lower slope
        else:
            side = 1   # Upper slope
        # Z at this point on roof
        if dot <= slope_center:
            z = z_wall_top + (slope_center - dot) * np.tan(pitch_rad)
        else:
            z = z_wall_top + (dot - slope_center) * np.tan(pitch_rad)
        roof_vertices.append((x, y, z, side))

    # Build roof polygons from triangulated roof footprint
    # Use ear clipping or simple fan triangulation for each side
    for side in [-1, 1]:
        side_verts = [(x, y, z) for x, y, z, s in roof_vertices if s == side]
        if len(side_verts) >= 3:
            # Simple fan triangulation from centroid
            cx = sum(v[0] for v in side_verts) / len(side_verts)
            cy = sum(v[1] for v in side_verts) / len(side_verts)
            cz = sum(v[2] for v in side_verts) / len(side_verts)
            for i in range(len(side_verts) - 2):
                v0 = side_verts[0]
                v1 = side_verts[i + 1]
                v2 = side_verts[i + 2]
                # Triangle
                poly = Polygon([v0, v1, v2])
                if not poly.is_empty:
                    polygons.append(poly)

    # Ridge line polygon (cap)
    # Find vertices at ridge
    ridge_verts = [(x, y, z) for x, y, z, s in roof_vertices if abs(s) == 0 or (s == -1 and x * slope_vector[0] + y * slope_vector[1] == slope_center) or (s == 1 and x * slope_vector[0] + y * slope_vector[1] == slope_center)]
    # Actually, ridge vertices are at the center line - create a thin ridge polygon
    if len(ridge_verts) >= 2:
        # Create ridge as a thin polygon along the ridge line
        pass  # Optional decorative ridge

    # Interior floor slabs (optional)
    if config.include_interior and floors > 1:
        for f in range(1, floors):
            z = z_bottom + f * config.floor_height_m
            floor_coords = [(x, y, z) for x, y in footprint.exterior.coords]
            if len(floor_coords) >= 4:
                polygons.append(Polygon(floor_coords))

    return MultiPolygon([make_valid(set_precision(p, 0.01)) for p in polygons if not p.is_empty])


def extrude_building_hipped(
    footprint: Polygon,
    floors: int,
    config: Building3DConfig,
) -> MultiPolygon:
    """
    Extrude with hipped roof (four sloped planes meeting at a ridge/peak).
    
    All four sides slope upward to a central ridge or peak.
    For rectangular buildings: ridge with four triangles.
    For complex shapes: triangulated roof surface.
    """
    if footprint.is_empty or footprint.area < 1:
        return MultiPolygon()

    z_bottom = config.ground_elevation_m
    wall_height = floors * config.floor_height_m
    z_wall_top = z_bottom + wall_height
    pitch_rad = np.deg2rad(config.roof_pitch_deg)
    eaves = config.eaves_overhang_m

    # Expand footprint for eaves overhang
    if eaves > 0:
        roof_footprint = footprint.buffer(eaves, join_style=2)  # mitre
    else:
        roof_footprint = footprint

    polygons = []

    # Ground floor (bottom face)
    ground_coords = [(x, y, z_bottom) for x, y in footprint.exterior.coords]
    if len(ground_coords) >= 4:
        polygons.append(Polygon(ground_coords))

    # Vertical walls (to wall top)
    ext_coords = list(footprint.exterior.coords)
    for i in range(len(ext_coords) - 1):
        x1, y1 = ext_coords[i]
        x2, y2 = ext_coords[i + 1]
        wall = Polygon([
            (x1, y1, z_bottom),
            (x2, y2, z_bottom),
            (x2, y2, z_wall_top),
            (x1, y1, z_wall_top),
        ])
        polygons.append(wall)

    # Get minimum rotated rectangle for orientation
    mbr = roof_footprint.minimum_rotated_rectangle
    mbr_coords = list(mbr.exterior.coords)
    
    # Determine primary axes
    side1 = Point(mbr_coords[0]).distance(Point(mbr_coords[1]))
    side2 = Point(mbr_coords[1]).distance(Point(mbr_coords[2]))
    
    # For hipped roof, we need the center point and slope from all edges to center
    # Calculate ridge height based on shorter half-width
    roof_half_width = min(side1, side2) / 2 + eaves
    ridge_height = roof_half_width * np.tan(pitch_rad)
    z_peak = z_wall_top + ridge_height

    # Get roof footprint vertices
    roof_coords_list = list(roof_footprint.exterior.coords)
    
    # Calculate centroid of roof footprint
    centroid = roof_footprint.centroid
    cx, cy = centroid.x, centroid.y

    # Create hipped roof faces by triangulating from centroid to each roof edge
    # Each roof face is a triangle from an eave edge to the peak
    for i in range(len(roof_coords_list) - 1):
        x1, y1 = roof_coords_list[i]
        x2, y2 = roof_coords_list[i + 1]
        
        # Distance from edge midpoint to centroid
        mid_x = (x1 + x2) / 2
        mid_y = (y1 + y2) / 2
        dist_to_center = np.hypot(mid_x - cx, mid_y - cy)
        
        # Z at eave edge (wall top)
        z_eave = z_wall_top
        # Z at peak
        z_peak_val = z_peak

        # Create two triangles for this roof face (split by midpoint to peak)
        # Triangle 1: edge start -> edge end -> peak
        tri1 = Polygon([
            (x1, y1, z_eave),
            (x2, y2, z_eave),
            (cx, cy, z_peak_val),
        ])
        if not tri1.is_empty:
            polygons.append(tri1)

    # Interior floor slabs (optional)
    if config.include_interior and floors > 1:
        for f in range(1, floors):
            z = z_bottom + f * config.floor_height_m
            floor_coords = [(x, y, z) for x, y in footprint.exterior.coords]
            if len(floor_coords) >= 4:
                polygons.append(Polygon(floor_coords))

    return MultiPolygon([make_valid(set_precision(p, 0.01)) for p in polygons if not p.is_empty])


def extrude_building(
    footprint: Polygon,
    floors: int,
    config: Building3DConfig,
) -> Building3D:
    """
    Main entry point: extrude 2D footprint to 3D building.
    
    Returns Building3D with geometry and computed metrics.
    """
    if config.roof_type == RoofType.GABLED:
        geometry_3d = extrude_building_gabled(footprint, floors, config)
    elif config.roof_type == RoofType.HIPPED:
        geometry_3d = extrude_building_hipped(footprint, floors, config)
    else:
        geometry_3d = extrude_building_flat(footprint, floors, config)

    # Compute metrics
    z_bottom = config.ground_elevation_m
    z_top = z_bottom + floors * config.floor_height_m
    if config.roof_type == RoofType.GABLED:
        pitch_rad = np.deg2rad(config.roof_pitch_deg)
        mbr = footprint.minimum_rotated_rectangle
        mbr_coords = list(mbr.exterior.coords)
        side1 = Point(mbr_coords[0]).distance(Point(mbr_coords[1]))
        side2 = Point(mbr_coords[1]).distance(Point(mbr_coords[2]))
        roof_width = max(side1, side2) / 2 + config.eaves_overhang_m
        z_top = max(z_top, z_bottom + floors * config.floor_height_m + roof_width * np.tan(pitch_rad))

    height_m = z_top - z_bottom
    
    # Volume (approximate: footprint area * wall height + roof volume)
    wall_volume = footprint.area * (floors * config.floor_height_m)
    roof_volume = footprint.area * (height_m - floors * config.floor_height_m) / 3  # Rough pyramid
    volume_m3 = wall_volume + roof_volume

    # Surface areas
    wall_area = footprint.length * height_m
    roof_area = footprint.area * 1.1  # Approximate with overhang
    floor_area = footprint.area * floors

    # 3D centroid
    centroid_2d = footprint.centroid
    centroid_3d = Point(centroid_2d.x, centroid_2d.y, z_bottom + height_m / 2)

    return Building3D(
        footprint_2d=footprint,
        floors=floors,
        config=config,
        geometry_3d=geometry_3d,
        height_m=height_m,
        volume_m3=volume_m3,
        roof_area_m2=roof_area,
        wall_area_m2=wall_area,
        floor_area_m2=floor_area,
        centroid_3d=centroid_3d,
    )


def generate_buildings_3d(
    buildings_2d: "gpd.GeoDataFrame",
    spec: TownSpec,
    seed_state: SeedState,
) -> "gpd.GeoDataFrame":
    """
    Convert 2D buildings to 3D.
    
    Adds Z-enabled geometry and 3D metrics to GeoDataFrame.
    """
    import geopandas as gpd
    
    rng = seed_state.rng("buildings.3d")
    records = []

    for _, bldg in buildings_2d.iterrows():
        footprint = bldg.geometry
        if footprint.is_empty:
            continue

        floors = bldg.get("floors", 1)
        zone_type = bldg.get("zone_type", "residential")
        
        # Create 3D config
        config = create_building_3d_config(spec, zone_type)
        
        # Add some randomness
        config.floor_height_m += rng.uniform(-0.2, 0.2)
        # Mixed-use: taller retail ground floor(s) than residential above
        # (extrusion uses one average floor height, preserving total height).
        if str(bldg.get("building_type", "")).lower() == "mixed_use" or bool(bldg.get("mixed_use")):
            comm = int(bldg.get("commercial_floors") or 1)
            res = int(bldg.get("residential_floors") or 0)
            if comm > 0 and res > 0:
                config.floor_height_m = (comm * 4.5 + res * config.floor_height_m) / (comm + res)
        config.ground_elevation_m = bldg.get("ground_elevation", 0.0)
        
        # Random roof type variation (index-based: rng.choice over enum
        # members returns numpy str_ scalars without .value)
        if rng.random() < 0.1:
            config.roof_type = RoofType(list(RoofType)[int(rng.integers(len(RoofType)))].value)

        bldg_3d = extrude_building(footprint, floors, config)

        # Build record with all 2D attributes + 3D
        record = bldg.to_dict()
        record.update({
            "geometry": bldg_3d.geometry_3d,  # Z-enabled MultiPolygon
            "height_m": bldg_3d.height_m,
            "volume_m3": bldg_3d.volume_m3,
            "roof_area_m2": bldg_3d.roof_area_m2,
            "wall_area_m2": bldg_3d.wall_area_m2,
            "floor_area_m2": bldg_3d.floor_area_m2,
            "centroid_z": bldg_3d.centroid_3d.z,
            "roof_type": config.roof_type.value if hasattr(config.roof_type, "value") else str(config.roof_type),
            "floor_height_m": config.floor_height_m,
            "ground_elevation_m": config.ground_elevation_m,
        })
        records.append(record)

    if not records:
        return gpd.GeoDataFrame(columns=["geometry"], crs=buildings_2d.crs)

    # Create GeoDataFrame with 3D CRS (same XY, Z in same units)
    gdf = gpd.GeoDataFrame(records, crs=buildings_2d.crs)
    return gdf


def add_ground_elevation_to_parcels(
    parcels: "gpd.GeoDataFrame",
    dem_raster: Optional[str] = None,
    seed_state: Optional[SeedState] = None,
) -> "gpd.GeoDataFrame":
    """
    Add ground elevation to parcels.
    
    If DEM raster provided, sample it. Otherwise generate synthetic terrain.
    """
    import geopandas as gpd
    import numpy as np
    
    if dem_raster:
        # Sample from DEM (requires rasterio)
        try:
            import rasterio
            from rasterio.warp import transform
            with rasterio.open(dem_raster) as src:
                elevations = []
                for geom in parcels.geometry:
                    centroid = geom.centroid
                    row, col = src.index(centroid.x, centroid.y)
                    elevations.append(src.read(1)[row, col])
                parcels = parcels.copy()
                parcels["ground_elevation"] = elevations
        except ImportError:
            pass
    
    # Synthetic terrain if no DEM
    if "ground_elevation" not in parcels.columns:
        rng = seed_state.rng("terrain") if seed_state else np.random.default_rng()
        # Simple rolling hills
        elevations = []
        for geom in parcels.geometry:
            centroid = geom.centroid
            # Perlin noise would be better, but simple sine waves work
            x_norm = (centroid.x - parcels.total_bounds[0]) / (parcels.total_bounds[2] - parcels.total_bounds[0])
            y_norm = (centroid.y - parcels.total_bounds[1]) / (parcels.total_bounds[3] - parcels.total_bounds[1])
            elev = 10 * np.sin(x_norm * 4 * np.pi) * np.cos(y_norm * 3 * np.pi)
            elev += rng.normal(0, 2)  # Small random variation
            elevations.append(elev)
        parcels = parcels.copy()
        parcels["ground_elevation"] = elevations
    
    return parcels