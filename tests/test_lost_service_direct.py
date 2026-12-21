"""
Tests for LoSTService (synthgis.services.lost_service) — direct method tests
without FastAPI, covering request/response parsing, XML handling, and boundary
lookup logic.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import Point, Polygon

from synthgis.services.lost_service import (
    SERVICE_URNS,
    LoSTRequest,
    LoSTResponse,
    LoSTService,
    create_lost_app,
)

# ─── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture
def lost_gpkg(tmp_path: Path) -> str:
    """Create a small GeoPackage with service boundaries for LoST testing."""
    from synthgis.boundaries import generate_all_boundaries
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

    spec = TownSpec(
        metadata=MetadataConfig(
            name="LostTown",
            state="LS",
            county="Test County",
            municipality="Lostville",
            nguid_domain="losttest.local",
        ),
        crs=CRSConfig(),
        extent=ExtentConfig(minx=0, maxx=10000, miny=0, maxy=10000),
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
    seed_state = SeedState.from_master(42)
    boundaries = generate_all_boundaries(spec, seed_state)

    gpkg_path = str(tmp_path / "lost_test.gpkg")
    from synthgis.export.geopackage import export_geopackage

    layers = {
        "PsapPolygon": boundaries.psap,
        "FirePolygon": boundaries.fire,
        "PolicePolygon": boundaries.police,
        "EmsPolygon": boundaries.ems,
        "ProvisioningPolygon": boundaries.provisioning,
    }
    export_geopackage(layers, spec, seed_state, gpkg_path)
    return gpkg_path


# ─── Service URN tests ──────────────────────────────────────────────────────


def test_service_urns():
    assert SERVICE_URNS["psap"] == "urn:emergency:service:sos.psap"
    assert SERVICE_URNS["fire"] == "urn:emergency:service:sos.fire"
    assert SERVICE_URNS["police"] == "urn:emergency:service:sos.police"
    assert SERVICE_URNS["ems"] == "urn:emergency:service:sos.ems"
    assert SERVICE_URNS["poison"] == "urn:emergency:service:sos.poison"
    assert SERVICE_URNS["coastguard"] == "urn:emergency:service:sos.coastguard"


# ─── LoSTRequest / LoSTResponse tests ───────────────────────────────────────


def test_lost_request_creation():
    req = LoSTRequest(
        service_boundary="urn:emergency:service:sos.psap",
        location=Point(-74.0, 40.7),
        location_type="geo",
    )
    assert req.service_boundary == "urn:emergency:service:sos.psap"
    assert req.location_type == "geo"
    assert req.recursive is False


def test_lost_request_recursive():
    req = LoSTRequest(
        service_boundary="urn:emergency:service:sos.psap",
        location=Point(-74.0, 40.7),
        location_type="geo",
        recursive=True,
    )
    assert req.recursive is True


def test_lost_response_creation():
    poly = Polygon([(0, 0), (1, 0), (1, 1), (0, 1)])
    resp = LoSTResponse(
        service_urn="urn:emergency:service:sos.psap",
        service_boundary_name="PSAP 1",
        service_contact_uri="sip:psap@example.org",
        service_boundary_geometry=poly,
    )
    assert resp.service_urn == "urn:emergency:service:sos.psap"
    assert resp.service_boundary_name == "PSAP 1"
    assert resp.service_contact_uri == "sip:psap@example.org"
    assert resp.mapping_expires is None
    assert resp.path is None


# ─── LoSTService init / load tests ──────────────────────────────────────────


def test_lost_service_init(lost_gpkg: str):
    service = LoSTService(lost_gpkg)
    assert service.gpkg_path is not None
    assert service.crs is not None


def test_lost_service_init_empty_gpkg(tmp_path: Path):
    gpkg_path = os.path.join(str(tmp_path), "empty.gpkg")
    import pyogrio

    empty = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:4326")
    pyogrio.write_dataframe(empty, gpkg_path, layer="PsapPolygon", driver="GPKG")
    service = LoSTService(gpkg_path)
    assert service.boundaries == {}


# ─── find_service tests ─────────────────────────────────────────────────────


def test_find_service_no_boundaries():
    import os

    gpkg_path = os.path.join(tempfile.mkdtemp(), "empty.gpkg")
    import pyogrio

    empty = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:4326")
    pyogrio.write_dataframe(empty, gpkg_path, layer="PsapPolygon", driver="GPKG")
    service = LoSTService(gpkg_path)
    req = LoSTRequest(
        service_boundary="urn:emergency:service:sos.psap",
        location=Point(-74.0, 40.7),
        location_type="geo",
    )
    result = service.find_service(req)
    assert result is None


def test_find_service_invalid_urn():
    import os

    gpkg_path = os.path.join(tempfile.mkdtemp(), "empty.gpkg")
    import pyogrio

    empty = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:4326")
    pyogrio.write_dataframe(empty, gpkg_path, layer="PsapPolygon", driver="GPKG")
    service = LoSTService(gpkg_path)
    req = LoSTRequest(
        service_boundary="urn:invalid:service",
        location=Point(-74.0, 40.7),
        location_type="geo",
    )
    result = service.find_service(req)
    assert result is None


def test_find_service_civic_returns_none():
    import os

    gpkg_path = os.path.join(tempfile.mkdtemp(), "empty.gpkg")
    import pyogrio

    empty = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:4326")
    pyogrio.write_dataframe(empty, gpkg_path, layer="PsapPolygon", driver="GPKG")
    service = LoSTService(gpkg_path)
    req = LoSTRequest(
        service_boundary="urn:emergency:service:sos.psap",
        location=Point(-74.0, 40.7),
        location_type="civic",
    )
    result = service.find_service(req)
    assert result is None


# ─── XML parsing / building tests ───────────────────────────────────────────


def test_build_error_response_xml():
    import os

    gpkg_path = os.path.join(tempfile.mkdtemp(), "empty.gpkg")
    import pyogrio

    empty = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:4326")
    pyogrio.write_dataframe(empty, gpkg_path, layer="PsapPolygon", driver="GPKG")
    service = LoSTService(gpkg_path)
    xml = service._build_error_response_xml("Test error message")
    assert b"error" in xml
    assert b"Test error message" in xml


def test_parse_find_service_xml():
    import os

    gpkg_path = os.path.join(tempfile.mkdtemp(), "empty.gpkg")
    import pyogrio

    empty = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:4326")
    pyogrio.write_dataframe(empty, gpkg_path, layer="PsapPolygon", driver="GPKG")
    service = LoSTService(gpkg_path)

    xml_request = b"""<?xml version="1.0" encoding="UTF-8"?>
    <findService xmlns="urn:ietf:params:xml:ns:lost1">
        <serviceBoundary>urn:emergency:service:sos.psap</serviceBoundary>
        <location>
            <gml:Point xmlns:gml="http://www.opengis.net/gml">
                <gml:pos>40.7 -74.0</gml:pos>
            </gml:Point>
        </location>
    </findService>"""
    req = service._parse_find_service_xml(xml_request)
    assert req.service_boundary == "urn:emergency:service:sos.psap"
    assert req.location_type == "geo"


def test_build_find_service_response_xml_no_match():
    import os

    gpkg_path = os.path.join(tempfile.mkdtemp(), "empty.gpkg")
    import pyogrio

    empty = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:4326")
    pyogrio.write_dataframe(empty, gpkg_path, layer="PsapPolygon", driver="GPKG")
    service = LoSTService(gpkg_path)
    xml = service._build_find_service_response_xml(None)
    assert b"error" in xml


def test_polygon_to_gml():
    import os

    gpkg_path = os.path.join(tempfile.mkdtemp(), "empty.gpkg")
    import pyogrio

    empty = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:4326")
    pyogrio.write_dataframe(empty, gpkg_path, layer="PsapPolygon", driver="GPKG")
    service = LoSTService(gpkg_path)

    poly = Polygon([(0, 0), (1, 0), (1, 1), (0, 1)])
    gml_elem = service._polygon_to_gml(poly)
    assert gml_elem is not None
    # GML element should have a tag name
    assert gml_elem.tag is not None
    assert "Polygon" in gml_elem.tag


# ─── FastAPI app creation tests ─────────────────────────────────────────────


def test_create_lost_app(lost_gpkg: str):
    app_instance = create_lost_app(lost_gpkg)
    from fastapi import FastAPI

    assert isinstance(app_instance, FastAPI)
    client = __import__("fastapi.testclient", fromlist=["TestClient"]).TestClient(app_instance)
    response = client.get("/lost/health")
    assert response.status_code == 200
    data = response.json()
    assert "status" in data
    assert "boundaries_loaded" in data
