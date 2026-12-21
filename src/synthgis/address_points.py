"""
SiteStructureAddressPoint generation.

Creates NENA/CLDXF-compliant address points by combining:
- Street address ranges (from streets)
- Building footprints (from parcels)
- Sub-addresses (from buildings)
- Placement logic (entrance, centroid, etc.)
"""

from __future__ import annotations

from typing import Literal

import geopandas as gpd
import numpy as np
from shapely import make_valid, set_precision
from shapely.geometry import Point, Polygon

from .buildings.subaddress import SubAddress, SubAddressGenerator
from .config import AddressStatus, PlaceName, SiteClass, TownSpec, UnitType
from .seeding import SeedState, make_nguid
from .streets.addressing import (
    Parity,
    generate_address_points_for_segment,
    interpolate_address_point,
)


def generate_address_points(
    streets: gpd.GeoDataFrame,
    _parcels: gpd.GeoDataFrame,
    buildings: gpd.GeoDataFrame,
    spec: TownSpec,
    seed_state: SeedState,
) -> gpd.GeoDataFrame:
    """
    Generate complete SiteStructureAddressPoint layer.

    Combines:
    1. Street-based address interpolation (primary)
    2. Building-based sub-addresses (for multi-unit)
    3. CLDXF field population
    """
    rng = seed_state.rng("address_points")

    all_points = []

    # 1. Generate from street segments (covers all addressed locations)
    street_points = _generate_from_streets(streets, spec, rng)
    all_points.extend(street_points)

    # 2. Enhance with building sub-addresses
    building_points = _generate_from_buildings(buildings, streets, spec, rng, seed_state)
    all_points.extend(building_points)

    # 3. Deduplicate (same address + location)
    all_points = _deduplicate_points(all_points)

    if not all_points:
        return gpd.GeoDataFrame(columns=["geometry"], crs=streets.crs)

    gdf = gpd.GeoDataFrame(all_points, crs=streets.crs)
    gdf.geometry = gdf.geometry.apply(lambda g: make_valid(set_precision(g, 0.01)))
    gdf = gdf.reset_index(drop=True)

    # Drop points interpolated outside the town extent (offset points on
    # boundary streets can spill past provisioning; SSAP must lie within)
    from shapely.geometry import box as _box

    extent_poly = _box(spec.extent.minx, spec.extent.miny, spec.extent.maxx, spec.extent.maxy)
    gdf = gdf[gdf.geometry.within(extent_poly)].reset_index(drop=True)

    # Reassign NGUIDs sequentially: intermediate records drew random ids
    # from rng.integers(1_000_000), which collide by birthday paradox at
    # town scale (~1.5k duplicates in a 39k-point layer). Deterministic
    # sequential ids in final order guarantee uniqueness.
    if "NGUID" in gdf.columns:
        domain = spec.metadata.nguid_domain
        gdf["NGUID"] = [make_nguid(domain, "ssap", i + 1) for i in range(len(gdf))]

    return gdf


def _generate_from_streets(
    streets: gpd.GeoDataFrame,
    spec: TownSpec,
    rng: np.random.Generator,
) -> list[dict]:
    """Generate address points by interpolating along street segments."""
    points = []

    for _, row in streets.iterrows():
        segment_points = generate_address_points_for_segment(row, spec, rng)
        points.extend(segment_points)

    return points


def _generate_from_buildings(
    buildings: gpd.GeoDataFrame,
    streets: gpd.GeoDataFrame,
    spec: TownSpec,
    rng: np.random.Generator,
    seed_state: SeedState | None = None,
) -> list[dict]:
    """Generate sub-address points for buildings."""
    if len(buildings) == 0:
        return []

    # SubAddressGenerator derives its own deterministic substream RNG from
    # seed_state; passing None crashed here ("'NoneType' has no attribute
    # 'rng'") whenever buildings existed.
    if seed_state is not None:
        sub_gen = SubAddressGenerator(spec, seed_state=seed_state)
    else:  # pragma: no cover - defensive fallback
        sub_gen = object.__new__(SubAddressGenerator)
        sub_gen.spec = spec
        sub_gen.rng = np.random.default_rng(rng.integers(2**32))

    points = []
    street_tree = streets.sindex

    for _, building in buildings.iterrows():
        bldg_geom = building.geometry
        if bldg_geom.is_empty:
            continue

        # Find nearest street for address interpolation
        nearest_idx = _find_nearest_street(bldg_geom, streets, street_tree)
        if nearest_idx is None:
            continue

        street_row = streets.iloc[nearest_idx]

        # Generate sub-addresses
        subaddresses = sub_gen.generate_for_building(building)

        for sub in subaddresses:
            # Determine address number from street
            addr_num = _get_address_for_building(bldg_geom, street_row, rng)

            # Interpolate point on street
            rng_vals = _street_row_to_ranges(street_row)
            side = _determine_side(bldg_geom, street_row)
            pt = interpolate_address_point(
                street_row.geometry,
                addr_num,
                rng_vals["from_l"] if side == "L" else rng_vals["from_r"],
                rng_vals["to_l"] if side == "L" else rng_vals["to_r"],
                rng_vals["parity_l"] if side == "L" else rng_vals["parity_r"],
                side,
                offset_m=15.0,
            )

            if pt is None:
                # Fallback: building centroid
                pt = bldg_geom.centroid

            points.append(
                _make_ssap_record(
                    building=building,
                    sub=sub,
                    street_row=street_row,
                    addr_num=addr_num,
                    geometry=pt,
                    spec=spec,
                    rng=rng,
                )
            )

    return points


