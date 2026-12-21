"""
Operational layers for CAD/Dispatch realism.

Generates:
- Fire/EMS/Police stations
- Response zones/beats
- Run cards (zone → apparatus mapping)
- Hospitals and other destinations
"""

from __future__ import annotations

import geopandas as gpd
import numpy as np
from shapely import make_valid, set_precision
from shapely.geometry import LineString, Point, Polygon

from .config import TownSpec
from .seeding import SeedState, make_nguid


def _get_boundary(boundaries, name: str):
    """Get a boundary GeoDataFrame from either a dict or BoundaryLayers object."""
    if isinstance(boundaries, dict):
        return boundaries.get(name)
    return getattr(boundaries, name, None)


def generate_stations(
    spec: TownSpec,
    streets: gpd.GeoDataFrame,
    boundaries: dict[str, gpd.GeoDataFrame],
    seed_state: SeedState,
) -> dict[str, gpd.GeoDataFrame]:
    """
    Generate fire, police, EMS stations.

    Places stations within their service boundaries,
    preferably near arterial streets.
    """
    rng = seed_state.rng("operational.stations")

    stations = {}

    # Fire stations
    stations["fire"] = _generate_service_stations(
        service="fire",
        count=spec.operational.fire_stations,
        boundary=_get_boundary(boundaries, "fire"),
        streets=streets,
        spec=spec,
        rng=rng,
    )

    # Police stations
    stations["police"] = _generate_service_stations(
        service="police",
        count=spec.operational.police_stations,
        boundary=_get_boundary(boundaries, "police"),
        streets=streets,
        spec=spec,
        rng=rng,
    )

    # EMS stations
    stations["ems"] = _generate_service_stations(
        service="ems",
        count=spec.operational.ems_stations,
        boundary=_get_boundary(boundaries, "ems"),
        streets=streets,
        spec=spec,
        rng=rng,
    )

    # Hospitals
    stations["hospital"] = _generate_hospitals(
        count=spec.operational.hospitals,
        boundary=_get_boundary(boundaries, "provisioning"),
        streets=streets,
        spec=spec,
        rng=rng,
    )

    return stations


def _generate_service_stations(
    service: str,
    count: int,
    boundary: gpd.GeoDataFrame,
    streets: gpd.GeoDataFrame,
    spec: TownSpec,
    rng: np.random.Generator,
) -> gpd.GeoDataFrame:
    """Generate stations for a specific service."""
    if len(boundary) == 0 or count <= 0:
        return gpd.GeoDataFrame(columns=["geometry", "station_id", "service"], crs=streets.crs)

    # Get boundary union
    boundary_union = boundary.geometry.unary_union

    # Prefer arterial streets for station placement
    arterials = (
        streets[streets.get("RoadClass", "") == "SH"] if "RoadClass" in streets.columns else streets
    )
    if len(arterials) == 0:
        arterials = streets

    # Filter to only LineString geometries for interpolation safety
    arterials = arterials[arterials.geometry.geom_type.isin(["LineString", "MultiLineString"])]
    if len(arterials) == 0:
        arterials = streets[streets.geometry.geom_type.isin(["LineString", "MultiLineString"])]

    # Generate candidate points along arterials within boundary
    candidates = []
    for _, street in arterials.iterrows():
        line = street.geometry
        if line.is_empty:
            continue
        try:
            length = line.length
        except Exception:
            continue
        if length <= 0:
            continue
        # Sample points along line
        num_samples = max(1, int(length / 500))
        for i in range(num_samples):
            try:
                frac = (i + 0.5) / num_samples
                pt = line.interpolate(frac, normalized=True)
                if boundary_union.contains(pt):
                    candidates.append(pt)
            except Exception:
                # Skip this sample if interpolation fails
                continue

    if not candidates:
        # Fallback: random points in boundary
        bounds = boundary_union.bounds
        for _ in range(count * 10):
            x = rng.uniform(bounds[0], bounds[2])
            y = rng.uniform(bounds[1], bounds[3])
            pt = Point(x, y)
            if boundary_union.contains(pt):
                candidates.append(pt)

    # Select stations using k-means-like spacing (simplified: random sample)
    if len(candidates) <= count:
        selected = candidates
    else:
        selected = rng.choice(candidates, size=count, replace=False)

    # Create station records
    records = []
    for i, pt in enumerate(selected):
        records.append(
            {
                "NGUID": make_nguid(spec.metadata.nguid_domain, f"{service}_station", i + 1),
                "StationName": f"{spec.metadata.municipality} {service.title()} Station {i + 1}",
                "StationNum": f"{service.upper()[:2]}-{i + 1:02d}",
                "ServiceType": service,
                "Address": (
                    f"{rng.integers(100, 9999)} {rng.choice(['Main', 'Oak', 'Pine', 'Maple'])} St"
                ),
                "City": spec.metadata.municipality,
                "State": spec.metadata.state,
                "Zip": f"{rng.integers(10000, 99999):05d}",
                "Phone": f"555-{rng.integers(100, 999):03d}-{rng.integers(1000, 9999):04d}",
                "Staffing": rng.choice(["Career", "Volunteer", "Combination"]),
                "Apparatus": _generate_apparatus_list(service, rng),
                "DateUpdate": "2026-01-01",
                "DataSource": "SYNTHETIC",
                "Disclaimer": spec.metadata.disclaimer,
                "geometry": make_valid(set_precision(pt, 0.01)),
            }
        )

    return gpd.GeoDataFrame(records, crs=streets.crs)


