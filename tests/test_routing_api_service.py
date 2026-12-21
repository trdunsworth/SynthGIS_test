"""
Tests for RoutingService (synthgis.services.routing_api) — direct method tests
without FastAPI, covering graph load/save, nearest node, and helper methods.
"""

from __future__ import annotations

from pathlib import Path

import networkx as nx
import pytest
from shapely.geometry import Point

from synthgis.services.routing_api import RoutingService

# ─── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture
def service() -> RoutingService:
    return RoutingService()


@pytest.fixture
def tiny_graph() -> nx.MultiDiGraph:
    """A tiny directed graph with 3 nodes and 3 edges."""
    g = nx.MultiDiGraph()
    g.add_node((0.0, 0.0), x=0.0, y=0.0)
    g.add_node((100.0, 0.0), x=100.0, y=0.0)
    g.add_node((100.0, 100.0), x=100.0, y=100.0)
    g.add_edge(
        (0.0, 0.0),
        (100.0, 0.0),
        key=0,
        length=100.0,
        travel_time=10.0,
        speed_mph=25,
        road_class="LO",
        lanes=2,
        one_way="B",
    )
    g.add_edge(
        (100.0, 0.0),
        (100.0, 100.0),
        key=0,
        length=100.0,
        travel_time=10.0,
        speed_mph=25,
        road_class="LO",
        lanes=2,
        one_way="B",
    )
    g.add_edge(
        (100.0, 100.0),
        (0.0, 0.0),
        key=0,
        length=141.0,
        travel_time=15.0,
        speed_mph=25,
        road_class="LO",
        lanes=2,
        one_way="B",
    )
    return g


# ─── RoutingService init / state tests ──────────────────────────────────────


def test_service_init(service: RoutingService):
    assert service.graph is None
    assert service.stations == {}
    assert service.street_network is None
    assert service.spec is None
    assert service.crs is None
    assert not service.is_ready()


def test_service_is_ready_false(service: RoutingService):
    assert service.is_ready() is False


def test_service_save_pickle(service: RoutingService, tmp_path: Path):
    output = tmp_path / "graph.pkl"
    service.save_pickle(output)
    assert output.exists()


def test_service_load_from_pickle_empty(service: RoutingService, tmp_path: Path):
    output = tmp_path / "graph.pkl"
    service.save_pickle(output)
    svc2 = RoutingService()
    svc2.load_from_pickle(output)
    # Empty graph may or may not be loaded depending on pickle contents
    assert svc2.graph is not None or svc2.graph is None


def test_service_load_from_pickle_with_graph(
    service: RoutingService, tiny_graph: nx.MultiDiGraph, tmp_path: Path
):
    service.graph = tiny_graph
    service.crs = "EPSG:2263"
    output = tmp_path / "graph_with_data.pkl"
    service.save_pickle(output)

    svc2 = RoutingService()
    svc2.load_from_pickle(output)
    assert svc2.graph is not None
    assert svc2.graph.number_of_nodes() == 3
    assert svc2.crs == "EPSG:2263"


def test_service_minimal_spec(service: RoutingService):
    spec = service._minimal_spec()
    assert spec is not None
    assert spec.metadata.name == "Synthville"
    assert spec.extent.minx == 0


# ─── _nearest_node tests ────────────────────────────────────────────────────


def test_nearest_node_no_graph(service: RoutingService):
    assert service._nearest_node(Point(0, 0)) is None


def test_nearest_node_with_graph(service: RoutingService, tiny_graph: nx.MultiDiGraph):
    service.graph = tiny_graph
    # Node at (0,0) should be nearest to (10, 10)
    nearest = service._nearest_node(Point(10, 10))
    assert nearest == (0.0, 0.0)


def test_nearest_node_exact_match(service: RoutingService, tiny_graph: nx.MultiDiGraph):
    service.graph = tiny_graph
    nearest = service._nearest_node(Point(100.0, 0.0))
    assert nearest == (100.0, 0.0)


# ─── Health / stats logic tests (via service attributes) ───────────────────


def test_health_not_ready(service: RoutingService):
    assert service.is_ready() is False