def _find_nearest_street(
    building_geom: Point | Polygon,
    _streets: gpd.GeoDataFrame,
    tree,
) -> int | None:
    """Find index of nearest street segment to building."""
    centroid = building_geom.centroid
    candidates = tree.nearest(centroid)
    if candidates is not None and len(candidates) > 0:
        # STRtree.nearest returns ndarray(s); flatten to a scalar positional
        # index (iloc with an array would yield a DataFrame, not a row).
        return int(np.asarray(candidates).ravel()[0])
    return None


def _get_address_for_building(
    _building_geom: Polygon,
    street_row: gpd.GeoSeries,
    rng: np.random.Generator,
) -> int:
    """Get address number for building from street ranges."""
    # Try left range first
    from_l = int(street_row.get("FromAddr_L", 0))
    to_l = int(street_row.get("ToAddr_L", 0))
    from_r = int(street_row.get("FromAddr_R", 0))
    to_r = int(street_row.get("ToAddr_R", 0))

    candidates = []
    if from_l <= to_l:
        candidates.extend(range(from_l, to_l + 1, 2))
    if from_r <= to_r:
        candidates.extend(range(from_r, to_r + 1, 2))

    if candidates:
        return rng.choice(candidates)

    # Fallback: generate plausible number
    return rng.integers(100, 9999)


def _determine_side(building_geom: Polygon, street_row: gpd.GeoSeries) -> Literal["L", "R"]:
    """Determine which side of street the building is on."""
    centroid = building_geom.centroid
    line = street_row.geometry

    # Get line direction
    coords = list(line.coords)
    if len(coords) < 2:
        return "L"

    # Vector along line
    dx = coords[-1][0] - coords[0][0]
    dy = coords[-1][1] - coords[0][1]

    # Vector from line start to building
    bx = centroid.x - coords[0][0]
    by = centroid.y - coords[0][1]

    # Cross product (z-component)
    cross = dx * by - dy * bx

    return "L" if cross > 0 else "R"


def _street_row_to_ranges(street_row: gpd.GeoSeries) -> dict:
    """Convert street row to address range values for both sides."""
    return {
        "from_l": int(street_row.get("FromAddr_L", 0)),
        "to_l": int(street_row.get("ToAddr_L", 0)),
        "parity_l": Parity(street_row.get("Parity_L", "E")),
        "from_r": int(street_row.get("FromAddr_R", 0)),
        "to_r": int(street_row.get("ToAddr_R", 0)),
        "parity_r": Parity(street_row.get("Parity_R", "O")),
    }


