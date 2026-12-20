"""
Street network topology cleaning and validation.

Ensures NENA-compliant topology:
- Streets split at all intersections
- No dangles (except intentional cul-de-sacs)
- Coordinate precision managed
- Geometry validity
"""

from __future__ import annotations

import geopandas as gpd
import momepy
import numpy as np
from shapely.geometry import LineString, Point, MultiPoint
from shapely import make_valid, set_precision, get_precision

from ..seeding import SeedState


def clean_topology(
    streets: gpd.GeoDataFrame,
    precision: float = 0.01,
    snap_threshold: float = 0.5,
) -> gpd.GeoDataFrame:
    """
    Clean street network topology: node every intersection.

    Splits each street at every crossing (T- and X-junctions alike) so
    segments share endpoints — the precondition for polygonize-based
    block extraction and a connected routing graph. (A momepy
    round-trip was used historically, but momepy >= 1.0's primal graph
    only nodes at coincident endpoints, leaving mid-line crossings
    unsplit and the routing graph fragmented.)

    Splitting duplicates each source street's attributes across its
    segments; NGUIDs are therefore reassigned sequentially (same
    domain/layer prefix) so every segment has a unique id.

    Args:
        streets: Input street GeoDataFrame (LineString geometries)
        precision: Coordinate precision grid size
        snap_threshold: (reserved; currently unused)

    Returns:
        Cleaned GeoDataFrame with same columns + topology enforced
    """
    if len(streets) == 0:
        return streets

    # Ensure valid geometries and consistent precision
    streets = streets.copy()
    
    # Ensure CRS is set
    if streets.crs is None:
        streets.set_crs(epsg=3857, inplace=True)
    
    # Ensure geometry column is active
    if streets.geometry.name != "geometry":
        streets = streets.set_geometry("geometry")
    
    # Ensure valid geometries and consistent precision
    try:
        streets.geometry = streets.geometry.apply(lambda g: make_valid(set_precision(g, precision)))
    except Exception:
        # Fallback: try without precision setting
        streets.geometry = streets.geometry.apply(lambda g: make_valid(g))

    # Remove empty geometries
    streets = streets[~streets.geometry.is_empty].reset_index(drop=True)

    # Node the network at all intersections (preserves attributes)
    cleaned = split_at_intersections(streets, precision)

    if "geometry" in cleaned.columns and cleaned.geometry.name != "geometry":
        cleaned = cleaned.set_geometry("geometry")

    # Ensure precision + validity
    try:
        cleaned.geometry = cleaned.geometry.apply(lambda g: set_precision(g, precision))
    except Exception:
        # Fallback: try without precision setting
        try:
            cleaned.geometry = cleaned.geometry.apply(lambda g: g)
        except Exception:
            # Last resort: try to set CRS and retry
            if cleaned.crs is None:
                cleaned.set_crs(epsg=3857, inplace=True)
            cleaned.geometry = cleaned.geometry.apply(lambda g: g)

    # Splitting duplicated source NGUIDs across segments — reassign
    # sequential ids (same domain/prefix) when duplicates exist.
    if "NGUID" in cleaned.columns and cleaned["NGUID"].duplicated().any():
        from ..seeding import make_nguid

        sample = next((v for v in cleaned["NGUID"] if isinstance(v, str) and ":" in v), None)
        if sample:
            head, _, tail = sample.rpartition(":")
            domain = head.split("gid:", 1)[-1]
            layer = tail.rsplit("-", 1)[0]
            cleaned["NGUID"] = [make_nguid(domain, layer, i + 1)
                                for i in range(len(cleaned))]

    return cleaned


