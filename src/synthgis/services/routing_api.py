"""
FastAPI-based routing service for SynthGIS.

Provides REST endpoints for:
- Point-to-point routing (shortest path, travel time)
- Drive-time isochrones
- Nearest station/facility lookup
- Network statistics

Uses NetworkX graph built from SynthGIS street network.
"""

from __future__ import annotations

import pickle
from enum import StrEnum
from pathlib import Path
from typing import Literal

import geopandas as gpd
import networkx as nx
from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel, Field
from shapely.geometry import LineString, Point, mapping

from ..config import TownSpec
from ..routing import (
    DEFAULT_PROFILES,
    build_routing_graph,
    drive_time_isochrone,
    shortest_path,
)
from ..routing.traffic import (
    DEFAULT_TRAFFIC_PROFILES,
)
from ..streets.generator import StreetNetwork

# ─── Request/Response Models ────────────────────────────────────────


class Coordinate(BaseModel):
    """A 2D point in the town's projected CRS.

    Attributes:
        x: X coordinate in projected CRS.
        y: Y coordinate in projected CRS.
    """

    x: float = Field(..., description="X coordinate in projected CRS")
    y: float = Field(..., description="Y coordinate in projected CRS")

    def to_point(self) -> Point:
        """Convert to a Shapely Point."""
        return Point(self.x, self.y)


class TravelMode(StrEnum):
    """Supported travel modes for routing.

    VEHICLE: Motor vehicle routing.
    PEDESTRIAN: Walking.
    BICYCLE: Bicycling.
    EMERGENCY: Emergency vehicle routing.
    """

    VEHICLE = "vehicle"
    PEDESTRIAN = "pedestrian"
    BICYCLE = "bicycle"
    EMERGENCY = "emergency"


class RouteRequest(BaseModel):
    """Request for a route between two points.

    Attributes:
        origin: Origin coordinate.
        destination: Destination coordinate.
        mode: Travel mode for routing.
        weight: Edge weight metric ('travel_time' or 'length').
    """

    origin: Coordinate
    destination: Coordinate
    mode: TravelMode = TravelMode.VEHICLE
    weight: Literal["travel_time", "length"] = "travel_time"


class RouteResponse(BaseModel):
    """Response containing a computed route.

    Attributes:
        path: List of [x, y] coordinate pairs along the route.
        distance_m: Total path length in meters.
        time_seconds: Total travel time in seconds.
        geometry: GeoJSON LineString geometry.
        weight_used: The weight metric used.
        mode: The travel mode used.
    """

    path: list[list[float]] = Field(..., description="List of [x, y] coordinates")
    distance_m: float = Field(..., description="Total path length in meters")
    time_seconds: float = Field(..., description="Total travel time in seconds")
    geometry: dict = Field(..., description="GeoJSON LineString geometry")
    weight_used: str
    mode: TravelMode


class IsochroneRequest(BaseModel):
    """Request for an isochrone (reachable area) from an origin.

    Attributes:
        origin: Origin coordinate.
        max_time_seconds: Maximum travel time in seconds.
        mode: Travel mode for routing.
        weight: Edge weight metric ('travel_time' or 'length').
    """

    origin: Coordinate
    max_time_seconds: float = Field(..., description="Maximum travel time in seconds")
    mode: TravelMode = TravelMode.VEHICLE
    weight: Literal["travel_time", "length"] = "travel_time"


class IsochroneResponse(BaseModel):
    """Response containing an isochrone (reachable area).

    Attributes:
        reachable_nodes: List of [x, y] coordinates of reachable nodes.
        geometry: GeoJSON Polygon (convex hull of reachable area).
        max_time_seconds: The maximum travel time used.
        node_count: Number of reachable nodes.
        mode: The travel mode used.
    """

    reachable_nodes: list[list[float]] = Field(..., description="Node coordinates within time")
    geometry: dict = Field(..., description="GeoJSON Polygon (convex hull of reachable area)")
    max_time_seconds: float
    node_count: int
    mode: TravelMode


