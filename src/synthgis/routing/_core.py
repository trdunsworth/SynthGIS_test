"""
Routing and travel-time network for dispatch simulation.

Builds NetworkX graph from streets with travel-time weights,
exports to pgRouting format, and provides routing functions.

Supports:
- Vehicle routing with turn restrictions
- Multimodal profiles (vehicle, pedestrian, bicycle)
- Traffic simulation (time-dependent speeds)
- pgRouting export
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

import geopandas as gpd
import networkx as nx
import numpy as np
from shapely.geometry import Point

from ..config import TownSpec
from ..seeding import SeedState
from ..streets.generator import StreetNetwork


class TravelMode(StrEnum):
    """Supported travel modes for multimodal routing."""

    VEHICLE = "vehicle"
    PEDESTRIAN = "pedestrian"
    BICYCLE = "bicycle"
    EMERGENCY = "emergency"  # Lights & sirens


@dataclass(slots=True)
class TravelProfile:
    """Travel mode profile with speed and accessibility settings."""

    mode: TravelMode
    max_speed_mph: float
    default_speed_mph: float
    speed_factor: float  # Multiplier on posted speed
    allowed_road_classes: list[str]
    forbidden_road_classes: list[str]
    turn_penalty_multiplier: float
    can_use_oneway_reverse: bool = False
    sidewalk_buffer_m: float = 0  # For pedestrian routing
    bike_lane_preference: float = 1.0  # Preference for bike lanes


# Default travel profiles
DEFAULT_PROFILES = {
    TravelMode.VEHICLE: TravelProfile(
        mode=TravelMode.VEHICLE,
        max_speed_mph=75,
        default_speed_mph=25,
        speed_factor=1.0,
        allowed_road_classes=[
            "PRIMARY",
            "SECONDARY",
            "LOCAL",
            "PRIVATE",
            "RAMP",
            "SERVICE",
            "ALLEY",
        ],
        forbidden_road_classes=["WALKWAY", "TRAIL", "PARKING_LOT"],
        turn_penalty_multiplier=1.0,
    ),
    TravelMode.PEDESTRIAN: TravelProfile(
        mode=TravelMode.PEDESTRIAN,
        max_speed_mph=4.5,  # ~2 m/s walking
        default_speed_mph=3.0,
        speed_factor=0.1,
        allowed_road_classes=["LOCAL", "SERVICE", "ALLEY", "WALKWAY", "TRAIL", "PRIVATE"],
        forbidden_road_classes=["PRIMARY", "SECONDARY", "RAMP", "INTERSTATE"],
        turn_penalty_multiplier=0.1,  # Negligible for pedestrians
        sidewalk_buffer_m=2.0,
    ),
    TravelMode.BICYCLE: TravelProfile(
        mode=TravelMode.BICYCLE,
        max_speed_mph=20,
        default_speed_mph=12,
        speed_factor=0.5,
        allowed_road_classes=[
            "PRIMARY",
            "SECONDARY",
            "LOCAL",
            "SERVICE",
            "RAMP",
            "PRIVATE",
            "ALLEY",
            "TRAIL",
        ],
        forbidden_road_classes=["INTERSTATE", "FREEWAY"],
        turn_penalty_multiplier=0.5,
        bike_lane_preference=1.5,
    ),
    TravelMode.EMERGENCY: TravelProfile(
        mode=TravelMode.EMERGENCY,
        max_speed_mph=70,
        default_speed_mph=35,
        speed_factor=1.5,  # Emergency vehicles exceed posted
        allowed_road_classes=[
            "PRIMARY",
            "SECONDARY",
            "LOCAL",
            "PRIVATE",
            "RAMP",
            "SERVICE",
            "ALLEY",
        ],
        forbidden_road_classes=["WALKWAY", "TRAIL", "PARKING_LOT"],
        turn_penalty_multiplier=0.5,  # Less penalty for emergency
        can_use_oneway_reverse=True,  # Can go against one-way with sirens
    ),
}


def build_routing_graph(
    street_network: StreetNetwork,
    _spec: TownSpec,
    _seed_state: SeedState,
    profiles: dict[TravelMode, TravelProfile] | None = None,
) -> nx.MultiDiGraph:
    """
    Build directed routing graph from street network.

    Adds travel-time weights based on speed limit, road class,
    one-way restrictions, and turn penalties.

    Args:
        street_network: StreetNetwork with combined streets and primal graph
        spec: TownSpec with street hierarchy and speed limits
        seed_state: SeedState for reproducible generation
        profiles: Optional dict of TravelMode -> TravelProfile for multimodal support

    Returns:
        Directed multigraph with travel-time weights per mode
    """
    if profiles is None:
        profiles = DEFAULT_PROFILES

    # Start with primal graph (intersections = nodes, segments = edges)
    graph = street_network.graph.copy()

    # Convert to directed graph with travel-time weights per mode
    digraph = nx.MultiDiGraph()

    # Add nodes with coordinates
    for node, data in graph.nodes(data=True):
        # momepy may already include x/y in node data; avoid conflicts
        node_data = dict(data)
        node_data.pop("x", None)
        node_data.pop("y", None)
        digraph.add_node(node, x=node[0], y=node[1], **node_data)

    # Add edges with travel-time attributes per mode
    for u, v, key, data in graph.edges(keys=True, data=True):
        length = data.get("length", 0)  # meters
        if not length and data.get("geometry") is not None:
            # momepy primal graphs carry geometry but no precomputed length
            length = data["geometry"].length
        if length <= 0:
            continue

        # Get street attributes
        speed_mph = data.get("SpeedLimit", 25)
        road_class = data.get("RoadClass", "LOCAL").upper()
        one_way = data.get("OneWay", "B")
        lanes = data.get("Lanes", 2)
        surface = data.get("Surface", "PAVED")

        # Road segment geometry
        data.get("geometry")

        # Add directed edges per travel mode
        for mode, profile in profiles.items():
            # Check if this mode can use this road class
            if road_class in profile.forbidden_road_classes:
                continue
            if profile.allowed_road_classes and road_class not in profile.allowed_road_classes:
                continue

            # Effective speed for this mode
            effective_speed_mph = min(speed_mph * profile.speed_factor, profile.max_speed_mph)
            if effective_speed_mph < 0.1:
                effective_speed_mph = profile.default_speed_mph * profile.speed_factor

            speed_ms = effective_speed_mph * 0.44704
            travel_time = length / max(speed_ms, 0.1)

            # Turn penalty (will be added later per intersection)
            base_turn_penalty = 5 * profile.turn_penalty_multiplier

            # Edge attributes per mode
            edge_attrs = {
                "length": length,
                f"travel_time_{mode.value}": travel_time,
                f"speed_mph_{mode.value}": effective_speed_mph,
                "road_class": road_class,
                "lanes": lanes,
                "one_way": one_way,
                "surface": surface,
                f"turn_penalty_{mode.value}": base_turn_penalty,
                "mode": mode.value,
            }

            # Determine directionality based on one-way and mode
            # For emergency, can go against one-way
            can_go_forward = (one_way in ["B", "FT"]) or (
                profile.can_use_oneway_reverse and one_way == "TF"
            )
            can_go_reverse = (one_way in ["B", "TF"]) or (
                profile.can_use_oneway_reverse and one_way == "FT"
            )

            # Add edges with mode-specific key
            mode_key = f"{key}_{mode.value}"

            if can_go_forward:
                digraph.add_edge(u, v, key=mode_key, **edge_attrs)
            if can_go_reverse:
                digraph.add_edge(v, u, key=mode_key, **edge_attrs)

    # Add turn penalties at intersections per mode
    _add_turn_penalties(digraph, profiles)

    return digraph


def _add_turn_penalties(graph: nx.MultiDiGraph, profiles: dict[TravelMode, TravelProfile]) -> None:
    """
    Add turn penalty costs to edges based on angle change and travel mode.

    Implements proper turn restriction modeling:
    - Calculates angle between incoming and outgoing edges
    - Applies mode-specific penalties
    - Stores penalties on edges for pathfinding
    """
    # For each node with degree > 2 (intersection)
    for node in graph.nodes():
        in_edges = list(graph.in_edges(node, keys=True, data=True))
        out_edges = list(graph.out_edges(node, keys=True, data=True))

        if not in_edges or not out_edges:
            continue

        # Precompute incoming vectors
        in_vectors = {}
        for u, _, in_key, _in_data in in_edges:
            if u == node:
                continue
            v1 = (node[0] - u[0], node[1] - u[1])
            norm1 = np.hypot(v1[0], v1[1])
            if norm1 > 0:
                in_vectors[(u, in_key)] = (v1[0] / norm1, v1[1] / norm1)

        # Precompute outgoing vectors
        out_vectors = {}
        for _, w, out_key, _out_data in out_edges:
            if w == node:
                continue
            v2 = (w[0] - node[0], w[1] - node[1])
            norm2 = np.hypot(v2[0], v2[1])
            if norm2 > 0:
                out_vectors[(w, out_key)] = (v2[0] / norm2, v2[1] / norm2)

        # Calculate penalties for each turn
        for (u, in_key), v1_unit in in_vectors.items():
            for (w, out_key), v2_unit in out_vectors.items():
                if u == w:  # U-turn
                    base_penalty = 30  # seconds
                else:
                    # Angle between vectors (dot product of unit vectors)
                    cos_angle = v1_unit[0] * v2_unit[0] + v1_unit[1] * v2_unit[1]
                    cos_angle = np.clip(cos_angle, -1, 1)
                    angle = np.arccos(cos_angle) * 180 / np.pi

                    # Penalty based on angle (standard traffic engineering)
                    if angle < 30:  # Slight turn
                        base_penalty = 2
                    elif angle < 90:  # Right turn (in right-hand traffic)
                        base_penalty = 5
                    elif angle < 150:  # Left turn
                        base_penalty = 10
                    else:  # Near U-turn
                        base_penalty = 20

                # Apply mode-specific multiplier
                for mode, profile in profiles.items():
                    # Find the actual edge keys in the graph
                    # Since we use mode_key as the key, we need to match
                    for _, _, edge_key, edge_data in graph.in_edges(node, keys=True, data=True):
                        if edge_key == in_key and edge_data.get("mode") == mode.value:
                            in_actual_key = edge_key
                            break
                    else:
                        in_actual_key = None

                    for _, _, edge_key, edge_data in graph.out_edges(node, keys=True, data=True):
                        if edge_key == out_key and edge_data.get("mode") == mode.value:
                            out_actual_key = edge_key
                            break
                    else:
                        out_actual_key = None

                    if in_actual_key and out_actual_key:
                        penalty = base_penalty * profile.turn_penalty_multiplier
                        # Store on the out-edge (applied when traversing u->node->w)
                        edge_data = graph.get_edge_data(node, w, key=out_actual_key)
                        if edge_data:
                            # Add to existing turn penalty or create
                            existing = edge_data.get(f"turn_penalty_{mode.value}", 0)
                            edge_data[f"turn_penalty_{mode.value}"] = max(existing, penalty)

    # For edges not involved in turns (dead-ends, etc.), ensure they have a turn penalty
    for mode, profile in profiles.items():
        for _u, _v, _key, data in graph.edges(keys=True, data=True):
            if data.get("mode") == mode.value:
                penalty_key = f"turn_penalty_{mode.value}"
                if penalty_key not in data:
                    data[penalty_key] = 5 * profile.turn_penalty_multiplier


def shortest_path(
    graph: nx.MultiDiGraph,
    origin: Point,
    destination: Point,
    weight: str = "travel_time_vehicle",
    _mode: TravelMode = TravelMode.VEHICLE,
    max_snap_distance: float | None = None,
) -> tuple[list[tuple[float, float]], float] | None:
    """
    Find shortest path between two points.

    Returns (path_coords, total_cost) or None if no path — including when
    either point is implausibly far from the network (snapping a point a
    million units away to the nearest node would fabricate a route).
    ``max_snap_distance`` is in CRS units; when None it defaults to 5% of
    the graph's bounding-box diagonal.

    Args:
        graph: Routing graph with multimodal edges
        origin: Origin point
        destination: Destination point
        weight: Edge weight attribute to use (e.g., "travel_time_vehicle")
        mode: Travel mode for pathfinding
        max_snap_distance: Maximum snap distance in CRS units

    Returns:
        (path_coords, total_cost) or None if no path
    """
    # Find nearest graph nodes
    origin_node = _nearest_node(graph, origin)
    dest_node = _nearest_node(graph, destination)

    if origin_node is None or dest_node is None:
        return None

    if max_snap_distance is None:
        xs = [n[0] for n in graph.nodes()]
        ys = [n[1] for n in graph.nodes()]
        diag = float(np.hypot(max(xs) - min(xs), max(ys) - min(ys))) if xs else 0.0
        max_snap_distance = diag * 0.05
    for pt, node in ((origin, origin_node), (destination, dest_node)):
        if float(np.hypot(pt.x - node[0], pt.y - node[1])) > max_snap_distance:
            return None

    try:
        path = nx.shortest_path(graph, origin_node, dest_node, weight=weight)
        cost = nx.shortest_path_length(graph, origin_node, dest_node, weight=weight)

        # Convert to coordinates
        coords = list(path)
    except nx.NetworkXNoPath:
        return None
    else:
        return coords, cost


def _nearest_node(graph: nx.MultiDiGraph, point: Point) -> tuple[float, float] | None:
    """Find nearest graph node to a point."""
    if len(graph) == 0:
        return None

    min_dist = float("inf")
    nearest = None

    for node in graph.nodes():
        dist = (node[0] - point.x) ** 2 + (node[1] - point.y) ** 2
        if dist < min_dist:
            min_dist = dist
            nearest = node

    return nearest


def drive_time_isochrone(
    graph: nx.MultiDiGraph,
    origin: Point,
    max_time_seconds: float,
    weight: str = "travel_time_vehicle",
    _mode: TravelMode = TravelMode.VEHICLE,
) -> list[tuple[float, float]]:
    """
    Compute drive-time isochrone (reachable nodes within time).

    Returns list of node coordinates within time threshold.

    Args:
        graph: Routing graph with multimodal edges
        origin: Origin point
        max_time_seconds: Maximum travel time
        weight: Edge weight attribute
        mode: Travel mode for isochrone

    Returns:
        List of node coordinates within time threshold
    """
    origin_node = _nearest_node(graph, origin)
    if origin_node is None:
        return []

    # Use Dijkstra to find all nodes within time
    lengths = nx.single_source_dijkstra_path_length(
        graph, origin_node, cutoff=max_time_seconds, weight=weight
    )

    return list(lengths.keys())


def export_pgrouting_sql(
    graph: nx.MultiDiGraph,
    spec: TownSpec,
    output_path: str,
) -> None:
    """
    Export routing graph to pgRouting-compatible SQL.

    Creates tables: vertices, edges with pgRouting schema.
    """
    # Stamp geometries with the town's projected CRS (was hardcoded 3857)
    srid = 3857
    projected = getattr(spec.crs, "projected", "") or ""
    if projected.upper().startswith("EPSG:"):
        try:
            srid = int(projected.split(":", 1)[1])
        except ValueError:
            srid = 3857

    lines = []
    lines.append("-- pgRouting export for SynthGIS")
    gen_date = (
        spec.metadata.generation_date if hasattr(spec.metadata, "generation_date") else "2026-01-01"
    )
    lines.append(f"-- Generated: {gen_date}")
    lines.append(f"-- CRS: {projected} (SRID {srid})")
    lines.append("")
    lines.append("-- Vertices table")
    lines.append("CREATE TABLE routing_vertices (")
    lines.append("    id BIGSERIAL PRIMARY KEY,")
    lines.append(f"    geom GEOMETRY(Point, {srid}),")
    lines.append("    x DOUBLE PRECISION,")
    lines.append("    y DOUBLE PRECISION")
    lines.append(");")
    lines.append("")
    lines.append("-- Edges table")
    lines.append("CREATE TABLE routing_edges (")
    lines.append("    id BIGSERIAL PRIMARY KEY,")
    lines.append("    source BIGINT REFERENCES routing_vertices(id),")
    lines.append("    target BIGINT REFERENCES routing_vertices(id),")
    lines.append("    cost DOUBLE PRECISION,  -- travel_time")
    lines.append("    reverse_cost DOUBLE PRECISION,")
    lines.append("    length DOUBLE PRECISION,")
    lines.append("    speed_mph INTEGER,")
    lines.append("    road_class VARCHAR(10),")
    lines.append("    lanes INTEGER,")
    lines.append("    one_way VARCHAR(2),")
    lines.append(f"    geom GEOMETRY(LineString, {srid})")
    lines.append(");")
    lines.append("")

    # Map nodes to IDs
    node_to_id = {node: i + 1 for i, node in enumerate(graph.nodes())}

    # Insert vertices
    for node, nid in node_to_id.items():
        x, y = node
        lines.append(
            f"INSERT INTO routing_vertices (id, geom, x, y) VALUES ({nid}, "
            f"ST_SetSRID(ST_MakePoint({x}, {y}), {srid}), {x}, {y});"
        )

    lines.append("")

    # Insert edges
    edge_id = 1
    for u, v, _key, data in graph.edges(keys=True, data=True):
        source_id = node_to_id[u]
        target_id = node_to_id[v]
        cost = data.get("travel_time", 0)
        rev_cost = cost  # Simplified: same both ways unless one-way
        length = data.get("length", 0)
        speed = data.get("speed_mph", 25)
        road_class = data.get("road_class", "LO")
        lanes = data.get("lanes", 2)
        one_way = data.get("one_way", "B")

        # Geometry
        coords = f"ST_MakeLine(ST_MakePoint({u[0]}, {u[1]}), ST_MakePoint({v[0]}, {v[1]}))"

        lines.append(
            f"INSERT INTO routing_edges (id, source, target, cost, reverse_cost, "
            f"length, speed_mph, road_class, lanes, one_way, geom) "
            f"VALUES ({edge_id}, {source_id}, {target_id}, {cost}, {rev_cost}, "
            f"{length}, {speed}, '{road_class}', {lanes}, '{one_way}', "
            f"ST_SetSRID({coords}, {srid}));"
        )
        edge_id += 1

    lines.append("")
    lines.append("-- Indexes")
    lines.append("CREATE INDEX idx_routing_vertices_geom ON routing_vertices USING GIST (geom);")
    lines.append("CREATE INDEX idx_routing_edges_geom ON routing_edges USING GIST (geom);")
    lines.append("CREATE INDEX idx_routing_edges_source ON routing_edges (source);")
    lines.append("CREATE INDEX idx_routing_edges_target ON routing_edges (target);")

    with open(output_path, "w") as f:
        f.write("\n".join(lines))


def compute_response_times(
    graph: nx.MultiDiGraph,
    stations: gpd.GeoDataFrame,
    incidents: gpd.GeoDataFrame,
) -> gpd.GeoDataFrame:
    """
    Compute response times from stations to incidents.

    Returns incidents with added response_time_minutes and assigned_station columns.
    """
    incidents = incidents.copy()
    incidents["response_time_min"] = np.inf
    incidents["assigned_station"] = None

    station_nodes = {}
    for _, station in stations.iterrows():
        node = _nearest_node(graph, station.geometry)
        if node:
            station_nodes[station.get("StationNum", station.get("NGUID", ""))] = node

    for idx, incident in incidents.iterrows():
        best_time = np.inf
        best_station = None

        for station_id, station_node in station_nodes.items():
            try:
                time = nx.shortest_path_length(
                    graph,
                    station_node,
                    _nearest_node(graph, incident.geometry),
                    weight="travel_time",
                )
                if time < best_time:
                    best_time = time
                    best_station = station_id
            except (nx.NetworkXNoPath, TypeError):
                continue

        if best_time < np.inf:
            incidents.at[idx, "response_time_min"] = best_time / 60.0
            incidents.at[idx, "assigned_station"] = best_station

    return incidents
