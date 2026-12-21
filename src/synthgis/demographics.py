"""
Population estimation for generated towns.

SynthGIS generates buildings, not people: no household-size, vacancy,
or occupancy field exists in ``TownSpec`` or the output layers. This
module derives a *documented estimate* from the building stock using
two independent methods and returns the envelope of both, with every
assumption recorded alongside the number:

1. **Units method (primary)** — residential units per building from
   ``building_type``/``floors`` (the same table the sub-address
   generator uses, at nominal/expected values), times
   ``(1 - vacancy_rate) × household_size``.
2. **Floor-area method (cross-check)** — residential gross floor area
   (``building_area × floors``) divided by m² per person.

The headline ``population`` is the units method at the central
assumptions; ``population_low``/``population_high`` span the
household-size range *and* the floor-area bounds, so the range is an
honest sensitivity envelope rather than false precision.

Daytime population is estimated separately (non-residential floor
area ÷ m² per employee, plus enrolled students when a schools layer
is supplied) and never folded into the resident figure.

Note on units: nominal units are used (house/townhouse = 1, duplex =
2, apartment = 4 per floor). The sub-address generator jitters these
counts when minting SSAP records (and its ``integers(max(1, base-2),
base+3)`` draw gives single houses 1–3 units), so SSAP counts are
*not* a reliable unit census — this estimator deliberately reads the
building attributes instead.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import geopandas as gpd


# Nominal residential units per building (mirrors
# buildings/subaddress.py _estimate_units base table, expected value).
def nominal_units(building_type: str, floors: int) -> int:
    """Nominal dwelling units for one residential building."""
    bt = str(building_type or "").lower()
    fl = int(floors or 1)
    if bt == "apartment":
        return max(4, fl * 4)
    if bt == "duplex":
        return 2
    if bt in ("house", "townhouse"):
        return 1
    return 1  # generic / unknown residential stock counts as one unit


DORMITORY_TYPES = {"university_dormitory", "dormitory", "student_housing"}
#: Assumed beds per dormitory floor (student housing).
DORM_BEDS_PER_FLOOR = 20


def _is_mixed_use(row) -> bool:
    """Check if a building row represents mixed-use (retail base + apartments above).

    Args:
        row: A building row (Series/dict) with ``building_type`` and
            optional ``mixed_use`` fields.

    Returns:
        True if the building is mixed-use.
    """
    bt = str(row.get("building_type", "") or "").lower()
    return bool(row.get("mixed_use")) or bt == "mixed_use"


def residential_unit_contribution(row, *, household_size: float = 2.5) -> float:
    """Residential dwelling-unit equivalents contributed by one building row.

    - Mixed-use buildings contribute their residential portion only
      (apartment-style units over the commercial base).
    - Dormitories contribute beds/household_size "unit equivalents", so
      multiplying by household size yields beds as people.
    - Everything else uses :func:`nominal_units`.
    """
    bt = str(row.get("building_type", "") or "").lower()
    floors = int(row.get("floors") or 1)
    if _is_mixed_use(row):
        res_floors = row.get("residential_floors")
        if res_floors is None or (isinstance(res_floors, float) and res_floors != res_floors):
            comm = int(row.get("commercial_floors") or 1)
            res_floors = max(0, floors - comm)
        res_floors = int(res_floors)
        return float(max(4, res_floors * 4)) if res_floors > 0 else 0.0
    if bt in DORMITORY_TYPES:
        beds = floors * DORM_BEDS_PER_FLOOR
        return beds / household_size if household_size else 0.0
    return float(nominal_units(bt, floors))


def _residential_floor_portion(row) -> int:
    """Floors of this building that are residential (for GFA)."""
    if _is_mixed_use(row):
        res = row.get("residential_floors")
        if res is None or (isinstance(res, float) and res != res):
            comm = int(row.get("commercial_floors") or 1)
            return max(0, int(row.get("floors") or 1) - comm)
        return int(res)
    return int(row.get("floors") or 1)


def _commercial_floor_portion(row) -> int:
    """Floors of this building that are commercial (for daytime GFA)."""
    if _is_mixed_use(row):
        comm = row.get("commercial_floors")
        if comm is None or (isinstance(comm, float) and comm != comm):
            return 1
        return max(1, int(comm))
    return int(row.get("floors") or 1)


# Default workplace densities (m² of gross floor area per employee).
DEFAULT_SQM_PER_EMPLOYEE = {
    "commercial": 20.0,
    "industrial": 35.0,
    "civic": 25.0,
}


@dataclass
class PopulationEstimate:
    """Population estimate with full assumption bookkeeping."""

    residential_buildings: int
    residential_units: float
    units_by_type: dict[str, float]
    household_size: float
    vacancy_rate: float
    population: float  # units method, central assumptions
    residential_gfa_sqm: float
    sqm_per_person: float
    population_floor_area: float  # floor-area method, central density
    population_low: float  # sensitivity envelope across methods
    population_high: float
    daytime_population: float | None = None
    daytime_employees: float | None = None
    enrolled_students: float | None = None
    feature_daytime_occupancy: float | None = None
    assumptions: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        """Serialize the population estimate to a plain dict.

        Returns:
            A dictionary of all estimate fields, with floats rounded for
            readability.
        """
        return {
            "residential_buildings": self.residential_buildings,
            "residential_units": round(self.residential_units, 1),
            "units_by_type": {k: round(v, 1) for k, v in self.units_by_type.items()},
            "household_size": self.household_size,
            "vacancy_rate": self.vacancy_rate,
            "population": round(self.population),
            "population_low": round(self.population_low),
            "population_high": round(self.population_high),
            "residential_gfa_sqm": round(self.residential_gfa_sqm, 1),
            "sqm_per_person": self.sqm_per_person,
            "population_floor_area": round(self.population_floor_area),
            "daytime_population": (
                round(self.daytime_population) if self.daytime_population is not None else None
            ),
            "daytime_employees": (
                round(self.daytime_employees) if self.daytime_employees is not None else None
            ),
            "enrolled_students": self.enrolled_students,
            "feature_daytime_occupancy": (
                round(self.feature_daytime_occupancy)
                if self.feature_daytime_occupancy is not None
                else None
            ),
            "assumptions": self.assumptions,
        }

    def to_metadata(self) -> dict[str, str]:
        """Flat string dict for the GeoPackage ``metadata`` layer."""
        d = self.to_dict()
        meta = {
            "population_estimate": str(d["population"]),
            "population_low": str(d["population_low"]),
            "population_high": str(d["population_high"]),
            "population_method": (
                "units (primary) + floor-area cross-check; see population_assumptions"
            ),
            "residential_buildings": str(d["residential_buildings"]),
            "residential_units": str(d["residential_units"]),
            "household_size_assumed": str(self.household_size),
            "vacancy_rate_assumed": str(self.vacancy_rate),
            "sqm_per_person_assumed": str(self.sqm_per_person),
            "residential_gfa_sqm": str(d["residential_gfa_sqm"]),
        }
        if self.daytime_population is not None:
            meta["daytime_population_estimate"] = str(round(self.daytime_population))
        return meta


def _gfa(gdf: gpd.GeoDataFrame) -> float:
    """Gross floor area: footprint area × floors (falls back to geometry)."""
    if len(gdf) == 0:
        return 0.0
    areas = gdf["building_area"].fillna(0) if "building_area" in gdf.columns else gdf.geometry.area
    floors = gdf["floors"].fillna(1) if "floors" in gdf.columns else 1
    return float((areas * floors).sum())


def estimate_population(
    buildings: gpd.GeoDataFrame,
    *,
    household_size: float = 2.5,
    household_size_range: tuple[float, float] = (2.2, 2.8),
    vacancy_rate: float = 0.08,
    sqm_per_person: float = 40.0,
    sqm_per_person_range: tuple[float, float] = (30.0, 50.0),
    schools: gpd.GeoDataFrame | None = None,
    sqm_per_employee: dict[str, float] | None = None,
) -> PopulationEstimate:
    """Estimate resident (and daytime) population from building footprints.

    Args:
        buildings: ``BuildingFootprint`` GeoDataFrame with ``zone_type``,
            ``building_type``, ``floors`` and ``building_area`` columns
            (geometry area is used when ``building_area`` is absent).
        household_size: central persons-per-occupied-unit assumption.
        household_size_range: sensitivity bounds for the envelope.
        vacancy_rate: fraction of units unoccupied (0–1).
        sqm_per_person: central residential m²/person for the
            floor-area cross-check.
        sqm_per_person_range: floor-area sensitivity bounds.
        schools: optional ``SchoolPolygon`` layer; its ``Students``
            column (when present) feeds the daytime estimate.
        sqm_per_employee: per-zone workplace density overrides.
    """
    if not 0.0 <= vacancy_rate < 1.0:
        raise ValueError("vacancy_rate must be in [0, 1)")
    if household_size <= 0:
        raise ValueError("household_size must be > 0")
    if sqm_per_person <= 0:
        raise ValueError("sqm_per_person must be > 0")
    if household_size_range[0] > household_size_range[1]:
        raise ValueError("household_size_range must be (low, high)")
    if sqm_per_person_range[0] <= 0 or sqm_per_person_range[0] > sqm_per_person_range[1]:
        raise ValueError("sqm_per_person_range must be positive (low, high)")
    densities = {**DEFAULT_SQM_PER_EMPLOYEE, **(sqm_per_employee or {})}

    b = buildings
    if "zone_type" in b.columns:
        mask = b["zone_type"] == "residential"
        if "mixed_use" in b.columns:
            mask = mask | b["mixed_use"].fillna(False).astype(bool)
        if "building_type" in b.columns:
            bt_lower = b["building_type"].astype(str).str.lower()
            mask = mask | (bt_lower == "mixed_use") | bt_lower.isin(DORMITORY_TYPES)
        res = b[mask]
    else:
        res = b.iloc[0:0]

    units_by_type: dict[str, float] = {}
    unit_total = 0.0
    if len(res):
        for _, row in res.iterrows():
            u = residential_unit_contribution(row, household_size=household_size)
            bt = str(row.get("building_type", "generic"))
            units_by_type[bt] = units_by_type.get(bt, 0.0) + u
            unit_total += u

    occupied = unit_total * (1.0 - vacancy_rate)
    pop_units = occupied * household_size
    pop_units_low = unit_total * (1.0 - vacancy_rate) * household_size_range[0]
    pop_units_high = unit_total * (1.0 - vacancy_rate) * household_size_range[1]

    # Residential GFA counts only the residential floors of mixed-use
    # buildings (retail base excluded).
    gfa = 0.0
    if len(res):
        for _, row in res.iterrows():
            area = row.get("building_area")
            if area is None or (isinstance(area, float) and area != area):
                area = (
                    row.geometry.area
                    if hasattr(row, "geometry") and row.geometry is not None
                    else 0.0
                )
            gfa += float(area or 0.0) * _residential_floor_portion(row)
    pop_fa = gfa / sqm_per_person if sqm_per_person else 0.0
    pop_fa_low = gfa / sqm_per_person_range[1] if sqm_per_person_range[1] else 0.0
    pop_fa_high = gfa / sqm_per_person_range[0] if sqm_per_person_range[0] else 0.0

    low = min(pop_units_low, pop_fa_low)
    high = max(pop_units_high, pop_fa_high)

    # Daytime population: employees from non-residential GFA + students.
    # Mixed-use buildings contribute only their commercial floors here.
    employees = 0.0
    has_nonres = False
    if "zone_type" in b.columns:
        for zone, dens in densities.items():
            sub = b[b["zone_type"] == zone]
            if len(sub):
                zone_gfa = 0.0
                for _, row in sub.iterrows():
                    area = row.get("building_area")
                    if area is None or (isinstance(area, float) and area != area):
                        area = (
                            row.geometry.area
                            if hasattr(row, "geometry") and row.geometry is not None
                            else 0.0
                        )
                    floors = (
                        _commercial_floor_portion(row)
                        if _is_mixed_use(row)
                        else int(row.get("floors") or 1)
                    )
                    zone_gfa += float(area or 0.0) * floors
                has_nonres = True
                employees += zone_gfa / dens
    students = None
    if schools is not None and len(schools) and "Students" in schools.columns:
        students = float(schools["Students"].fillna(0).sum())

    # Feature occupancy (university students / campus employees recorded
    # per feature building in the feature_daytime column).
    feature_daytime = None
    if "feature_daytime" in b.columns:
        total_feat = float(b["feature_daytime"].fillna(0).sum())
        if total_feat > 0:
            feature_daytime = total_feat

    daytime = None
    if has_nonres or students or feature_daytime:
        daytime = employees + (students or 0.0) + (feature_daytime or 0.0)

    return PopulationEstimate(
        residential_buildings=int(len(res)),
        residential_units=float(unit_total),
        units_by_type=units_by_type,
        household_size=float(household_size),
        vacancy_rate=float(vacancy_rate),
        population=float(pop_units),
        residential_gfa_sqm=float(gfa),
        sqm_per_person=float(sqm_per_person),
        population_floor_area=float(pop_fa),
        population_low=float(low),
        population_high=float(high),
        daytime_population=float(daytime) if daytime is not None else None,
        daytime_employees=float(employees) if has_nonres else None,
        enrolled_students=students,
        feature_daytime_occupancy=feature_daytime,
        assumptions={
            "units_method": (
                "nominal units by building_type/floors "
                "(house/townhouse=1, duplex=2, apartment=4/floor; "
                "mixed-use counts residential floors only; "
                "dormitories count beds/household_size)"
            ),
            "household_size": household_size,
            "household_size_range": list(household_size_range),
            "vacancy_rate": vacancy_rate,
            "sqm_per_person": sqm_per_person,
            "sqm_per_person_range": list(sqm_per_person_range),
            "sqm_per_employee": densities,
            "envelope": (
                "low=min(units@hh_low, floorarea@sqm_high); "
                "high=max(units@hh_high, floorarea@sqm_low)"
            ),
        },
    )


def _is_protected(row) -> bool:
    """Feature buildings are never recalibrated (their form is explicit)."""
    for col in ("feature_type", "feature_name"):
        v = row.get(col) if hasattr(row, "get") else None
        if v is not None and str(v).strip() and str(v).lower() not in ("none", "nan"):
            return True
    return False


def calibrate_population(
    buildings: gpd.GeoDataFrame,
    target: int,
    *,
    tolerance: float = 0.15,
    household_size: float = 2.5,
    vacancy_rate: float = 0.08,
    sqm_per_person: float = 40.0,
    max_residential_floors: int = 4,
    allow_mixed_conversion: bool = False,
    rng=None,
) -> tuple[gpd.GeoDataFrame, dict]:
    """Adjust buildings so the units-method population ≈ ``target``.

    Densification/de-densification ladder (feature buildings protected):

    - Too many people: trim apartment/mixed-use residential floors →
      downgrade apartment→duplex→house → drop surplus houses (their
      parcels stay in the town as vacant land).
    - Too few people: raise apartment/mixed-use floors (up to
      ``max_residential_floors``) → upgrade house/townhouse→duplex →
      duplex→apartment → (optionally) convert retail to mixed-use.

    Returns ``(buildings, info)`` where ``info`` records the target,
    tolerance, achieved population, whether it was met, and per-action
    counts. Reaching the target is not guaranteed if the building stock
    (even fully upgraded/downgraded) cannot span it — ``target_met``
    then reports ``False`` honestly.
    """
    import numpy as np

    if target is None or target <= 0:
        raise ValueError("target population must be > 0")
    if rng is None:
        rng = np.random.default_rng(0)
    cap = max(1, int(max_residential_floors))

    df = buildings.copy().reset_index(drop=True)
    for col, default in (("mixed_use", False), ("residential_floors", 0), ("commercial_floors", 0)):
        if col not in df.columns:
            df[col] = default

    actions: dict[str, int] = {}

    def _bump(key: str, n: int = 1) -> None:
        """Increment an action counter in the calibration actions dict."""
        actions[key] = actions.get(key, 0) + n

    def _contribution(i: int) -> float:
        """Return the residential unit contribution for building row ``i``."""
        return residential_unit_contribution(df.iloc[i], household_size=household_size)

    def _estimate_pop() -> float:
        """Return the current estimated population from the working DataFrame."""
        return estimate_population(
            df,
            household_size=household_size,
            vacancy_rate=vacancy_rate,
            sqm_per_person=sqm_per_person,
        ).population

    def _shuffled(idxs) -> list[int]:
        """Return a randomly shuffled copy of the index list."""
        idxs = list(idxs)
        rng.shuffle(idxs)
        return idxs

    def _rows(mask_fn):
        """Return indices of unprotected building rows matching ``mask_fn``."""
        return [i for i in range(len(df)) if mask_fn(df.iloc[i]) and not _is_protected(df.iloc[i])]

    for _iteration in range(30):
        pop = _estimate_pop()
        if abs(pop - target) <= tolerance * target:
            break
        persons_per_unit = (1.0 - vacancy_rate) * household_size
        if persons_per_unit <= 0:
            break
        delta_units = (target - pop) / persons_per_unit  # >0 need more units

        changed = 0
        if delta_units < 0:  # ---- reduce ----
            need = int(np.ceil(-delta_units))

            def _apply(i, fn, key):
                """Apply a modification function ``fn`` to row ``i`` and record the gained units.

                Args:
                    i: Row index.
                    fn: Modification function taking a row index.
                    key: Action counter key to increment on success.

                Returns:
                    Units gained (positive) or 0.0 if no change.
                """
                nonlocal changed
                before = _contribution(i)
                fn(i)
                gained = before - _contribution(i)
                if gained > 0:
                    changed += 1
                    _bump(key)
                    return gained
                return 0.0

            removed = 0.0
            # Stage 1: trim floors (apartment / mixed-use residential portion)
            for i in _shuffled(
                _rows(
                    lambda r: (
                        (
                            str(r.get("building_type")) == "apartment"
                            and int(r.get("floors") or 1) > 1
                        )
                        or (_is_mixed_use(r) and int(r.get("residential_floors") or 0) > 1)
                    )
                )
            ):
                if removed >= need:
                    break

                def _trim(j, df=df):
                    """Reduce residential_floors and floors by one on row ``j``."""
                    r = df.iloc[j]
                    if _is_mixed_use(r):
                        df.at[df.index[j], "residential_floors"] = int(r["residential_floors"]) - 1
                        df.at[df.index[j], "floors"] = int(r["floors"]) - 1
                    else:
                        df.at[df.index[j], "floors"] = int(r["floors"]) - 1

                removed += _apply(i, _trim, "floors_trimmed")

            # Stage 2: downgrade types
            if removed < need:
                for i in _shuffled(
                    _rows(
                        lambda r: (
                            str(r.get("building_type")) in ("apartment", "duplex")
                            or _is_mixed_use(r)
                        )
                    )
                ):
                    if removed >= need:
                        break
                    bt = str(df.iloc[i].get("building_type"))

                    def _down(j, bt=bt, df=df):
                        """Downgrade the building type on row 'j' to reduce unit count."""
                        idx = df.index[j]
                        if bt == "apartment":
                            df.at[idx, "building_type"] = "duplex"
                            df.at[idx, "floors"] = 1
                        elif bt == "duplex":
                            df.at[idx, "building_type"] = "house"
                            df.at[idx, "floors"] = 1
                            df.at[idx, "mixed_use"] = False
                            df.at[idx, "residential_floors"] = 1
                        elif _is_mixed_use(df.iloc[j]):
                            comm = int(df.iloc[j].get("commercial_floors") or 1)
                            df.at[idx, "building_type"] = "retail"
                            df.at[idx, "mixed_use"] = False
                            df.at[idx, "residential_floors"] = 0
                            df.at[idx, "commercial_floors"] = comm
                            df.at[idx, "floors"] = comm

                    removed += _apply(i, _down, "downgraded")

            # Stage 3: drop surplus single-unit buildings (parcels remain)
            if removed < need:
                drop_idx = []
                for i in _shuffled(
                    _rows(lambda r: str(r.get("building_type")) in ("house", "townhouse", "duplex"))
                ):
                    if removed >= need:
                        break
                    removed += _contribution(i)
                    drop_idx.append(df.index[i])
                    _bump("removed")
                    changed += 1
                if drop_idx:
                    df = df.drop(index=drop_idx).reset_index(drop=True)

        else:  # ---- increase ----
            need = int(np.ceil(delta_units))
            gained_total = 0.0

            def _apply_up(i, fn, key):
                """Apply a modification function ``fn`` to row ``i`` and record units gained.

                Args:
                    i: Row index.
                    fn: Modification function taking a row index.
                    key: Action counter key to increment on success.

                Returns:
                    Units gained (positive) or 0.0 if no change.
                """
                nonlocal changed
                before = _contribution(i)
                fn(i)
                gained = _contribution(i) - before
                if gained > 0:
                    changed += 1
                    _bump(key)
                    return gained
                return 0.0

            # Stage 1: add floors (apartment / mixed-use)
            for i in _shuffled(
                _rows(
                    lambda r: (
                        (
                            str(r.get("building_type")) == "apartment"
                            and int(r.get("floors") or 1) < cap
                        )
                        or (_is_mixed_use(r) and int(r.get("residential_floors") or 0) < cap)
                    )
                )
            ):
                if gained_total >= need:
                    break

                def _raise(j, df=df):
                    """Increase floors by one on row ``j`` (residential or mixed-use)."""
                    r = df.iloc[j]
                    idx = df.index[j]
                    if _is_mixed_use(r):
                        df.at[idx, "residential_floors"] = int(r["residential_floors"]) + 1
                        df.at[idx, "floors"] = int(r["floors"]) + 1
                    else:
                        df.at[idx, "floors"] = int(r["floors"]) + 1

                gained_total += _apply_up(i, _raise, "floors_added")

            # Stage 2: house/townhouse -> duplex
            if gained_total < need:
                for i in _shuffled(
                    _rows(lambda r: str(r.get("building_type")) in ("house", "townhouse"))
                ):
                    if gained_total >= need:
                        break

                    def _up2(j, df=df):
                        """Upgrade a house/townhouse to a duplex on row ``j``."""
                        idx = df.index[j]
                        df.at[idx, "building_type"] = "duplex"
                        df.at[idx, "mixed_use"] = False
                        df.at[idx, "residential_floors"] = int(df.iloc[j].get("floors") or 1)

                    gained_total += _apply_up(i, _up2, "upgraded_to_duplex")

            # Stage 3: duplex -> apartment
            if gained_total < need:
                for i in _shuffled(_rows(lambda r: str(r.get("building_type")) == "duplex")):
                    if gained_total >= need:
                        break

                    def _up3(j, df=df):
                        """Upgrade a duplex to an apartment on row ``j``."""
                        idx = df.index[j]
                        df.at[idx, "building_type"] = "apartment"
                        df.at[idx, "floors"] = max(int(df.iloc[j].get("floors") or 1), min(cap, 2))
                        df.at[idx, "residential_floors"] = int(df.at[idx, "floors"])

                    gained_total += _apply_up(i, _up3, "upgraded_to_apartment")

            # Stage 4 (optional): retail -> mixed-use
            if gained_total < need and allow_mixed_conversion:
                for i in _shuffled(
                    _rows(
                        lambda r: (
                            str(r.get("zone_type")) == "commercial"
                            and str(r.get("building_type")) == "retail"
                            and not _is_mixed_use(r)
                        )
                    )
                ):
                    if gained_total >= need:
                        break

                    def _up4(j, df=df):
                        """Convert a retail building to mixed-use on row ``j``."""
                        idx = df.index[j]
                        res_f = min(cap, 2)
                        df.at[idx, "building_type"] = "mixed_use"
                        df.at[idx, "mixed_use"] = True
                        df.at[idx, "commercial_floors"] = 1
                        df.at[idx, "residential_floors"] = res_f
                        df.at[idx, "floors"] = 1 + res_f

                    gained_total += _apply_up(i, _up4, "converted_to_mixed_use")

        if changed == 0:
            break  # stock exhausted: cannot span the target

    final_est = estimate_population(
        df,
        household_size=household_size,
        vacancy_rate=vacancy_rate,
        sqm_per_person=sqm_per_person,
    )
    met = abs(final_est.population - target) <= tolerance * target
    info = {
        "target": int(target),
        "tolerance": float(tolerance),
        "achieved_population": round(final_est.population),
        "target_met": bool(met),
        "actions": actions,
    }
    return df, info