class NearestFacilityRequest(BaseModel):
    """Request for nearest facility lookup.

    Attributes:
        origin: Origin coordinate.
        facility_type: Type of facility to search for.
        mode: Travel mode for distance calculation.
        max_results: Maximum number of results to return.
    """

    origin: Coordinate
    facility_type: Literal["fire", "police", "ems", "hospital", "all"] = "all"
    mode: TravelMode = TravelMode.EMERGENCY
    max_results: int = 5


class FacilityInfo(BaseModel):
    """Information about a facility (station, hospital, etc.).

    Attributes:
        facility_id: Unique facility identifier.
        facility_type: Type of facility.
        name: Facility name.
        coordinates: [x, y] coordinates.
        distance_m: Distance from origin in meters.
        travel_time_seconds: Travel time from origin in seconds.
    """

    facility_id: str
    facility_type: str
    name: str
    coordinates: list[float]
    distance_m: float
    travel_time_seconds: float


class NearestFacilityResponse(BaseModel):
    """Response containing nearest facilities.

    Attributes:
        facilities: List of facility info objects.
    """

    facilities: list[FacilityInfo]


class NetworkStatsResponse(BaseModel):
    """Network statistics for the routing graph.

    Attributes:
        nodes: Number of nodes in the graph.
        edges: Number of edges in the graph.
        total_length_km: Total edge length in kilometers.
        connected_components: Number of connected components.
        avg_degree: Average node degree.
        is_connected: Whether the graph is connected.
    """

    nodes: int
    edges: int
    total_length_km: float
    connected_components: int
    avg_degree: float
    is_connected: bool


# ─── Traffic Simulation Models ────────────────────────────────────


class TrafficPattern(StrEnum):
    """Traffic pattern types for scenario simulation.

    FREE_FLOW: Uncongested free-flow speeds.
    MORNING_PEAK: Morning rush hour congestion.
    EVENING_PEAK: Evening rush hour congestion.
    MIDDAY: Midday moderate congestion.
    NIGHT: Nighttime free-flow.
    WEEKEND: Weekend traffic patterns.
    INCIDENT: Incident-based congestion on specific edges.
    """

    FREE_FLOW = "free_flow"
    MORNING_PEAK = "morning_peak"
    EVENING_PEAK = "evening_peak"
    MIDDAY = "midday"
    NIGHT = "night"
    WEEKEND = "weekend"
    INCIDENT = "incident"


class TrafficScenarioRequest(BaseModel):
    """Request to apply a traffic scenario to the routing graph.

    Attributes:
        scenario: Traffic pattern to apply.
        hour: Hour of day (0-23).
        day_type: 'weekday' or 'weekend'.
        incident_edges: List of [u, v, key] edge identifiers for incidents.
    """

    scenario: TrafficPattern = TrafficPattern.FREE_FLOW
    hour: int = Field(8, ge=0, le=23)
    day_type: Literal["weekday", "weekend"] = "weekday"
    incident_edges: list[list[int]] = Field(
        default=[], description="List of [u, v, key] for incidents"
    )


class TrafficScenarioResponse(BaseModel):
    """Response from applying a traffic scenario.

    Attributes:
        scenario: The scenario name applied.
        hour: The hour of day used.
        day_type: The day type used.
        edges_updated: Number of edges modified.
        pattern: The pattern name.
    """

    scenario: str
    hour: int
    day_type: str
    edges_updated: int
    pattern: str


# ─── Application State ────────────────────────────────────────────


