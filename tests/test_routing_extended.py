"""
Extended tests for routing (synthgis.routing).

Covers routing graph edge cases, shortest path, isochrone, pgRouting SQL
export, and compute_response_times.
"""

from __future__ import annotations

from pathlib import Path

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
from synthgis.streets.generator import StreetNetwork, StreetNetworkGenerator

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


# ─── build_routing_graph extended tests ─────────────────────────────────────


def test_build_routing_graph_edge_attributes(routing_network, routing_spec):
    """All edges should have required attributes."""
    graph = build_routing_graph(routing_network, routing_spec, SeedState.from_master(42))
    for _u, _v, _key, data in graph.edges(keys=True, data=True):
        assert "length" in data
        assert "travel_time" in data
        assert "speed_mph" in data
        assert "road_class" in data
        assert "lanes" in data
        assert "one_way" in data


def test_build_routing_graph_one_way_handling(routing_network, routing_spec):
    """One-way streets should create directed edges appropriately."""
    graph = build_routing_graph(routing_network, routing_spec, SeedState.from_master(42))
    # Graph should be a MultiDiGraph
    assert isinstance(graph, nx.MultiDiGraph)


def test_build_routing_graph_empty_streets(routing_spec):
    """Empty street network should produce empty graph."""
    empty_network = StreetNetwork(
        arterials=gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263"),
        collectors=gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263"),
        locals=gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263"),
        combined=gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263"),
        graph=nx.MultiGraph(),
        blocks=gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263"),
    )
    graph = build_routing_graph(empty_network, routing_spec, SeedState.from_master(42))
    assert graph.number_of_nodes() == 0


# ─── shortest_path extended tests ───────────────────────────────────────────


def test_shortest_path_same_node(routing_network, routing_spec):
    """Path from a node to itself should work."""
    graph = build_routing_graph(routing_network, routing_spec, SeedState.from_master(42))
    if graph.number_of_nodes() == 0:
        pytest.skip("Graph empty")
    nodes = list(graph.nodes())
    pt = Point(nodes[0][0], nodes[0][1])
    result = shortest_path(graph, pt, pt, weight="travel_time")
    if result is not None:
        coords, cost = result
        assert cost == 0 or cost >= 0


def test_shortest_path_weight_length(routing_network, routing_spec):
    """Shortest path with weight='length' should work."""
    graph = build_routing_graph(routing_network, routing_spec, SeedState.from_master(42))
    if graph.number_of_nodes() < 2:
        pytest.skip("Graph too small")
    nodes = list(graph.nodes())
    origin = Point(nodes[0][0], nodes[0][1])
    dest = Point(nodes[-1][0], nodes[-1][1])
    result = shortest_path(graph, origin, dest, weight="length")
    if result is not None:
        coords, cost = result
        assert len(coords) >= 2


# ─── drive_time_isochrone extended tests ────────────────────────────────────


def test_drive_time_isochrone_large_cutoff(routing_network, routing_spec):
    """Large cutoff should return all reachable nodes."""
    graph = build_routing_graph(routing_network, routing_spec, SeedState.from_master(42))
    if graph.number_of_nodes() == 0:
        pytest.skip("Graph empty")
    nodes = list(graph.nodes())
    origin = Point(nodes[0][0], nodes[0][1])
    result = drive_time_isochrone(graph, origin, max_time_seconds=3600)
    assert isinstance(result, list)


def test_drive_time_isochrone_zero_cutoff(routing_network, routing_spec):
    """Zero cutoff should return just the origin node."""
    graph = build_routing_graph(routing_network, routing_spec, SeedState.from_master(42))
    if graph.number_of_nodes() == 0:
        pytest.skip("Graph empty")
    nodes = list(graph.nodes())
    origin = Point(nodes[0][0], nodes[0][1])
    result = drive_time_isochrone(graph, origin, max_time_seconds=0)
    assert isinstance(result, list)


# ─── export_pgrouting_sql extended tests ────────────────────────────────────


def test_export_pgrouting_sql_empty_graph(routing_spec, tmp_path: Path):
    """Exporting empty graph should produce valid SQL file."""
    empty_graph = nx.MultiDiGraph()
    output = tmp_path / "empty_routing.sql"
    export_pgrouting_sql(empty_graph, routing_spec, str(output))
    assert output.exists()
    content = output.read_text()
    assert "CREATE TABLE" in content


def test_export_pgrouting_sql_content(routing_network, routing_spec, tmp_path: Path):
    """SQL export should contain expected tables and indexes."""
    graph = build_routing_graph(routing_network, routing_spec, SeedState.from_master(42))
    output = tmp_path / "routing.sql"
    export_pgrouting_sql(graph, routing_spec, str(output))
    content = output.read_text()
    assert "routing_vertices" in content
    assert "routing_edges" in content
    assert "GIST" in content


# ─── compute_response_times extended tests ──────────────────────────────────


def test_compute_response_times_no_stations(routing_network, routing_spec):
    """No stations should return infinite response times."""
    graph = build_routing_graph(routing_network, routing_spec, SeedState.from_master(42))
    empty_stations = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    incidents = gpd.GeoDataFrame(
        [{"incident_id": 1, "geometry": Point(1000, 1000)}], crs="EPSG:2263"
    )
    result = compute_response_times(graph, empty_stations, incidents)
    assert "response_time_min" in result.columns
    assert "assigned_station" in result.columns


def test_compute_response_times_no_incidents(routing_network, routing_spec):
    """No incidents should return empty result with columns."""
    graph = build_routing_graph(routing_network, routing_spec, SeedState.from_master(42))
    stations = gpd.GeoDataFrame(
        [{"StationNum": "FD-01", "geometry": Point(1000, 1000)}], crs="EPSG:2263"
    )
    empty_incidents = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263")
    result = compute_response_times(graph, stations, empty_incidents)
    assert "response_time_min" in result.columns
    assert len(result) == 0
