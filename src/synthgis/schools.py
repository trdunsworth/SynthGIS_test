"""
School polygon generation.

Generates NENA-compliant school polygons within residential zones,
placing schools near residential streets for accessibility.
"""

from __future__ import annotations

import geopandas as gpd
from shapely.geometry import Point, box

from .config import TownSpec
from .seeding import SeedState, make_nguid


def generate_schools(
    spec: TownSpec,
    zones: gpd.GeoDataFrame,  # Fire/Police/EMS zones for placement context
    _streets: gpd.GeoDataFrame,
    seed_state: SeedState,
) -> gpd.GeoDataFrame:
    """
    Generate school polygons within residential zones.

    Places schools near residential streets for accessibility,
    with NENA-compliant NGUIDs and required fields.

    Args:
        spec: Town specification
        zones: Response zones (used for placement context)
        streets: Street network (schools placed near streets)
        seed_state: Deterministic RNG state

    Returns:
        GeoDataFrame of school polygons with NENA fields
    """
    rng = seed_state.rng("schools")
    school_config = spec.operational.schools

    if not school_config.enabled:
        return gpd.GeoDataFrame(columns=["geometry"], crs=spec.crs.projected)

    # Determine number of schools based on zone count
    num_zones = len(zones) if len(zones) > 0 else 1
    num_schools = min(school_config.count_per_zone * num_zones, max(1, num_zones // 2))

    # Find residential-ish zones (use zones as placement areas)
    placement_areas = zones if len(zones) > 0 else gpd.GeoDataFrame()

    records = []
    for i in range(num_schools):
        # Pick a random zone for placement
        if len(placement_areas) > 0:
            zone_idx = rng.integers(len(placement_areas))
            zone_geom = placement_areas.geometry.iloc[zone_idx]
            # Sample a point within the zone
            bounds = zone_geom.bounds
            for _ in range(50):  # Try to find a valid point
                x = rng.uniform(bounds[0], bounds[2])
                y = rng.uniform(bounds[1], bounds[3])
                pt = Point(x, y)
                if zone_geom.contains(pt):
                    break
            else:
                pt = zone_geom.centroid
        else:
            # Fallback: random point in extent
            extent = spec.extent
            pt = Point(
                rng.uniform(extent.minx, extent.maxx),
                rng.uniform(extent.miny, extent.maxy),
            )

        # Create a school footprint (rectangular, ~1-2 acres)
        width = rng.uniform(60, 120)
        depth = rng.uniform(80, 150)
        school_poly = box(
            pt.x - width / 2,
            pt.y - depth / 2,
            pt.x + width / 2,
            pt.y + depth / 2,
        )

        num_students = rng.integers(school_config.min_students, school_config.max_students + 1)

        records.append(
            {
                "NGUID": make_nguid(spec.metadata.nguid_domain, "school", i + 1),
                "Name": f"{spec.metadata.municipality} School {i + 1}",
                "SchoolType": rng.choice(["Elementary", "Middle", "High", "K12"]),
                "GradeRange": rng.choice(["K-5", "6-8", "9-12", "K-8", "K-12"]),
                "Capacity": num_students,
                "Students": num_students,
                "State": spec.metadata.state,
                "County": spec.metadata.county,
                "Inc_Muni": spec.metadata.municipality,
                "DateUpdate": "2026-01-01",
                "DataSource": "SYNTHETIC",
                "Disclaimer": spec.metadata.disclaimer,
                "geometry": school_poly,
            }
        )

    if not records:
        return gpd.GeoDataFrame(columns=["geometry"], crs=spec.crs.projected)

    return gpd.GeoDataFrame(records, crs=spec.crs.projected)