def _make_ssap_record(
    building: gpd.GeoSeries,
    sub: SubAddress,
    street_row: gpd.GeoSeries,
    addr_num: int,
    geometry: Point,
    spec: TownSpec,
    rng: np.random.Generator,
) -> dict:
    """Create a SiteStructureAddressPoint record."""
    # Determine unit type from sub-address
    unit_type = None
    if sub.unit:
        unit_type = rng.choice(
            [
                UnitType.APT.value,
                UnitType.STE.value,
                UnitType.LOT.value,
                UnitType.BLDG.value,
                UnitType.UNIT.value,
            ]
        )
    elif sub.floor:
        unit_type = UnitType.FLR.value
    elif sub.seat:
        unit_type = UnitType.SEAT.value
    elif sub.room:
        unit_type = UnitType.RM.value

    # Determine site class based on place type / building
    site_class = rng.choice(
        [
            SiteClass.RESIDENTIAL.value,
            SiteClass.BUILDING_GENERAL.value,
            SiteClass.COMMERCIAL.value,
            SiteClass.MEDICAL.value,
            SiteClass.GOVERNMENT.value,
            SiteClass.EDUCATION.value,
        ],
        p=[0.4, 0.2, 0.15, 0.1, 0.08, 0.07],
    )

    # Elevation in US survey feet (placeholder; would come from DEM in terrain-aware mode)
    elevation = float(rng.uniform(100, 2000))

    # Assign place name (municipality/unincorporated community)
    place_name = rng.choice(
        [pn.value for pn in PlaceName],
        p=[0.4, 0.05, 0.05, 0.08, 0.05, 0.05, 0.05, 0.03, 0.04, 0.04, 0.04, 0.03, 0.03, 0.06],
    )

    # ESN/PSAP/MSAG for 9-1-1 routing
    esn_cfg = spec.esn_psap_msag
    esn = rng.choice(esn_cfg.esn_list)
    psap_num = rng.integers(1, esn_cfg.psap_count + 1)
    msag_community = rng.choice(esn_cfg.msag_communities)

    # Full street name for CLDXF
    st_pre_dir = street_row.get("St_PreDir")
    st_name = street_row.get("St_Name")
    st_pos_typ = street_row.get("St_PosTyp")
    st_pos_dir = street_row.get("St_PosDir")
    full_name_parts = [
        p
        for p in [st_pre_dir, st_name, st_pos_typ, st_pos_dir]
        if p is not None and str(p) != "nan" and str(p) != ""
    ]
    full_name = " ".join(full_name_parts)

    # Census block linkage
    census_block = f"{rng.integers(1, 99999):05d}"

    # Address metadata for lifecycle tracking
    capture_meth = rng.choice(["GPS", "AERIAL", "DIGITAL", "MANUAL"], p=[0.4, 0.3, 0.2, 0.1])
    guid = (
        f"{rng.integers(1, 999999999):09d}-"
        f"{rng.integers(1, 9999):04d}-"
        f"{rng.integers(1, 9999):04d}-"
        f"{rng.integers(1, 9999):04d}-"
        f"{rng.integers(1, 999999999999999):015d}"
    )

    return {
        "NGUID": make_nguid(spec.metadata.nguid_domain, "ssap", rng.integers(1_000_000)),
        "AddNum": addr_num,
        "AddNumSuf": None,
        "St_PreDir": st_pre_dir,
        "St_PreTyp": street_row.get("St_PreTyp"),
        "St_Name": st_name,
        "St_PosTyp": st_pos_typ,
        "St_PosDir": st_pos_dir,
        "FullName": full_name,
        "SiteName": building.get("SiteName") if "SiteName" in building else None,
        "Building": sub.building,
        "Floor": sub.floor,
        "Unit": sub.unit,
        "UnitType": unit_type,
        "Room": sub.room,
        "Seat": sub.seat,
        "PlaceType": sub.place_type,
        "Placement": sub.placement,
        "SiteClass": site_class,
        "PlaceName": place_name,
        "Elev": round(elevation, 2),
        "Z": round(elevation * 0.3048, 2),
        "Status": AddressStatus.CURRENT.value,
        "CaptureMeth": capture_meth,
        "LocalityCreatedDate": "2026-01-01",
        "LocalityModifiedDate": "2026-01-01",
        "GUID": guid,
        "FacilityID": (
            f"SAP{rng.integers(1, 999999):06d}"
            f"@{spec.metadata.county.lower()}.{spec.metadata.state.lower()}.gov"
        ),
        "State": spec.metadata.state,
        "County": spec.metadata.county,
        "Inc_Muni": spec.metadata.municipality,
        "Uninc_Comm": place_name if place_name != PlaceName.SUPPLY.value else None,
        "CensusBlock": census_block,
        "PostCode": _assign_postcode(geometry, spec, rng),
        "ESN": esn,
        "PSAP": f"PSAP{psap_num:02d}",
        "MSAGCO": msag_community,
        "DateUpdate": "2026-01-01",
        "DataSource": "SYNTHETIC",
        "Disclaimer": spec.metadata.disclaimer,
        "geometry": geometry,
    }


def _assign_postcode(_geometry: Point, _spec: TownSpec, rng: np.random.Generator) -> str:
    """Assign ZIP code."""
    return f"{rng.integers(10000, 99999):05d}"


def _assign_esn(_geometry: Point, _spec: TownSpec, rng: np.random.Generator) -> str:
    """Assign ESN."""
    return f"{rng.integers(1, 999):03d}"


def _deduplicate_points(points: list[dict]) -> list[dict]:
    """Remove duplicate address points (same address + location)."""
    seen = set()
    unique = []

    for pt in points:
        key = (
            pt.get("AddNum"),
            pt.get("St_Name"),
            pt.get("St_PosTyp"),
            pt.get("Unit"),
            pt.get("Floor"),
            round(pt["geometry"].x, 2),
            round(pt["geometry"].y, 2),
        )
        if key not in seen:
            seen.add(key)
            unique.append(pt)

    return unique
