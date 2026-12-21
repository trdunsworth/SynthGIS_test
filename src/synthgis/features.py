"""
Named features: university, industrial park, corporate campus, etc.

A feature occupies a contiguous cluster of whole street blocks (so no
streets run through it and no normal per-parcel buildings spawn there).
Its buildings are placed on a jittered grid inside the cluster's
footprint, clipped to the site.

Profiles per kind define the default zone, building-type pool, floor
choices, footprint sizes, spacing and default site size. Everything is
overridable from the spec minimally via

    features:
      - type: university
        name: "State University"
        area_sqm: 400000
        building_count: 18
        floors: [2, 3, 4]
        students: 12000
      - type: industrial_park
        area_sqm: 600000
        building_count: 24
      - type: corporate_campus
        employees: 5000
"""

from __future__ import annotations

from dataclasses import dataclass, field

import geopandas as gpd
import numpy as np
from shapely import make_valid, set_precision
from shapely.geometry import box
from shapely.ops import unary_union

from .config import TownSpec
from .seeding import SeedState


@dataclass
class FeatureProfile:
    """Configuration template for a named feature (university, industrial park, etc.).

    Attributes:
        zone_type: Zoning type applied to the feature's blocks.
        building_types: List of (building_type, weight) pairs for random selection.
        default_buildings: Default number of buildings if not overridden.
        default_area_per_building_sqm: Default floor area per building.
        footprint_sqm: (min, max) footprint area range in square metres.
        building_spacing_m: Center-to-center grid pitch for building placement.
        floors: Default floor count choices.
        site_name_suffix: Suffix appended to generated site names.
        anchor_types: Building types guaranteed to appear (first buildings placed).
    """

    zone_type: str
    building_types: list  # (type, weight) pairs
    default_buildings: int
    default_area_per_building_sqm: float
    footprint_sqm: tuple[float, float]
    building_spacing_m: float  # center-to-center grid pitch
    floors: list  # default floor choices
    site_name_suffix: str
    anchor_types: tuple = ()  # types guaranteed present (first buildings)