class RoutingService:
    """Manages the routing graph and associated data."""

    def __init__(self):
        self.graph: nx.MultiDiGraph | None = None
        self.stations: dict[str, gpd.GeoDataFrame] = {}
        self.street_network: StreetNetwork | None = None
        self.spec: TownSpec | None = None
        self.crs: str | None = None

    def load_from_geopackage(self, gpkg_path: str | Path) -> None:
        """Load routing graph and data from GeoPackage."""
        gpkg_path = Path(gpkg_path)

        # Load streets
        streets = gpd.read_file(gpkg_path, layer="RoadCenterLine")
        self.crs = streets.crs

        # Load stations
        for layer in ["FireStationPoint", "PoliceStationPoint", "EmsStationPoint", "HospitalPoint"]:
            try:
                self.stations[layer] = gpd.read_file(gpkg_path, layer=layer)
            except Exception:
                self.stations[layer] = gpd.GeoDataFrame(columns=["geometry"], crs=self.crs)

        # Build graph
        # Create a minimal StreetNetwork object with a real primal graph
        # (an empty MultiGraph here would produce a 0-node routing graph)
        import momepy

        from ..streets.generator import StreetNetwork

        primal_graph = momepy.gdf_to_nx(streets, approach="primal")
        self.street_network = StreetNetwork(
            arterials=gpd.GeoDataFrame(),
            collectors=gpd.GeoDataFrame(),
            locals=gpd.GeoDataFrame(),
            combined=streets,
            graph=primal_graph,
            blocks=gpd.GeoDataFrame(),
        )

        # Build routing graph
        # Need spec for speed limits, etc. - create minimal one
        self.graph = build_routing_graph(self.street_network, self._minimal_spec(), None)

    def load_from_pickle(self, pickle_path: str | Path) -> None:
        """Load pre-computed graph from pickle file."""
        with open(pickle_path, "rb") as f:
            data = pickle.load(f)
        self.graph = data["graph"]
        self.stations = data.get("stations", {})
        self.crs = data.get("crs")

    def save_pickle(self, pickle_path: str | Path) -> None:
        """Save graph and data to pickle for fast startup."""
        data = {
            "graph": self.graph,
            "stations": self.stations,
            "crs": self.crs,
        }
        with open(pickle_path, "wb") as f:
            pickle.dump(data, f)

    def _minimal_spec(self) -> TownSpec:
        """Create minimal spec for routing (speed limits, etc.)."""
        from ..config import (
            AddressingConfig,
            CRSConfig,
            ExtentConfig,
            HydrologyConfig,
            MetadataConfig,
            OperationalConfig,
            OutputConfig,
            StreetHierarchyConfig,
            StreetHierarchyLevelConfig,
            TownSpec,
            ZoningConfig,
            ZoningTypeConfig,
        )

        return TownSpec(
            metadata=MetadataConfig(),
            crs=CRSConfig(),
            extent=ExtentConfig(minx=0, maxx=10000, miny=0, maxy=10000),
            street_hierarchy=StreetHierarchyConfig(
                arterial=StreetHierarchyLevelConfig(
                    target_length_km=10, spacing_m=500, road_class="SH", speed_mph=45
                ),
                collector=StreetHierarchyLevelConfig(
                    target_length_km=20, spacing_m=200, road_class="CO", speed_mph=35
                ),
                local=StreetHierarchyLevelConfig(
                    target_length_km=50, spacing_m=100, road_class="LO", speed_mph=25
                ),
                cul_de_sac=StreetHierarchyLevelConfig(
                    max_length_m=150, road_class="LO", speed_mph=15
                ),
            ),
            zoning=ZoningConfig(
                residential=ZoningTypeConfig(
                    proportion=0.6,
                    min_parcel_sqm=400,
                    max_parcel_sqm=2000,
                    setback_m=6,
                    building_coverage=0.35,
                    floors=[1, 2],
                ),
                commercial=ZoningTypeConfig(
                    proportion=0.2,
                    min_parcel_sqm=1000,
                    max_parcel_sqm=10000,
                    setback_m=10,
                    building_coverage=0.5,
                    floors=[1, 3],
                ),
                industrial=ZoningTypeConfig(
                    proportion=0.1,
                    min_parcel_sqm=5000,
                    max_parcel_sqm=50000,
                    setback_m=15,
                    building_coverage=0.6,
                    floors=[1, 2],
                ),
                civic=ZoningTypeConfig(
                    proportion=0.1,
                    min_parcel_sqm=2000,
                    max_parcel_sqm=20000,
                    setback_m=10,
                    building_coverage=0.4,
                    floors=[1, 3],
                ),
            ),
            hydrology=HydrologyConfig(),
            addressing=AddressingConfig(),
            operational=OperationalConfig(),
            output=OutputConfig(),
        )

    def is_ready(self) -> bool:
        """Check if the routing service has a loaded graph.

        Returns:
            True if the graph is loaded and has nodes.
        """
        return self.graph is not None and len(self.graph) > 0