def _generate_hospitals(
    count: int,
    boundary: gpd.GeoDataFrame,
    streets: gpd.GeoDataFrame,
    spec: TownSpec,
    rng: np.random.Generator,
) -> gpd.GeoDataFrame:
    """Generate hospital locations."""
    if len(boundary) == 0 or count <= 0:
        return gpd.GeoDataFrame(columns=["geometry", "hospital_id"], crs=streets.crs)

    boundary_union = boundary.geometry.unary_union

    # Hospitals near major roads
    arterials = (
        streets[streets.get("RoadClass", "").isin(["SH", "US", "I"])]
        if "RoadClass" in streets.columns
        else streets
    )
    if len(arterials) == 0:
        arterials = streets

    # Filter to only LineString geometries for interpolation safety
    arterials = arterials[arterials.geometry.geom_type.isin(["LineString", "MultiLineString"])]
    if len(arterials) == 0:
        arterials = streets[streets.geometry.geom_type.isin(["LineString", "MultiLineString"])]

    candidates = []
    for _, street in arterials.iterrows():
        line = street.geometry
        if line.is_empty:
            continue
        try:
            length = line.length
        except Exception:
            continue
        if length <= 0:
            continue
        for i in range(max(1, int(length / 1000))):
            frac = (i + 0.5) / max(1, int(length / 1000) + 1)
            try:
                pt = line.interpolate(frac, normalized=True)
            except Exception:
                continue
            if boundary_union.contains(pt):
                candidates.append(pt)

    if not candidates:
        bounds = boundary_union.bounds
        for _ in range(count * 10):
            pt = Point(rng.uniform(bounds[0], bounds[2]), rng.uniform(bounds[1], bounds[3]))
            if boundary_union.contains(pt):
                candidates.append(pt)

    selected = (
        rng.choice(candidates, size=min(count, len(candidates)), replace=False)
        if candidates
        else []
    )

    records = []
    for i, pt in enumerate(selected):
        records.append(
            {
                "NGUID": make_nguid(spec.metadata.nguid_domain, "hospital", i + 1),
                "HospitalName": f"{spec.metadata.municipality} Medical Center {i + 1}",
                "HospitalType": rng.choice(["General", "Trauma", "Specialty", "Critical Access"]),
                "TraumaLevel": rng.choice(["Level I", "Level II", "Level III", "Level IV", "None"]),
                "ED": rng.choice([True, False]),
                "Helipad": rng.choice([True, False]),
                "Address": (
                    f"{rng.integers(100, 9999)} {rng.choice(['Medical', 'Hospital', 'Health'])} Dr"
                ),
                "City": spec.metadata.municipality,
                "State": spec.metadata.state,
                "Zip": f"{rng.integers(10000, 99999):05d}",
                "Phone": f"555-{rng.integers(100, 999):03d}-{rng.integers(1000, 9999):04d}",
                "DateUpdate": "2026-01-01",
                "DataSource": "SYNTHETIC",
                "Disclaimer": spec.metadata.disclaimer,
                "geometry": make_valid(set_precision(pt, 0.01)),
            }
        )

    return gpd.GeoDataFrame(records, crs=streets.crs)