FEATURE_PROFILES: dict[str, FeatureProfile] = {
    "university": FeatureProfile(
        zone_type="civic",
        building_types=[
            ("university_classroom", 4),
            ("university_lab", 2),
            ("university_dormitory", 2),
            ("university_admin", 1),
            ("lecture_hall", 1),
            ("library", 1),
        ],
        default_buildings=16,
        default_area_per_building_sqm=25_000,
        footprint_sqm=(800, 2_500),
        building_spacing_m=90,
        floors=[2, 3, 4],
        site_name_suffix="University",
    ),
    "industrial_park": FeatureProfile(
        zone_type="industrial",
        building_types=[
            ("warehouse", 4),
            ("distribution_center", 2),
            ("factory", 2),
            ("light_industrial", 2),
            ("storage", 1),
        ],
        default_buildings=20,
        default_area_per_building_sqm=30_000,
        footprint_sqm=(2_000, 8_000),
        building_spacing_m=160,
        floors=[1, 2],
        site_name_suffix="Industrial Park",
    ),
    "corporate_campus": FeatureProfile(
        zone_type="commercial",
        building_types=[
            ("corporate_hq", 2),
            ("office_tower", 3),
            ("research_lab", 2),
            ("conference_center", 1),
            ("data_center", 1),
        ],
        default_buildings=10,
        default_area_per_building_sqm=20_000,
        footprint_sqm=(1_500, 5_000),
        building_spacing_m=120,
        floors=[3, 4, 6, 8],
        site_name_suffix="Corporate Campus",
    ),
    "business_park": FeatureProfile(
        zone_type="commercial",
        building_types=[
            ("office", 4),
            ("light_industrial", 2),
            ("warehouse", 2),
            ("flex_space", 2),
        ],
        default_buildings=16,
        default_area_per_building_sqm=18_000,
        footprint_sqm=(800, 3_000),
        building_spacing_m=130,
        floors=[1, 2, 3],
        site_name_suffix="Business Park",
    ),
    "research_park": FeatureProfile(
        zone_type="industrial",
        building_types=[
            ("research_lab", 4),
            ("office", 2),
            ("university_lab", 2),
            ("data_center", 1),
            ("cleanroom", 1),
        ],
        default_buildings=12,
        default_area_per_building_sqm=25_000,
        footprint_sqm=(1_200, 4_000),
        building_spacing_m=140,
        floors=[1, 2, 3],
        site_name_suffix="Research Park",
    ),
    "hospital_campus": FeatureProfile(
        zone_type="civic",
        building_types=[
            ("hospital", 3),
            ("medical_office", 2),
            ("hospital_parking_garage", 1),
            ("clinic", 2),
        ],
        default_buildings=6,
        default_area_per_building_sqm=15_000,
        footprint_sqm=(1_500, 6_000),
        building_spacing_m=110,
        floors=[2, 3, 5],
        site_name_suffix="Hospital Campus",
    ),
    "county_seat": FeatureProfile(
        zone_type="civic",
        building_types=[
            ("courthouse", 3),
            ("county_administration", 3),
            ("sheriff_office", 2),
            ("county_jail", 1),
            ("emergency_operations_center", 1),
            ("clerk_recorder", 1),
            ("motor_vehicle_office", 1),
            ("library", 1),
            ("public_works_office", 1),
            ("records_archive", 1),
            ("parking_garage", 1),
            ("health_department", 1),
            ("social_services_office", 1),
        ],
        default_buildings=9,
        default_area_per_building_sqm=20_000,
        footprint_sqm=(1_200, 6_000),
        building_spacing_m=120,
        floors=[1, 2, 3],
        site_name_suffix="County Seat",
        # The defining county buildings always appear in a county seat.
        anchor_types=("courthouse", "county_administration", "sheriff_office"),
    ),
    "civic_center": FeatureProfile(
        zone_type="civic",
        building_types=[
            ("city_hall", 3),
            ("police_headquarters", 2),
            ("municipal_court", 1),
            ("fire_administration", 1),
            ("library", 1),
            ("community_center", 2),
            ("emergency_operations_center", 1),
            ("parking_garage", 1),
        ],
        default_buildings=7,
        default_area_per_building_sqm=18_000,
        footprint_sqm=(1_000, 4_000),
        building_spacing_m=110,
        floors=[1, 2, 3],
        site_name_suffix="Civic Center",
        anchor_types=("city_hall", "police_headquarters"),
    ),
    "shopping_center": FeatureProfile(
        zone_type="commercial",
        building_types=[
            ("department_store", 2),
            ("anchor_store", 2),
            ("retail", 5),
            ("restaurant", 2),
            ("cinema", 1),
        ],
        default_buildings=12,
        default_area_per_building_sqm=12_000,
        footprint_sqm=(600, 4_000),
        building_spacing_m=100,
        floors=[1, 2],
        site_name_suffix="Shopping Center",
    ),
}


@dataclass
class FeatureResult:
    """Buildings + site parcels + consumed block positions."""

    buildings: gpd.GeoDataFrame
    sites: gpd.GeoDataFrame  # site polygons (one row per instance)
    used_block_positions: set = field(default_factory=set)


def _profile_for(kind: str) -> FeatureProfile:
    """Look up a feature profile by kind name.

    Args:
        kind: Feature type name (e.g. ``university``, ``industrial_park``).

    Returns:
        The matching FeatureProfile.

    Raises:
        KeyError: If ``kind`` is not in FEATURE_PROFILES.
    """
    return FEATURE_PROFILES[kind]


def _weighted_type(rng: np.random.Generator, profile: FeatureProfile) -> str:
    """Select a building type from the profile weighted by its type weights.

    Args:
        rng: Random number generator.
        profile: FeatureProfile containing building_types weights.

    Returns:
        A building type string.
    """
    types = [t for t, _ in profile.building_types]
    probs = np.array([w for _, w in profile.building_types], dtype=float)
    probs = probs / probs.sum()
    return str(rng.choice(types, p=probs))


def _grow_cluster(
    blocks: gpd.GeoDataFrame,
    start: int,
    area_target: float,
    _rng: np.random.Generator,
    used: set[int],
) -> list[int]:
    """Grow a contiguous-ish cluster around ``start`` to ~area_target."""
    centroids = blocks.geometry.centroid
    cluster = [start]
    total = blocks.geometry.iloc[start].area
    _cx, _cy = centroids.iloc[start].x, centroids.iloc[start].y
    # Candidate order: nearest unused block centroids to the seed block.
    dists = [
        (float(centroids.iloc[i].distance(centroids.iloc[start])), i)
        for i in range(len(blocks))
        if i != start and i not in used
    ]
    dists.sort()
    for _dist, i in dists:
        if total >= area_target:
            break
        cluster.append(i)
        total += blocks.geometry.iloc[i].area
    return cluster