# Global service instance
routing_service = RoutingService()


# ─── FastAPI App ──────────────────────────────────────────────────

app = FastAPI(
    title="SynthGIS Routing Service",
    description="REST API for routing on synthetic NG9-1-1 street networks",
    version="0.1.0",
)


def get_service() -> RoutingService:
    """Dependency injection for routing service."""
    if not routing_service.is_ready():
        raise HTTPException(status_code=503, detail="Routing service not initialized")
    return routing_service


@app.on_event("startup")
async def startup_event():
    """Initialize service on startup."""
    # Will be initialized via CLI command or explicit load
    pass


# ─── Health & Info ────────────────────────────────────────────────


@app.get("/health")
def health_check():
    """Return health status of the routing service.

    Returns:
        A dict with status, graph node/edge counts, stations loaded, and CRS.
    """
    return {
        "status": "healthy" if routing_service.is_ready() else "not_ready",
        "graph_nodes": len(routing_service.graph) if routing_service.graph else 0,
        "graph_edges": routing_service.graph.number_of_edges() if routing_service.graph else 0,
        "stations_loaded": {k: len(v) for k, v in routing_service.stations.items()},
        "crs": str(routing_service.crs) if routing_service.crs else None,
    }


@app.get("/stats", response_model=NetworkStatsResponse)
def network_stats(service: RoutingService = Depends(get_service)):
    """Get network topology statistics."""
    graph = service.graph
    total_length = sum(data.get("length", 0) for _, _, data in graph.edges(data=True))

    components = list(nx.weakly_connected_components(graph))
    degrees = [d for _, d in graph.degree()]

    return NetworkStatsResponse(
        nodes=graph.number_of_nodes(),
        edges=graph.number_of_edges(),
        total_length_km=total_length / 1000,
        connected_components=len(components),
        avg_degree=sum(degrees) / len(degrees) if degrees else 0,
        is_connected=len(components) == 1,
    )


# ─── Routing Endpoints ────────────────────────────────────────────


@app.post("/route", response_model=RouteResponse)
def route(request: RouteRequest, service: RoutingService = Depends(get_service)):
    """Calculate shortest path between two points."""
    # Determine weight attribute based on mode
    weight_attr = f"travel_time_{request.mode.value}"

    # Check if weight attribute exists on edges
    sample_edge = next(iter(service.graph.edges(data=True)), None)
    if sample_edge and weight_attr not in sample_edge[2]:
        # Fallback to generic travel_time
        weight_attr = "travel_time_vehicle"

    result = shortest_path(
        service.graph,
        request.origin.to_point(),
        request.destination.to_point(),
        weight_attr,
        mode=request.mode,
    )

    if result is None:
        raise HTTPException(status_code=404, detail="No path found between points")

    coords, cost = result
    line = LineString(coords)

    # Calculate distance
    distance = sum(Point(coords[i]).distance(Point(coords[i + 1])) for i in range(len(coords) - 1))

    return RouteResponse(
        path=coords,
        distance_m=distance,
        time_seconds=cost if "travel_time" in weight_attr else 0,
        geometry=mapping(line),
        weight_used=weight_attr,
        mode=request.mode,
    )


