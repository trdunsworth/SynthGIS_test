"""
Tests for routing and travel-time network in synthgis.routing.

Covers build_routing_graph, shortest_path, drive_time_isochrone,
export_pgrouting_sql, and compute_response_times.
"""

from __future__ import annotations

import geopandas as gpd
import networkx as nx
import pytest
from shapely.geometry import Point

from synthgis.config import (
    AddressingConfig,
    AddressingScheme,
    CRSConfig,
    ExtentConfig,
    MetadataConfig,
    RoadClass,
    StreetHierarchyConfig,
    StreetHierarchyLevelConfig,
    TownSpec,
    ZoningConfig,
    ZoningTypeConfig,
)
from synthgis.routing import (
    build_routing_graph,
    compute_response_times,
    drive_time_isochrone,
    export_pgrouting_sql,
    shortest_path,
)
from synthgis.seeding import SeedState
from synthgis.streets.generator import StreetNetworkGenerator

# ─── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture
def routing_spec():
    return TownSpec(
        metadata=MetadataConfig(
            name="RouteTown",
            state="RT",
            county="Test County",
            municipality="Routeville",
            nguid_domain="routetest.local",
        ),
        crs=CRSConfig(),
        extent=ExtentConfig(minx=0, maxx=2000, miny=0, maxy=2000),
        street_hierarchy=StreetHierarchyConfig(
            arterial=StreetHierarchyLevelConfig(
                target_length_km=5,
                spacing_m=500,
                road_class=RoadClass.STATE_HIGHWAY,
                speed_mph=45,
            ),
            collector=StreetHierarchyLevelConfig(
                target_length_km=10,
                spacing_m=200,
                road_class=RoadClass.COUNTY,
                speed_mph=35,
            ),
            local=StreetHierarchyLevelConfig(
                target_length_km=25,
                spacing_m=100,
                road_class=RoadClass.LOCAL,
                speed_mph=25,
            ),
            cul_de_sac=StreetHierarchyLevelConfig(
                target_length_km=2,
                spacing_m=50,
                road_class=RoadClass.LOCAL,
                speed_mph=15,
            ),
        ),
        zoning=ZoningConfig(
            residential=ZoningTypeConfig(
                proportion=1.0,
                min_parcel_sqm=100,
                max_parcel_sqm=10000,
                setback_m=5,
                building_coverage=0.4,
                floors=[1, 2],
            ),
            commercial=ZoningTypeConfig(
                proportion=0.0,
                min_parcel_sqm=1000,
                max_parcel_sqm=10000,
                setback_m=10,
                building_coverage=0.5,
                floors=[1, 3],
            ),
            industrial=ZoningTypeConfig(
                proportion=0.0,
                min_parcel_sqm=5000,
                max_parcel_sqm=50000,
                setback_m=15,
                building_coverage=0.6,
                floors=[1, 2],
            ),
            civic=ZoningTypeConfig(
                proportion=0.0,
                min_parcel_sqm=2000,
                max_parcel_sqm=20000,
                setback_m=10,
                building_coverage=0.4,
                floors=[1, 3],
            ),
        ),
        addressing=AddressingConfig(
            scheme=AddressingScheme.GRID_QUADRANT,
            quadrant_origin="center",
            base_interval=100,
            parity="even_odd",
        ),
        seed=42,
    )


@pytest.fixture
def routing_network(routing_spec):
    return StreetNetworkGenerator(routing_spec, SeedState.from_master(42)).generate()


# ─── build_routing_graph tests ──────────────────────────────────────────────


def test_build_routing_graph(routing_network, routing_spec):
    graph = build_routing_graph(routing_network, routing_spec, SeedState.from_master(42))
    assert isinstance(graph, nx.MultiDiGraph)
    assert graph.number_of_nodes() > 0


def test_build_routing_graph_has_travel_time(routing_network, routing_spec):
    graph = build_routing_graph(routing_network, routing_spec, SeedState.from_master(42))
    for u, v, _key, data in graph.edges(keys=True, data=True):
        assert "travel_time" in data, f"Edge {u}->{v} missing travel_time"
        assert data["travel_time"] > 0


def test_build_routing_graph_deterministic(routing_network, routing_spec):
    g1 = build_routing_graph(routing_network, routing_spec, SeedState.from_master(42))
    g2 = build_routing_graph(routing_network, routing_spec, SeedState.from_master(42))
    assert g1.number_of_nodes() == g2.number_of_nodes()
    assert g1.number_of_edges() == g2.number_of_edges()


# ─── shortest_path tests ────────────────────────────────────────────────────


def test_shortest_path(routing_network, routing_spec):
    graph = build_routing_graph(routing_network, routing_spec, SeedState.from_master(42))
    if graph.number_of_nodes() < 2:
        pytest.skip("Graph too small for path test")
    nodes = list(graph.nodes())
    origin = Point(nodes[0][0], nodes[0][1])
    dest = Point(nodes[-1][0], nodes[-1][1])
    result = shortest_path(graph, origin, dest, weight="travel_time")
    if result is not None:
        coords, cost = result
        assert len(coords) >= 2
        assert cost > 0


def test_shortest_path_no_path(routing_network, routing_spec):
    graph = build_routing_graph(routing_network, routing_spec, SeedState.from_master(42))
    # Origin far outside graph
    origin = Point(999999, 999999)
    dest = Point(0, 0)
    result = shortest_path(graph, origin, dest, weight="travel_time")
    assert result is None


# ─── drive_time_isochrone tests ─────────────────────────────────────────────


def test_drive_time_isochrone(routing_network, routing_spec):
    graph = build_routing_graph(routing_network, routing_spec, SeedState.from_master(42))
    if graph.number_of_nodes() == 0:
        pytest.skip("Graph empty")
    nodes = list(graph.nodes())
    origin = Point(nodes[0][0], nodes[0][1])
    result = drive_time_isochrone(graph, origin, max_time_seconds=300)
    assert isinstance(result, list)
    # Origin node should be reachable from itself (0 cost)
    if len(result) > 0:
        assert nodes[0] in result


# ─── export_pgrouting_sql tests ─────────────────────────────────────────────


def test_export_pgrouting_sql(routing_network, routing_spec, tmp_path):
    graph = build_routing_graph(routing_network, routing_spec, SeedState.from_master(42))
    output = tmp_path / "routing.sql"
    export_pgrouting_sql(graph, routing_spec, str(output))
    assert output.exists()
    content = output.read_text()
    assert "CREATE TABLE" in content
    assert "routing_vertices" in content
    assert "routing_edges" in content


# ─── compute_response_times tests ───────────────────────────────────────────


def test_compute_response_times(routing_network, routing_spec):
    graph = build_routing_graph(routing_network, routing_spec, SeedState.from_master(42))
    stations = gpd.GeoDataFrame(
        [{"StationNum": "FD-01", "geometry": Point(1000, 1000)}], crs="EPSG:2263"
    )
    incidents = gpd.GeoDataFrame(
        [{"incident_id": 1, "geometry": Point(1100, 1100)}], crs="EPSG:2263"
    )
    result = compute_response_times(graph, stations, incidents)
    assert "response_time_min" in result.columns
    assert "assigned_station" in result.columns
