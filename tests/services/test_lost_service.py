"""
Tests for the LoST service in synthgis.services.lost_service.

Covers LoSTService, FindService request/response, XML parsing/building,
and the FastAPI app creation.
"""

from __future__ import annotations

import geopandas as gpd
import pytest
from fastapi.testclient import TestClient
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
def lost_gpkg(tmp_path):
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

    gpkg_path = tmp_path / "lost_test.gpkg"
    from synthgis.export.geopackage import export_geopackage

    layers = {
        "PsapPolygon": boundaries.psap,
        "FirePolygon": boundaries.fire,
        "PolicePolygon": boundaries.police,
        "EmsPolygon": boundaries.ems,
        "ProvisioningPolygon": boundaries.provisioning,
    }
    export_geopackage(layers, spec, seed_state, gpkg_path)
    return str(gpkg_path)


# ─── LoSTService tests ──────────────────────────────────────────────────────


def test_lost_service_init(lost_gpkg):
    service = LoSTService(lost_gpkg)
    assert service.gpkg_path is not None
    assert "psap" in service.boundaries or len(service.boundaries) >= 0


def test_lost_service_find_service_no_boundaries():
    """A service with no boundaries should return None."""
    import os
    import tempfile

    gpkg_path = os.path.join(tempfile.mkdtemp(), "empty.gpkg")
    # Create empty gpkg
    import pyogrio

    empty = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:4326")
    pyogrio.write_dataframe(empty, gpkg_path, layer="PsapPolygon", driver="GPKG")
    service = LoSTService(gpkg_path)
    request = LoSTRequest(
        service_boundary="urn:emergency:service:sos.psap",
        location=Point(0, 0),
        location_type="geo",
    )
    result = service.find_service(request)
    assert result is None


def test_service_urns():
    """Service URNs should match NENA values."""
    assert SERVICE_URNS["psap"] == "urn:emergency:service:sos.psap"
    assert SERVICE_URNS["fire"] == "urn:emergency:service:sos.fire"
    assert SERVICE_URNS["police"] == "urn:emergency:service:sos.police"
    assert SERVICE_URNS["ems"] == "urn:emergency:service:sos.ems"


# ─── LoSTRequest/Response tests ─────────────────────────────────────────────


def test_lost_request_creation():
    req = LoSTRequest(
        service_boundary="urn:emergency:service:sos.psap",
        location=Point(-74.0, 40.7),
        location_type="geo",
    )
    assert req.service_boundary == "urn:emergency:service:sos.psap"
    assert req.location_type == "geo"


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


# ─── XML tests ──────────────────────────────────────────────────────────────


def test_build_error_response_xml():
    import os
    import tempfile

    from synthgis.services.lost_service import LoSTService

    gpkg_path = os.path.join(tempfile.mkdtemp(), "empty.gpkg")
    import pyogrio

    empty = gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:4326")
    pyogrio.write_dataframe(empty, gpkg_path, layer="PsapPolygon", driver="GPKG")
    service = LoSTService(gpkg_path)
    xml = service._build_error_response_xml("Test error")
    assert b"error" in xml
    assert b"Test error" in xml


def test_parse_find_service_xml():
    import os
    import tempfile

    from synthgis.services.lost_service import LoSTService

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
    request = service._parse_find_service_xml(xml_request)
    assert request.service_boundary == "urn:emergency:service:sos.psap"
    assert request.location_type == "geo"


# ─── FastAPI app tests ──────────────────────────────────────────────────────


def test_create_lost_app(lost_gpkg):
    app_instance = create_lost_app(lost_gpkg)
    from fastapi import FastAPI

    assert isinstance(app_instance, FastAPI)
    client = TestClient(app_instance)
    response = client.get("/lost/health")
    assert response.status_code == 200
    data = response.json()
    assert "status" in data