@app.post("/isochrone", response_model=IsochroneResponse)
def isochrone(request: IsochroneRequest, service: RoutingService = Depends(get_service)):
    """Calculate drive-time isochrone (reachable area within time)."""
    # Determine weight attribute based on mode
    weight_attr = f"travel_time_{request.mode.value}"

    # Check if weight attribute exists on edges
    sample_edge = next(iter(service.graph.edges(data=True)), None)
    if sample_edge and weight_attr not in sample_edge[2]:
        weight_attr = "travel_time_vehicle"

    nodes = drive_time_isochrone(
        service.graph,
        request.origin.to_point(),
        request.max_time_seconds,
        weight_attr,
        mode=request.mode,
    )

    if not nodes:
        raise HTTPException(status_code=404, detail="No reachable nodes from origin")

    # Create convex hull of reachable nodes
    node_points = [Point(n) for n in nodes]
    from shapely.geometry import MultiPoint

    multipoint = MultiPoint(node_points)
    hull = multipoint.convex_hull

    return IsochroneResponse(
        reachable_nodes=[list(n) for n in nodes],
        geometry=mapping(hull),
        max_time_seconds=request.max_time_seconds,
        node_count=len(nodes),
    )


@app.post("/nearest", response_model=NearestFacilityResponse)
def nearest_facility(
    request: NearestFacilityRequest, service: RoutingService = Depends(get_service)
):
    """Find nearest emergency facilities to a point."""
    origin = request.origin.to_point()

    # Determine weight attribute based on mode
    weight_attr = f"travel_time_{request.mode.value}"
    sample_edge = next(iter(service.graph.edges(data=True)), None)
    if sample_edge and weight_attr not in sample_edge[2]:
        weight_attr = "travel_time_vehicle"

    # Determine which station layers to search
    layers_to_search = {}
    if request.facility_type == "all":
        layers_to_search = service.stations
    else:
        layer_map = {
            "fire": "FireStationPoint",
            "police": "PoliceStationPoint",
            "ems": "EmsStationPoint",
            "hospital": "HospitalPoint",
        }
        layer_name = layer_map.get(request.facility_type)
        if layer_name and layer_name in service.stations:
            layers_to_search = {layer_name: service.stations[layer_name]}

    all_facilities = []

    origin_node = service._nearest_node(origin)
    if origin_node is None:
        return NearestFacilityResponse(facilities=[])

    for layer_name, gdf in layers_to_search.items():
        if len(gdf) == 0:
            continue

        for _, facility in gdf.iterrows():
            # Calculate travel time
            try:
                facility_node = service._nearest_node(facility.geometry)
                if facility_node is None:
                    continue

                time_sec = nx.shortest_path_length(
                    service.graph, origin_node, facility_node, weight=weight_attr
                )
                distance = origin.distance(facility.geometry)
            except (nx.NetworkXNoPath, AttributeError, TypeError):
                # Fallback to straight-line
                distance = origin.distance(facility.geometry)
                time_sec = distance / 10  # Rough estimate

            all_facilities.append(
                FacilityInfo(
                    facility_id=facility.get("NGUID", facility.get("StationNum", "unknown")),
                    facility_type=layer_name.replace("StationPoint", "")
                    .replace("Point", "")
                    .lower(),
                    name=facility.get("StationName", facility.get("HospitalName", "Unknown")),
                    coordinates=[facility.geometry.x, facility.geometry.y],
                    distance_m=distance,
                    travel_time_seconds=time_sec,
                )
            )

    # Sort by travel time
    all_facilities.sort(key=lambda f: f.travel_time_seconds)

    return NearestFacilityResponse(facilities=all_facilities[: request.max_results])


# ─── Graph Management ─────────────────────────────────────────────