def _generate_apparatus_list(service: str, rng: np.random.Generator) -> str:
    """Generate comma-separated apparatus list for a station."""
    apparatus_by_service = {
        "fire": ["Engine", "Ladder", "Rescue", "Tanker", "Brush", "Medic", "Battalion Chief"],
        "police": ["Patrol", "Supervisor", "K9", "Traffic", "Detective", "SWAT"],
        "ems": ["Ambulance", "Medic", "Supervisor", "Mass Casualty", "Air"],
    }
    options = apparatus_by_service.get(service, ["Unit"])
    num = rng.integers(1, min(4, len(options) + 1))
    selected = rng.choice(options, size=num, replace=False)
    return ", ".join(selected)


def generate_response_zones(
    spec: TownSpec,
    boundaries: dict[str, gpd.GeoDataFrame],
    stations: dict[str, gpd.GeoDataFrame],
    streets: gpd.GeoDataFrame,
    seed_state: SeedState,
) -> dict[str, gpd.GeoDataFrame]:
    """
    Generate response zones/beats for each service.

    Zones are Voronoi partitions around stations within service boundaries.
    """
    rng = seed_state.rng("operational.zones")

    zones = {}

    for service in ["fire", "police", "ems"]:
        service_boundary = _get_boundary(boundaries, service)
        service_stations = stations.get(service)

        if service_boundary is None or service_stations is None or len(service_stations) == 0:
            zones[service] = gpd.GeoDataFrame(
                columns=["geometry", "zone_id", "station_id"], crs=streets.crs
            )
            continue

        zones[service] = _voronoi_zones(
            stations=service_stations,
            boundary=service_boundary,
            service=service,
            spec=spec,
            rng=rng,
        )

    return zones


def _voronoi_zones(
    stations: gpd.GeoDataFrame,
    boundary: gpd.GeoDataFrame,
    service: str,
    spec: TownSpec,
    _rng: np.random.Generator,
) -> gpd.GeoDataFrame:
    """Generate Voronoi zones around stations."""
    from shapely.geometry import MultiPoint
    from shapely.ops import voronoi_diagram

    station_points = [geom for geom in stations.geometry if not geom.is_empty]
    if len(station_points) <= 1:
        # Single station: whole boundary is one zone
        boundary_union = boundary.geometry.unary_union
        return gpd.GeoDataFrame(
            [
                {
                    "NGUID": make_nguid(spec.metadata.nguid_domain, f"{service}_zone", 1),
                    "ZoneName": f"{spec.metadata.municipality} {service.title()} Zone 1",
                    "ZoneNum": f"{service.upper()}-Z1",
                    "StationID": stations.iloc[0].get("StationNum", f"{service.upper()}-01"),
                    "ServiceType": service,
                    "DateUpdate": "2026-01-01",
                    "DataSource": "SYNTHETIC",
                    "Disclaimer": spec.metadata.disclaimer,
                    "geometry": make_valid(boundary_union),
                }
            ],
            crs=stations.crs,
        )

    # Voronoi diagram
    points = MultiPoint([(p.x, p.y) for p in station_points])
    boundary_union = boundary.geometry.unary_union
    voronoi = voronoi_diagram(points, envelope=boundary_union)

    zones = []
    for i, cell in enumerate(voronoi.geoms):
        cell = cell.intersection(boundary_union)
        if cell.is_empty or cell.area < 1000:
            continue

        zones.append(
            {
                "NGUID": make_nguid(spec.metadata.nguid_domain, f"{service}_zone", i + 1),
                "ZoneName": f"{spec.metadata.municipality} {service.title()} Zone {i + 1}",
                "ZoneNum": f"{service.upper()}-Z{i + 1}",
                "StationID": stations.iloc[i % len(stations)].get(
                    "StationNum", f"{service.upper()}-01"
                ),
                "ServiceType": service,
                "DateUpdate": "2026-01-01",
                "DataSource": "SYNTHETIC",
                "Disclaimer": spec.metadata.disclaimer,
                "geometry": make_valid(cell),
            }
        )

    return gpd.GeoDataFrame(zones, crs=stations.crs)