def _grid_points(
    polygon, spacing: float, rng: np.random.Generator, max_points: int
) -> list[tuple[float, float]]:
    """Jittered grid points inside a polygon (densified if needed)."""
    minx, miny, maxx, maxy = polygon.bounds
    for attempt in range(6):
        pitch = spacing * (0.75**attempt) if attempt else spacing
        xs = np.arange(minx + pitch / 2, maxx, pitch)
        ys = np.arange(miny + pitch / 2, maxy, pitch)
        pts = []
        for x in xs:
            for y in ys:
                jx = x + rng.uniform(-pitch * 0.15, pitch * 0.15)
                jy = y + rng.uniform(-pitch * 0.15, pitch * 0.15)
                from shapely.geometry import Point

                if polygon.contains(Point(jx, jy)):
                    pts.append((jx, jy))
        if len(pts) >= max_points or pitch < 15:
            rng.shuffle(pts)
            return pts[:max_points]
    return pts[:max_points]


def generate_features(
    spec: TownSpec,
    seed_state: SeedState,
    blocks: gpd.GeoDataFrame,
) -> FeatureResult:
    """Generate all enabled features from ``spec.features``.

    Args:
        spec: Town specification (features list + extent + CRS).
        seed_state: Deterministic seed state.
        blocks: Street blocks (positional index = identity; must carry
            a stable order — callers pass the zoned blocks frame).

    Returns:
        FeatureResult with buildings (footprint-compatible columns),
        site parcels (one per instance, for the Parcel layer) and the
        positional indices of consumed blocks, so the caller can
        exclude them from normal zoning/subdivision/buildings.
    """
    rng = seed_state.rng("features.generate")
    empty_buildings = gpd.GeoDataFrame(
        columns=[
            "geometry",
            "building_id",
            "parcel_id",
            "zone_type",
            "floors",
            "building_type",
            "mixed_use",
            "residential_floors",
            "commercial_floors",
            "feature_type",
            "feature_name",
            "SiteName",
            "feature_daytime",
        ],
        crs=blocks.crs if blocks is not None and len(blocks) else spec.crs.projected,
    )
    empty_sites = gpd.GeoDataFrame(
        columns=["geometry", "parcel_id", "zone_type", "feature_type", "feature_name", "block_id"],
        crs=empty_buildings.crs,
    )

    configured = [f for f in (getattr(spec, "features", None) or []) if f.enabled]
    if not configured or blocks is None or len(blocks) == 0:
        return FeatureResult(empty_buildings, empty_sites, set())

    building_rows: list[dict] = []
    site_rows: list[dict] = []
    used: set[int] = set()
    next_parcel_id = 900_000_000  # feature sites sit outside parcel numbering

    for feat in configured:
        kind = feat.type.value if hasattr(feat.type, "value") else str(feat.type)
        profile = _profile_for(kind)
        for instance in range(int(feat.count)):
            n_buildings = int(feat.building_count or profile.default_buildings)
            area_target = float(
                feat.area_sqm or n_buildings * profile.default_area_per_building_sqm
            )
            name = feat.name or f"{spec.metadata.municipality} {profile.site_name_suffix}"
            if int(feat.count) > 1:
                name = f"{name} {instance + 1}"

            available = [i for i in range(len(blocks)) if i not in used]
            if not available:
                break
            start = int(rng.choice(available))
            cluster = _grow_cluster(blocks, start, area_target, rng, used)
            used.update(cluster)
            site_geom = unary_union([blocks.geometry.iloc[i] for i in cluster])
            site_geom = make_valid(set_precision(site_geom, 0.01))

            floors_choices = list(feat.floors or profile.floors)
            points = _grid_points(site_geom, profile.building_spacing_m, rng, n_buildings)

            # Daytime occupancy: explicit students/employees spread over
            # the non-dormitory buildings (dorms house the students).
            list(points)  # all get a share if no types known yet

            parcel_id = next_parcel_id
            next_parcel_id += 1
            site_rows.append(
                {
                    "geometry": site_geom,
                    "parcel_id": parcel_id,
                    "zone_type": profile.zone_type,
                    "feature_type": kind,
                    "feature_name": name,
                    "block_id": -1,
                }
            )

            for k, (x, y) in enumerate(points):
                # Anchor types (e.g. courthouse in a county seat) are
                # guaranteed: the first buildings take them in order.
                if k < len(profile.anchor_types):
                    btype = profile.anchor_types[k]
                else:
                    btype = _weighted_type(rng, profile)
                if btype in ("university_dormitory", "dormitory", "student_housing"):
                    floors = int(rng.choice([max(floors_choices), max(floors_choices), 4, 5]))
                else:
                    floors = int(rng.choice(floors_choices))
                target_area = float(rng.uniform(*profile.footprint_sqm))
                side = np.sqrt(target_area) * rng.uniform(0.85, 1.15)
                depth = target_area / side
                footprint = box(x - side / 2, y - depth / 2, x + side / 2, y + depth / 2)
                footprint = footprint.intersection(site_geom.buffer(-2))
                if footprint.is_empty or footprint.area < 20:
                    footprint = box(x - side / 2, y - depth / 2, x + side / 2, y + depth / 2)
                    footprint = footprint.intersection(site_geom)
                if footprint.is_empty or footprint.area < 10:
                    continue
                if footprint.geom_type == "MultiPolygon":
                    footprint = max(footprint.geoms, key=lambda g: g.area)
                footprint = make_valid(set_precision(footprint, 0.01))

                is_dorm = btype in ("university_dormitory", "dormitory", "student_housing")
                building_rows.append(
                    {
                        "geometry": footprint,
                        "building_id": k,
                        "parcel_id": parcel_id,
                        "zone_type": profile.zone_type,
                        "floors": floors,
                        "building_type": btype,
                        "mixed_use": False,
                        "residential_floors": floors if is_dorm else 0,
                        "commercial_floors": floors
                        if profile.zone_type == "commercial" and not is_dorm
                        else 0,
                        "feature_type": kind,
                        "feature_name": name,
                        "SiteName": name,
                        # filled below once all buildings of the site exist
                        "feature_daytime": 0.0,
                        "_is_dorm": is_dorm,
                    }
                )

    if not building_rows:
        return FeatureResult(empty_buildings, empty_sites, used)

    buildings = gpd.GeoDataFrame(building_rows, crs=blocks.crs)

    # Spread explicit students/employees over non-dormitory buildings,
    # weighted by floor area, so demographics sees the daytime load.
    feat_cfg = {f.name: f for f in configured}
    if "feature_daytime" in buildings.columns:
        for site_name, group in buildings.groupby("feature_name"):
            cfg_name = next((n for n in feat_cfg if n and group["feature_name"].iloc[0] == n), None)
            cfg = feat_cfg.get(cfg_name) if cfg_name else None
            if cfg is None:
                # Match by feature_type when names were generated
                ftype = group["feature_type"].iloc[0]
                cfg = next(
                    (
                        f
                        for f in configured
                        if (f.type.value if hasattr(f.type, "value") else str(f.type)) == ftype
                        and (f.name is None or f.name == site_name)
                    ),
                    None,
                )
            total = (
                cfg.students if cfg and cfg.students is not None else cfg.employees if cfg else None
            )
            if not total:
                continue
            pool = group[~group["_is_dorm"]] if "_is_dorm" in group else group
            if len(pool) == 0:
                pool = group
            weights = pool.geometry.area * pool["floors"]
            if weights.sum() <= 0:
                continue
            for idx, w in zip(pool.index, weights, strict=False):
                buildings.at[idx, "feature_daytime"] = (
                    float(total) * float(w) / float(weights.sum())
                )

    buildings = buildings.drop(columns=["_is_dorm"], errors="ignore")
    buildings["building_area"] = buildings.geometry.area
    buildings["building_perimeter"] = buildings.geometry.length

    sites = gpd.GeoDataFrame(site_rows, crs=blocks.crs)
    return FeatureResult(buildings.reset_index(drop=True), sites, used)


def generate_feature_buildings(
    spec: TownSpec,
    seed_state: SeedState,
    blocks: gpd.GeoDataFrame,
) -> FeatureResult:
    """Convenience wrapper (see :func:`generate_features`)."""
    return generate_features(spec, seed_state, blocks)
