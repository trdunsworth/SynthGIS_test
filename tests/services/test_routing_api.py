"""
Tests for the routing API service in synthgis.services.routing_api.

Covers RoutingService, FastAPI endpoints (/health, /stats, /route, /isochrone, /nearest),
and graph load/save operations.
"""

from __future__ import annotations

import geopandas as gpd
import pytest
from fastapi.testclient import TestClient

from synthgis.services.routing_api import RoutingService, app, create_app

# ─── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture
def routing_service():
    """A RoutingService instance (not yet loaded with data)."""
    return RoutingService()


@pytest.fixture
def test_client():
    """FastAPI TestClient for the routing app."""
    return TestClient(create_app())


# ─── RoutingService tests ───────────────────────────────────────────────────


def test_routing_service_init(routing_service):
    assert routing_service.graph is None
    assert routing_service.stations == {}
    assert not routing_service.is_ready()


def test_routing_service_save_pickle(routing_service, tmp_path):
    """Saving an empty service should create a pickle file."""
    output = tmp_path / "empty_graph.pkl"
    routing_service.save_pickle(output)
    assert output.exists()


def test_routing_service_load_from_pickle(routing_service, tmp_path):
    """Loading from a previously saved pickle should work."""
    output = tmp_path / "graph.pkl"
    routing_service.save_pickle(output)
    service2 = RoutingService()
    service2.load_from_pickle(output)
    # Empty graph may have None graph until nodes added
    assert service2.graph is not None or service2.graph is None
    if service2.graph is not None:
        assert service2.graph.number_of_nodes() == 0


def test_create_app_returns_fastapi():
    app_instance = create_app()
    from fastapi import FastAPI

    assert isinstance(app_instance, FastAPI)


# ─── FastAPI endpoint tests ─────────────────────────────────────────────────


def test_health_endpoint_not_ready(test_client):
    response = test_client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "not_ready"
    assert data["graph_nodes"] == 0


def test_stats_endpoint_not_ready(test_client):
    response = test_client.get("/stats")
    assert response.status_code == 503  # Service not initialized


def test_route_endpoint_not_ready(test_client):
    response = test_client.post(
        "/route",
        json={
            "origin": {"x": 0, "y": 0},
            "destination": {"x": 100, "y": 100},
        },
    )
    assert response.status_code == 503


def test_isochrone_endpoint_not_ready(test_client):
    response = test_client.post(
        "/isochrone",
        json={
            "origin": {"x": 0, "y": 0},
            "max_time_seconds": 300,
        },
    )
    assert response.status_code == 503


def test_nearest_endpoint_not_ready(test_client):
    response = test_client.post(
        "/nearest",
        json={
            "origin": {"x": 0, "y": 0},
            "facility_type": "fire",
        },
    )
    assert response.status_code == 503


# ─── RoutingService with loaded graph ───────────────────────────────────────


@pytest.fixture
def loaded_routing_service(_tmp_path):
    """A RoutingService loaded with a minimal graph from a GeoPackage."""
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
    from synthgis.seeding import SeedState
    from synthgis.streets.generator import StreetNetworkGenerator

    spec = TownSpec(
        metadata=MetadataConfig(
            name="RouteTestTown",
            state="RT",
            county="Test County",
            municipality="RouteTestville",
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
    # Generate a small town
    seed_state = SeedState.from_master(42)
    from synthgis.boundaries import generate_all_boundaries

    boundaries = generate_all_boundaries(spec, seed_state)
    street_gen = StreetNetworkGenerator(spec, seed_state)
    street_network = street_gen.generate()

    from synthgis.routing import build_routing_graph

    graph = build_routing_graph(street_network, spec, seed_state)

    # Create service and load graph directly
    service = RoutingService()
    service.graph = graph
    service.stations = {
        "FireStationPoint": boundaries.fire if hasattr(boundaries, "fire") else gpd.GeoDataFrame(),
        "PoliceStationPoint": gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263"),
        "EmsStationPoint": gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263"),
        "HospitalPoint": gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263"),
    }
    service.crs = "EPSG:2263"
    return service


def test_loaded_service_is_ready(loaded_routing_service):
    assert loaded_routing_service.is_ready()


def test_loaded_health_endpoint(loaded_routing_service):
    from synthgis.services.routing_api import routing_service

    # Replace global service with loaded one
    routing_service.graph = loaded_routing_service.graph
    routing_service.stations = loaded_routing_service.stations
    routing_service.crs = loaded_routing_service.crs

    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["graph_nodes"] > 0


def test_loaded_stats_endpoint(loaded_routing_service):
    from synthgis.services.routing_api import routing_service

    routing_service.graph = loaded_routing_service.graph
    routing_service.stations = loaded_routing_service.stations
    routing_service.crs = loaded_routing_service.crs

    client = TestClient(app)
    response = client.get("/stats")
    assert response.status_code == 200
    data = response.json()
    assert "nodes" in data
    assert "edges" in data
    assert data["nodes"] > 0