def generate_run_cards(
    spec: TownSpec,
    zones: dict[str, gpd.GeoDataFrame],
    stations: dict[str, gpd.GeoDataFrame],
    seed_state: SeedState,
) -> dict[str, gpd.GeoDataFrame]:
    """
    Generate run cards (zone → apparatus dispatch rules).

    Simple implementation: each zone maps to its station's apparatus
    plus mutual aid from adjacent zones.
    """
    rng = seed_state.rng("operational.run_cards")

    run_cards = {}

    for service in ["fire", "police", "ems"]:
        service_zones = zones.get(service)
        service_stations = stations.get(service)

        if service_zones is None or service_stations is None or len(service_zones) == 0:
            run_cards[service] = gpd.GeoDataFrame()
            continue

        records = []
        for _, zone in service_zones.iterrows():
            station_id = zone.get("StationID", "")
            station = service_stations[service_stations.get("StationNum", "") == station_id]

            apparatus = station.iloc[0].get("Apparatus", "") if len(station) > 0 else ""

            # First due
            records.append(
                {
                    "NGUID": make_nguid(
                        spec.metadata.nguid_domain, f"{service}_runcard", len(records) + 1
                    ),
                    "ZoneID": zone.get("ZoneNum", ""),
                    "AlarmLevel": 1,
                    "Apparatus": apparatus,
                    "StationID": station_id,
                    "ServiceType": service,
                    "Order": 1,
                    "DateUpdate": "2026-01-01",
                    "DataSource": "SYNTHETIC",
                    "Disclaimer": spec.metadata.disclaimer,
                }
            )

            # Second due (mutual aid from adjacent zone)
            if rng.random() < 0.7:
                other_zones = service_zones[
                    service_zones.get("ZoneNum", "") != zone.get("ZoneNum", "")
                ]
                if len(other_zones) > 0:
                    other = other_zones.iloc[rng.integers(len(other_zones))]
                    other_station = other.get("StationID", "")
                    other_apparatus = ""
                    other_station_row = service_stations[
                        service_stations.get("StationNum", "") == other_station
                    ]
                    if len(other_station_row) > 0:
                        other_apparatus = other_station_row.iloc[0].get("Apparatus", "")

                    records.append(
                        {
                            "NGUID": make_nguid(
                                spec.metadata.nguid_domain, f"{service}_runcard", len(records) + 1
                            ),
                            "ZoneID": zone.get("ZoneNum", ""),
                            "AlarmLevel": 2,
                            "Apparatus": other_apparatus,
                            "StationID": other_station,
                            "ServiceType": service,
                            "Order": 2,
                            "DateUpdate": "2026-01-01",
                            "DataSource": "SYNTHETIC",
                            "Disclaimer": spec.metadata.disclaimer,
                        }
                    )

        run_cards[service] = gpd.GeoDataFrame(records) if records else gpd.GeoDataFrame()

    return run_cards


# ------------------------------------------------------------------
# Engineering layers (hydrants, signals, driveways, contours)
# ------------------------------------------------------------------


def generate_hydrants(
    spec: TownSpec,
    streets: gpd.GeoDataFrame,
    seed_state: SeedState,
) -> gpd.GeoDataFrame:
    """
    Generate fire hydrant points along streets.

    Urban spacing: 300-500 ft (~90-150m) between hydrants.
    Rural spacing: wider, based on road class.
    """
    rng = seed_state.rng("operational.hydrants")
    hydrants = []

    if len(streets) == 0:
        return gpd.GeoDataFrame(
            columns=["geometry", "HydrantID", "HydrantType", "FlowRate", "geometry"],
            crs=streets.crs,
        )

    for _, street in streets.iterrows():
        geom = street.geometry
        if geom.is_empty or geom.geom_type not in ("LineString", "MultiLineString"):
            continue

        # Determine spacing based on road class
        road_class = street.get("RoadClass", "LO")
        if road_class in ("I", "US", "SH"):
            spacing_m = 90.0  # urban arterial: ~300 ft
        elif road_class == "CO":
            spacing_m = 150.0  # collector: ~500 ft
        else:
            spacing_m = 300.0  # local: ~1000 ft

        coords = list(geom.coords) if geom.geom_type == "LineString" else []
        if len(coords) < 2:
            continue

        total_length = geom.length
        n_hydrants = max(1, int(total_length / spacing_m))

        for i in range(n_hydrants):
            frac = (i + 0.5) / n_hydrants
            try:
                pt = geom.interpolate(frac, normalized=True)
            except Exception:
                continue

            hydrant_type = rng.choice(["HYDRANT", "STANDPIPE"], p=[0.9, 0.1])
            flow_rate = rng.choice([500, 1000, 1500, 2000, 2500])  # gpm

            hydrants.append(
                {
                    "HydrantID": f"HYD{rng.integers(1, 999999):06d}",
                    "HydrantType": hydrant_type,
                    "FlowRate": flow_rate,
                    "DateUpdate": "2026-01-01",
                    "DataSource": "SYNTHETIC",
                    "Disclaimer": spec.metadata.disclaimer,
                    "geometry": pt,
                }
            )

    if not hydrants:
        return gpd.GeoDataFrame(
            columns=["geometry", "HydrantID", "HydrantType", "FlowRate"], crs=streets.crs
        )

    return gpd.GeoDataFrame(hydrants, crs=streets.crs)


