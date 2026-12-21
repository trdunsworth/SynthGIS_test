"""
CLDXF-compliant address range assignment and interpolation.

Implements NENA address range standards:
- From/To address left/right of street direction
- Parity (Even/Odd/Both/Zero) consistency
- Address point interpolation along centerlines
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

import geopandas as gpd
import numpy as np
from shapely import line_interpolate_point
from shapely.geometry import LineString, Point

from ..config import (
    AddressingConfig,
    AddressStatus,
    PlaceName,
    SiteClass,
    TownSpec,
    UnitType,
)
from ..seeding import SeedState


class Parity(StrEnum):
    """NENA address parity codes."""

    EVEN = "E"
    ODD = "O"
    BOTH = "B"
    ZERO = "Z"


@dataclass
class AddressRange:
    """Address range for one side of a street segment."""

    from_addr: int
    to_addr: int
    parity: Parity

    def contains(self, address: int) -> bool:
        """Check if address falls in this range with correct parity."""
        if self.from_addr > self.to_addr:
            return False
        if not (self.from_addr <= address <= self.to_addr):
            return False
        if self.parity == Parity.EVEN:
            return address % 2 == 0
        if self.parity == Parity.ODD:
            return address % 2 == 1
        return self.parity != Parity.ZERO

    def next_address(self, current: int) -> int | None:
        """Get next valid address in range after current."""
        step = 2 if self.parity in (Parity.EVEN, Parity.ODD) else 1
        nxt = current + step
        return nxt if nxt <= self.to_addr else None


@dataclass
class StreetAddressRanges:
    """Complete address ranges for a street segment (both sides)."""

    left: AddressRange
    right: AddressRange

    def get_side(self, side: Literal["L", "R"]) -> AddressRange:
        """Get the address range for the left or right side of the street.

        Args:
            side: 'L' for left side, 'R' for right side.

        Returns:
            The AddressRange for the specified side.
        """
        return self.left if side == "L" else self.right


def assign_address_ranges(
    streets: gpd.GeoDataFrame,
    _blocks: gpd.GeoDataFrame,
    spec: TownSpec,
    seed_state: SeedState,
) -> gpd.GeoDataFrame:
    """
    Assign CLDXF-compliant address ranges to all street segments.

    Strategy:
    1. Group streets by street name + community
    2. For each group, establish a base address grid
    3. Interpolate addresses along street direction
    4. Assign left/right ranges with proper parity
    5. Ensure no overlaps within group
    """
    rng = seed_state.rng("streets.addressing")
    addr_config = spec.addressing
    streets = streets.copy()

    # Initialize address range columns
    streets["FromAddr_L"] = 0
    streets["ToAddr_L"] = 0
    streets["FromAddr_R"] = 0
    streets["ToAddr_R"] = 0
    streets["Parity_L"] = Parity.EVEN.value
    streets["Parity_R"] = Parity.ODD.value

    # Group by street name components (NENA grouping)
    group_cols = ["St_Name", "St_PosTyp", "St_PreDir", "St_PosDir", "Inc_Muni"]
    # Only group by columns that exist and have data
    available_cols = [c for c in group_cols if c in streets.columns]
    if not available_cols:
        available_cols = ["St_Name"]

    grouped = streets.groupby(available_cols, dropna=False)

    range_cols = ["FromAddr_L", "ToAddr_L", "FromAddr_R", "ToAddr_R", "Parity_L", "Parity_R"]
    for _name, group in grouped:
        updated = _assign_ranges_to_group(group, addr_config, rng, spec)
        # _assign_ranges_to_group works on a copy sorted by its own key;
        # write the computed ranges back onto the original frame by index.
        streets.loc[updated.index, range_cols] = updated[range_cols].to_numpy()

    return streets


def _assign_ranges_to_group(
    group: gpd.GeoDataFrame,
    addr_config: AddressingConfig,
    _rng: np.random.Generator,
    spec: TownSpec,
) -> gpd.GeoDataFrame:
    """Assign address ranges to a single street name group.

    Returns the (copied, range-annotated) group with its ORIGINAL index
    preserved so the caller can write ranges back onto the full frame.
    Ranges are assigned sequentially along the group's sort order;
    left/right parities follow ``addr_config.parity``.
    """
    group = group.copy()
    group["_centroid_x"] = group.geometry.centroid.x
    group["_centroid_y"] = group.geometry.centroid.y

    # Sort by quadrant origin (mile_marker/sequential share this ordering;
    # they differ only in numbering origin, handled by the sort key here)
    origin = addr_config.quadrant_origin
    if origin == "center":
        cx = (spec.extent.minx + spec.extent.maxx) / 2
        cy = (spec.extent.miny + spec.extent.maxy) / 2
        group["_sort_key"] = np.sqrt((group._centroid_x - cx) ** 2 + (group._centroid_y - cy) ** 2)
    elif origin == "sw":
        group["_sort_key"] = group._centroid_x + group._centroid_y
    elif origin == "ne":
        group["_sort_key"] = -(group._centroid_x + group._centroid_y)
    elif origin == "nw":
        group["_sort_key"] = -group._centroid_x + group._centroid_y
    elif origin == "se":
        group["_sort_key"] = group._centroid_x - group._centroid_y
    else:
        group["_sort_key"] = group._centroid_x

    # NOTE: keep the original index (no reset) so ranges write back correctly
    group = group.sort_values("_sort_key")

    # Parity scheme: (left_parity, right_parity, left_start, right_start)
    parity = getattr(addr_config, "parity", "even_odd")
    if parity == "all_even":
        left_parity = right_parity = Parity.EVEN
        current_left, current_right = 100, 102
    elif parity == "all_odd":
        left_parity = right_parity = Parity.ODD
        current_left, current_right = 101, 103
    else:  # even_odd (standard US)
        left_parity, right_parity = Parity.EVEN, Parity.ODD
        current_left, current_right = 100, 101

    base_interval = addr_config.base_interval
    for idx, row in group.iterrows():
        # Assign every segment (even short split slivers): skipping them
        # left placeholder 0-0 ranges with mismatched parity downstream.
        length = row.geometry.length

        # ~1 address per 20 (CRS units) along the segment, split by side
        num_addresses = max(2, int(length / 20))
        addresses_per_side = max(1, num_addresses // 2)

        group.loc[idx, "FromAddr_L"] = current_left
        group.loc[idx, "ToAddr_L"] = current_left + (addresses_per_side - 1) * 2
        group.loc[idx, "Parity_L"] = left_parity.value
        current_left = int(group.loc[idx, "ToAddr_L"]) + base_interval

        group.loc[idx, "FromAddr_R"] = current_right
        group.loc[idx, "ToAddr_R"] = current_right + (addresses_per_side - 1) * 2
        group.loc[idx, "Parity_R"] = right_parity.value
        current_right = int(group.loc[idx, "ToAddr_R"]) + base_interval

    group.drop(columns=["_centroid_x", "_centroid_y", "_sort_key"], inplace=True, errors="ignore")
    return group


def interpolate_address_point(
    line: LineString,
    address_number: int,
    from_addr: int,
    to_addr: int,
    parity: Parity,
    side: Literal["L", "R"],
    offset_m: float = 10.0,
    placement: Literal["fraction", "proportional"] = "proportional",
) -> Point | None:
    """
    Interpolate address point position along street centerline.

    Args:
        line: Street centerline geometry
        address_number: Target address number
        from_addr: Starting address number for this side
        to_addr: Ending address number for this side
        parity: Address parity for this side
        side: "L" (left) or "R" (right) of street direction
        offset_m: Perpendicular offset from centerline
        placement: "fraction" = by address fraction, "proportional" = by distance

    Returns:
        Point geometry for address location, or None if not in range
    """
    # Check if address falls in range with correct parity
    if from_addr > to_addr:
        return None
    if not (from_addr <= address_number <= to_addr):
        return None
    if parity == Parity.EVEN:
        if address_number % 2 != 0:
            return None
    elif parity == Parity.ODD:
        if address_number % 2 != 1:
            return None
    elif parity == Parity.ZERO:
        return None

    # Calculate fraction along segment
    if placement == "proportional":
        # Linear interpolation based on address position in range
        total = to_addr - from_addr
        fraction = 0.5 if total == 0 else (address_number - from_addr) / total
        fraction = np.clip(fraction, 0.0, 1.0)
    else:
        # Uniform fraction
        fraction = 0.5

    # Get point on line
    point_on_line = line_interpolate_point(line, fraction, normalized=True)

    # Offset perpendicular to line
    # Get line direction at that point
    # Use small delta to compute tangent
    delta = 0.001
    pt_before = line_interpolate_point(line, max(0, fraction - delta), normalized=True)
    pt_after = line_interpolate_point(line, min(1, fraction + delta), normalized=True)

    dx = pt_after.x - pt_before.x
    dy = pt_after.y - pt_before.y

    # Perpendicular vector (left side = -dy, dx)
    length = np.hypot(dx, dy)
    if length > 0:
        perp_x = -dy / length
        perp_y = dx / length
    else:
        perp_x, perp_y = 0, 0

    # Left of street direction = positive perpendicular
    # Right = negative
    sign = 1 if side == "L" else -1
    offset_x = point_on_line.x + sign * perp_x * offset_m
    offset_y = point_on_line.y + sign * perp_y * offset_m

    return Point(offset_x, offset_y)


def generate_address_points_for_segment(
    row: gpd.GeoSeries,
    spec: TownSpec,
    rng: np.random.Generator,
) -> list[dict]:
    """
    Generate SiteStructureAddressPoint records for a street segment.

    Creates address points at interpolated positions for all addresses
    in the segment's ranges.
    """

    points = []
    geometry = row.geometry
    if geometry.is_empty or geometry.length < 5:
        return points

    # Build address ranges for both sides of the street
    from_l = int(row.get("FromAddr_L", 0))
    to_l = int(row.get("ToAddr_L", 0))
    parity_l = Parity(row.get("Parity_L", "E"))
    from_r = int(row.get("FromAddr_R", 0))
    to_r = int(row.get("ToAddr_R", 0))
    parity_r = Parity(row.get("Parity_R", "O"))

    # Helper to check if an address is valid for a given range
    def _in_range(addr: int, from_addr: int, to_addr: int, parity: Parity) -> bool:
        """Check if an address number falls within a range with matching parity.

        Args:
            addr: The address number to check.
            from_addr: Start of the address range.
            to_addr: End of the address range.
            parity: Required parity (even/odd/both/zero).

        Returns:
            True if the address is valid for the range.
        """
        if from_addr > to_addr:
            return False
        if not (from_addr <= addr <= to_addr):
            return False
        if parity == Parity.EVEN:
            return addr % 2 == 0
        if parity == Parity.ODD:
            return addr % 2 == 1
        return parity != Parity.ZERO

    # Generate for left side
    addr = from_l
    while _in_range(addr, from_l, to_l, parity_l):
        pt = interpolate_address_point(geometry, addr, from_l, to_l, parity_l, "L")
        if pt:
            points.append(_make_address_point_record(row, addr, "L", pt, spec, rng))
        addr = addr + 2 if parity_l in (Parity.EVEN, Parity.ODD) else addr + 1

    # Generate for right side
    addr = from_r
    while _in_range(addr, from_r, to_r, parity_r):
        pt = interpolate_address_point(geometry, addr, from_r, to_r, parity_r, "R")
        if pt:
            points.append(_make_address_point_record(row, addr, "R", pt, spec, rng))
        addr = addr + 2 if parity_r in (Parity.EVEN, Parity.ODD) else addr + 1

    return points


def _make_address_point_record(
    street_row: gpd.GeoSeries,
    address_number: int,
    _side: Literal["L", "R"],
    geometry: Point,
    spec: TownSpec,
    rng: np.random.Generator,
) -> dict:
    """Create a SiteStructureAddressPoint record."""
    from ..seeding import make_nguid

    # Determine place type and placement
    place_type = rng.choice(["ST", "B", "U"], p=[0.6, 0.3, 0.1])
    placement = rng.choice(["ENT", "STR", "CEN"], p=[0.5, 0.3, 0.2])

    # Sub-address components (occasionally)
    building = None
    floor = None
    unit = None
    room = None
    seat = None
    site_name = None

    if place_type == "B" and rng.random() < 0.3:
        building = f"Bldg {rng.integers(1, 10)}"
    if place_type == "U" and rng.random() < 0.5:
        floor = str(rng.integers(1, 5))
        unit = f"{rng.integers(1, 50):02d}"

    return {
        "NGUID": make_nguid(spec.metadata.nguid_domain, "ssap", rng.integers(1_000_000)),
        "AddNum": address_number,
        "AddNumSuf": None,
        "St_PreDir": street_row.get("St_PreDir"),
        "St_PreTyp": street_row.get("St_PreTyp"),
        "St_Name": street_row.get("St_Name"),
        "St_PosTyp": street_row.get("St_PosTyp"),
        "St_PosDir": street_row.get("St_PosDir"),
        "SiteName": site_name,
        "Building": building,
        "Floor": floor,
        "Unit": unit,
        "UnitType": rng.choice(
            [
                UnitType.APT.value,
                UnitType.STE.value,
                UnitType.LOT.value,
                UnitType.BLDG.value,
                UnitType.UNIT.value,
            ]
        )
        if unit
        else None,
        "Room": room,
        "Seat": seat,
        "PlaceType": place_type,
        "Placement": placement,
        "SiteClass": rng.choice(
            [
                SiteClass.RESIDENTIAL.value,
                SiteClass.BUILDING_GENERAL.value,
                SiteClass.COMMERCIAL.value,
                SiteClass.MEDICAL.value,
                SiteClass.GOVERNMENT.value,
                SiteClass.EDUCATION.value,
            ],
            p=[0.4, 0.2, 0.15, 0.1, 0.08, 0.07],
        ),
        "PlaceName": rng.choice(
            [pn.value for pn in PlaceName],
            p=[0.4, 0.05, 0.05, 0.08, 0.05, 0.05, 0.05, 0.03, 0.04, 0.04, 0.04, 0.03, 0.03, 0.06],
        ),
        "Elev": round(float(rng.uniform(100, 2000)), 2),
        "Z": round(float(rng.uniform(100, 2000) * 0.3048), 2),
        "Status": AddressStatus.CURRENT.value,
        "CaptureMeth": rng.choice(["GPS", "AERIAL", "DIGITAL", "MANUAL"], p=[0.4, 0.3, 0.2, 0.1]),
        "LocalityCreatedDate": "2026-01-01",
        "LocalityModifiedDate": "2026-01-01",
        "GUID": (
            f"{rng.integers(1, 999999999):09d}-"
            f"{rng.integers(1, 9999):04d}-"
            f"{rng.integers(1, 9999):04d}-"
            f"{rng.integers(1, 9999):04d}-"
            f"{rng.integers(1, 999999999999999):015d}"
        ),
        "FacilityID": (
            f"SAP{rng.integers(1, 999999):06d}"
            f"@{spec.metadata.county.lower()}.{spec.metadata.state.lower()}.gov"
        ),
        "State": spec.metadata.state,
        "County": spec.metadata.county,
        "Inc_Muni": spec.metadata.municipality,
        "Uninc_Comm": None,
        "CensusBlock": f"{rng.integers(1, 99999):05d}",
        "PostCode": _assign_postcode(geometry, spec, rng),
        "ESN": _assign_esn(geometry, spec, rng),
        "PSAP": f"PSAP{rng.integers(1, spec.esn_psap_msag.psap_count + 1):02d}",
        "MSAGCO": rng.choice(spec.esn_psap_msag.msag_communities),
        "DateUpdate": "2026-01-01",
        "DataSource": "SYNTHETIC",
        "Disclaimer": spec.metadata.disclaimer,
        "geometry": geometry,
    }


def _assign_postcode(_geometry: Point, _spec: TownSpec, rng: np.random.Generator) -> str:
    """Assign ZIP code based on location."""
    # Simplified: single ZIP for town
    return f"{rng.integers(10000, 99999):05d}"


def _assign_esn(_geometry: Point, _spec: TownSpec, rng: np.random.Generator) -> str:
    """Assign ESN (Emergency Service Number) based on location."""
    # Simplified: random ESN 1-999
    return f"{rng.integers(1, 999):03d}"