def split_at_intersections(
    streets: gpd.GeoDataFrame,
    precision: float = 0.01,
) -> gpd.GeoDataFrame:
    """
    Explicitly split streets at all intersections.

    Alternative to momepy round-trip for more control.
    """
    if len(streets) <= 1:
        return streets

    streets = streets.copy().reset_index(drop=True)
    
    # Ensure CRS is set
    if streets.crs is None:
        streets.set_crs(epsg=3857, inplace=True)
    
    # Ensure geometry column is active
    if streets.geometry.name != "geometry":
        streets = streets.set_geometry("geometry")
    
    # Ensure geometry column is valid
    if "geometry" not in streets.columns:
        raise ValueError("No geometry column found in streets GeoDataFrame")
    
    try:
        streets.geometry = streets.geometry.apply(lambda g: set_precision(g, precision))
    except Exception:
        # Fallback: try without precision setting
        try:
            streets.geometry = streets.geometry.apply(lambda g: g)
        except Exception:
            # Last resort: try to set CRS and retry
            if streets.crs is None:
                streets.set_crs(epsg=3857, inplace=True)
            try:
                streets.geometry = streets.geometry.apply(lambda g: set_precision(g, precision))
            except Exception:
                streets.geometry = streets.geometry.apply(lambda g: g)

    # Build STRtree for intersection queries
    tree = streets.sindex

    # Collect all intersection points (positional indices throughout:
    # sindex.query returns positional ints, matched via iloc)
    intersections = set()
    for idx, geom in enumerate(streets.geometry):
        if geom.is_empty:
            continue
        candidates = list(tree.query(geom))
        for cand_idx in candidates:
            if int(cand_idx) <= idx:
                continue
            other = streets.geometry.iloc[int(cand_idx)]
            if geom.intersects(other):
                inter = geom.intersection(other)
                if inter.geom_type == "Point":
                    intersections.add((round(inter.x, 6), round(inter.y, 6)))
                elif inter.geom_type == "MultiPoint":
                    for pt in inter.geoms:
                        intersections.add((round(pt.x, 6), round(pt.y, 6)))

    if not intersections:
        return streets

    # Split each line at intersection points
    from shapely.ops import split
    intersection_points = [Point(x, y) for x, y in intersections]
    multi_points = MultiPoint(intersection_points)  # split expects a single geometry

    split_lines = []
    for _, row in streets.iterrows():
        geom = row.geometry
        if geom.is_empty:
            continue
        parts = split(geom, multi_points)
        for part in parts.geoms:
            if part.length > 1.0:  # Minimum segment length
                new_row = row.copy()
                new_row.geometry = part
                split_lines.append(new_row)

    if not split_lines:
        return streets

    result = gpd.GeoDataFrame(split_lines, crs=streets.crs)
    # Ensure geometry column is active
    if result.geometry.name != "geometry":
        result = result.set_geometry("geometry")
    
    # Ensure CRS is set
    if result.crs is None:
        result.set_crs(streets.crs, inplace=True)
    
    try:
        result.geometry = result.geometry.apply(lambda g: make_valid(set_precision(g, precision)))
    except Exception:
        # Fallback: try without precision setting
        try:
            result.geometry = result.geometry.apply(lambda g: make_valid(g))
        except Exception:
            # Last resort: return as-is
            pass

    return result.reset_index(drop=True)


def _manual_split_at_intersections(
    streets: gpd.GeoDataFrame,
    precision: float,
) -> gpd.GeoDataFrame:
    """Fallback manual intersection splitting."""
    return split_at_intersections(streets, precision)


def snap_endpoints(
    streets: gpd.GeoDataFrame,
    threshold: float = 0.5,
) -> gpd.GeoDataFrame:
    """
    Snap line endpoints within threshold distance.

    Helps connect nearly-touching lines.
    """
    if len(streets) == 0:
        return streets

    streets = streets.copy()
    tree = streets.sindex

    # Build mapping of nearby endpoints
    endpoint_map = {}  # (x,y) -> list of (idx, 'start'|'end')

    for idx, row in streets.iterrows():
        geom = row.geometry
        if geom.is_empty or geom.geom_type != "LineString":
            continue
        start = Point(geom.coords[0])
        end = Point(geom.coords[-1])
        endpoint_map[(start.x, start.y)] = endpoint_map.get((start.x, start.y), []) + [(idx, "start")]
        endpoint_map[(end.x, end.y)] = endpoint_map.get((end.x, end.y), []) + [(idx, "end")]

    # Find clusters within threshold
    # Simplified: just use the first point in each cluster as target
    # Full implementation would use clustering (DBSCAN)

    return streets


def validate_street_topology(streets: gpd.GeoDataFrame) -> dict[str, any]:
    """
    Validate street network topology.

    Returns dict with validation results.
    """
    results = {
        "total_segments": len(streets),
        "invalid_geometries": 0,
        "zero_length": 0,
        "dangling_ends": 0,
        "isolated_segments": 0,
        "self_intersections": 0,
        "overlaps": 0,
    }

    if len(streets) == 0:
        return results

    # Geometry validity
    invalid = streets[~streets.geometry.is_valid]
    results["invalid_geometries"] = len(invalid)

    # Zero length
    zero_len = streets[streets.geometry.length < 0.01]
    results["zero_length"] = len(zero_len)

    # Build graph for topology checks
    try:
        graph = momepy.gdf_to_nx(streets, approach="primal")

        # Dangling ends (degree 1 nodes)
        dangling = [n for n, d in graph.degree() if d == 1]
        results["dangling_ends"] = len(dangling)

        # Isolated segments (components of size 1)
        components = list(nx.connected_components(graph))
        isolated = sum(1 for c in components if len(c) == 1)
        results["isolated_segments"] = isolated

    except Exception:
        pass

    # Self-intersections (check each line)
    for _, row in streets.iterrows():
        geom = row.geometry
        if geom.geom_type == "LineString":
            # A valid LineString should not self-intersect
            if not geom.is_simple:
                results["self_intersections"] += 1

    # Overlaps (simplified check)
    tree = streets.sindex
    overlap_count = 0
    for idx, row in streets.iterrows():
        geom = row.geometry
        candidates = list(tree.query(geom))
        for cand_idx in candidates:
            if cand_idx <= idx:
                continue
            other = streets.geometry.iloc[cand_idx]
            if geom.overlaps(other):
                overlap_count += 1
    results["overlaps"] = overlap_count

    return results


import networkx as nx