def generate_traffic_signals(
    spec: TownSpec,
    streets: gpd.GeoDataFrame,
    seed_state: SeedState,
) -> gpd.GeoDataFrame:
    """
    Generate traffic signal points at intersections.

    Urban: ~1 signalized intersection per 1.2 street segments.
    """
    rng = seed_state.rng("operational.signals")
    signals = []

    if len(streets) == 0:
        return gpd.GeoDataFrame(
            columns=["geometry", "SignalID", "SignalType", "Location"], crs=streets.crs
        )

    # Collect all intersection points (endpoints shared by multiple streets)
    from collections import Counter

    all_coords = []
    for geom in streets.geometry:
        if geom.is_empty or geom.geom_type not in ("LineString", "MultiLineString"):
            continue
        coords = list(geom.coords) if geom.geom_type == "LineString" else []
        all_coords.extend(coords)

    coord_counts = Counter((round(c[0], 3), round(c[1], 3)) for c in all_coords)
    intersections = [Point(c[0], c[1]) for c, count in coord_counts.items() if count > 1]

    # Only signalize a fraction of intersections
    n_signals = max(1, int(len(intersections) * 0.25))
    selected = (
        rng.choice(intersections, size=min(n_signals, len(intersections)), replace=False)
        if intersections
        else []
    )

    for pt in selected:
        signal_type = rng.choice(
            ["TRAFFIC SIGNAL", "PEDESTRIAN SIGNAL", "TRAFFIC POLE"], p=[0.7, 0.2, 0.1]
        )
        location = f"Intersection at {pt.x:.1f}, {pt.y:.1f}"

        signals.append(
            {
                "SignalID": f"SIG{rng.integers(1, 999999):06d}",
                "SignalType": signal_type,
                "Location": location,
                "DateUpdate": "2026-01-01",
                "DataSource": "SYNTHETIC",
                "Disclaimer": spec.metadata.disclaimer,
                "geometry": pt,
            }
        )

    if not signals:
        return gpd.GeoDataFrame(
            columns=["geometry", "SignalID", "SignalType", "Location"], crs=streets.crs
        )

    return gpd.GeoDataFrame(signals, crs=streets.crs)