@app.post("/graph/load")
def load_graph(
    gpkg_path: str = Query(..., description="Path to GeoPackage file"),
    service: RoutingService = Depends(get_service),
):
    """Load routing graph from GeoPackage."""
    try:
        service.load_from_geopackage(gpkg_path)
        return {
            "status": "loaded",
            "nodes": len(service.graph),
            "edges": service.graph.number_of_edges(),
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to load graph: {e}") from e


@app.post("/graph/save")
def save_graph(
    pickle_path: str = Query(..., description="Path to save pickle file"),
    service: RoutingService = Depends(get_service),
):
    """Save routing graph to pickle for fast startup."""
    try:
        service.save_pickle(pickle_path)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save graph: {e}") from e
    else:
        return {"status": "saved", "path": pickle_path}


@app.post("/graph/load_pickle")
def load_pickle(
    pickle_path: str = Query(..., description="Path to pickle file"),
    service: RoutingService = Depends(get_service),
):
    """Load routing graph from pickle file."""
    try:
        service.load_from_pickle(pickle_path)
        return {
            "status": "loaded",
            "nodes": len(service.graph),
            "edges": service.graph.number_of_edges(),
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to load pickle: {e}") from e


# ─── Traffic Simulation Endpoints ──────────────────────────────────


@app.post("/traffic/scenario", response_model=TrafficScenarioResponse)
def apply_traffic_scenario(
    request: TrafficScenarioRequest,
    service: RoutingService = Depends(get_service),
):
    """Apply a traffic scenario to the routing graph."""
    try:
        from ..routing.traffic import DEFAULT_TRAFFIC_PROFILES, generate_traffic_scenario

        updates = generate_traffic_scenario(
            service.graph,
            scenario=request.scenario.value,
            traffic_profiles=DEFAULT_TRAFFIC_PROFILES,
        )

        # Also apply hour-specific traffic if provided
        if request.hour != 8 or request.day_type != "weekday":
            from ..routing.traffic import simulate_traffic

            incident_edges = [tuple(e) for e in request.incident_edges]
            updates = simulate_traffic(
                service.graph,
                traffic_profiles=DEFAULT_TRAFFIC_PROFILES,
                hour=request.hour,
                day_type=request.day_type,
                incident_edges=incident_edges,
            )

        return TrafficScenarioResponse(
            scenario=request.scenario.value,
            hour=request.hour,
            day_type=request.day_type,
            edges_updated=len(updates),
            pattern=request.scenario.value,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to apply traffic scenario: {e}") from e


@app.get("/traffic/profiles")
def get_traffic_profiles():
    """Get available traffic profiles."""
    return {
        road_class: {
            "base_speed_mph": profile.base_speed_mph,
            "capacity_vphpl": profile.capacity_vphpl,
            "lanes": profile.lanes,
            "patterns": profile.pattern_multipliers,
        }
        for road_class, profile in DEFAULT_TRAFFIC_PROFILES.items()
    }


@app.get("/modes")
def get_travel_modes():
    """Get available travel modes."""
    return {
        mode.value: {
            "max_speed_mph": profile.max_speed_mph,
            "default_speed_mph": profile.default_speed_mph,
            "allowed_road_classes": profile.allowed_road_classes,
            "forbidden_road_classes": profile.forbidden_road_classes,
            "turn_penalty_multiplier": profile.turn_penalty_multiplier,
            "can_use_oneway_reverse": profile.can_use_oneway_reverse,
        }
        for mode, profile in DEFAULT_PROFILES.items()
    }


# ─── Internal Helpers ─────────────────────────────────────────────


def _nearest_node(self, point: Point):
    """Find nearest graph node to a point."""
    if not self.graph:
        return None

    min_dist = float("inf")
    nearest = None
    for node in self.graph.nodes():
        dist = (node[0] - point.x) ** 2 + (node[1] - point.y) ** 2
        if dist < min_dist:
            min_dist = dist
            nearest = node
    return nearest


# Monkey-patch the service
RoutingService._nearest_node = _nearest_node


# ─── CLI Entry Point ──────────────────────────────────────────────


def create_app() -> FastAPI:
    """Factory for creating the FastAPI app (for testing)."""
    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