def generate_driveways(
    spec: TownSpec,
    parcels: gpd.GeoDataFrame,
    streets: gpd.GeoDataFrame,
    seed_state: SeedState,
) -> gpd.GeoDataFrame:
    """
    Generate driveway polygons connecting parcels to streets.

    96% paved, 4% unpaved. Named vs. unnamed. On-street vs. off-street parking.
    """
    rng = seed_state.rng("operational.driveways")
    driveways = []

    if parcels is None or len(parcels) == 0 or len(streets) == 0:
        return gpd.GeoDataFrame(
            columns=["geometry", "Surface", "Named", "Parking"], crs=streets.crs
        )

    street_union = streets.geometry.unary_union

    for _, parcel in parcels.iterrows():
        geom = parcel.geometry
        if geom.is_empty:
            continue

        # Find nearest street edge
        nearest = street_union.interpolate(street_union.project(geom.centroid), normalized=False)

        # Create a small driveway polygon from parcel edge to street
        parcel_centroid = geom.centroid
        dx = nearest.x - parcel_centroid.x
        dy = nearest.y - parcel_centroid.y
        dist = (dx**2 + dy**2) ** 0.5

        if dist < 10:  # Too close, skip
            continue

        # Driveway width ~10-20 ft (3-6 m)
        width = rng.uniform(3.0, 6.0)
        perp_dx = -dy / dist * width / 2
        perp_dy = dx / dist * width / 2

        driveway_coords = [
            (parcel_centroid.x - perp_dx, parcel_centroid.y - perp_dy),
            (parcel_centroid.x + perp_dx, parcel_centroid.y + perp_dy),
            (nearest.x + perp_dx, nearest.y + perp_dy),
            (nearest.x - perp_dx, nearest.y - perp_dy),
        ]
        driveway_geom = Polygon(driveway_coords)

        surface = rng.choice(["Paved", "Unpaved"], p=[0.96, 0.04])
        named = rng.choice([True, False], p=[0.3, 0.7])
        parking = rng.choice(["On Street", "Off Street", "N/A"], p=[0.4, 0.5, 0.1])

        driveways.append(
            {
                "DrivewayID": f"DW{rng.integers(1, 999999):06d}",
                "Surface": surface,
                "Named": named,
                "Parking": parking,
                "DateUpdate": "2026-01-01",
                "DataSource": "SYNTHETIC",
                "Disclaimer": spec.metadata.disclaimer,
                "geometry": driveway_geom,
            }
        )

    if not driveways:
        return gpd.GeoDataFrame(
            columns=["geometry", "Surface", "Named", "Parking"], crs=streets.crs
        )

    return gpd.GeoDataFrame(driveways, crs=streets.crs)


def generate_contours(
    spec: TownSpec,
    seed_state: SeedState,
    interval_ft: float = 10.0,
) -> gpd.GeoDataFrame:
    """
    Generate topographic contour lines from terrain DEM.

    Major contours at 10-ft intervals, minor at 2-ft intervals.
    Elevation range 0-280 ft (Alexandria, VA reference).
    """
    rng = seed_state.rng("operational.contours")
    contours = []

    extent = spec.extent
    min_elev = 0
    max_elev = 280

    # Generate contour lines at intervals
    for elev in range(min_elev, max_elev + 1, int(interval_ft)):
        # Create a synthetic contour as a slightly irregular closed loop
        # around the center of the extent
        cx = (extent.minx + extent.maxx) / 2
        cy = (extent.miny + extent.maxy) / 2
        radius = min(extent.width, extent.height) / 4 * (elev / max_elev + 0.1)

        n_pts = 32
        coords = []
        for i in range(n_pts):
            angle = 2 * 3.14159 * i / n_pts
            r = radius * (1 + 0.1 * rng.random())
            x = cx + r * np.cos(angle)
            y = cy + r * np.sin(angle)
            coords.append((x, y))
        coords.append(coords[0])  # Close the loop

        contour_geom = LineString(coords)

        contours.append(
            {
                "ContourID": f"CON{rng.integers(1, 999999):06d}",
                "Elevation": float(elev),
                "ContourType": "MAJOR" if elev % 20 == 0 else "MINOR",
                "DateUpdate": "2026-01-01",
                "DataSource": "SYNTHETIC",
                "Disclaimer": spec.metadata.disclaimer,
                "geometry": contour_geom,
            }
        )

    if not contours:
        return gpd.GeoDataFrame(columns=["geometry", "Elevation", "ContourType"], crs="EPSG:4326")

    return gpd.GeoDataFrame(contours, crs="EPSG:4326")


def generate_all_operational(
    spec: TownSpec,
    streets: gpd.GeoDataFrame,
    boundaries: dict[str, gpd.GeoDataFrame],
    seed_state: SeedState,
) -> dict[str, gpd.GeoDataFrame]:
    """Generate all operational layers."""
    stations = generate_stations(spec, streets, boundaries, seed_state)
    zones = generate_response_zones(spec, boundaries, stations, streets, seed_state)
    run_cards = generate_run_cards(spec, zones, stations, seed_state)

    # Engineering layers
    hydrants = generate_hydrants(spec, streets, seed_state)
    signals = generate_traffic_signals(spec, streets, seed_state)
    driveways = generate_driveways(spec, parcels=None, streets=streets, seed_state=seed_state)
    contours = generate_contours(spec, seed_state)

    return {
        **stations,
        **zones,
        **run_cards,
        "FireHydrantPoint": hydrants,
        "TrafficSignalPoint": signals,
        "DrivewayPolygon": driveways,
        "ContourLine": contours,
    }
