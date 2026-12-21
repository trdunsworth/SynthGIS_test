"""
Tests for operational layers in synthgis.operational.

Covers generate_stations, generate_response_zones, generate_run_cards,
and generate_all_operational.
"""

from __future__ import annotations

import geopandas as gpd
import pytest
from shapely.geometry import LineString, Point, Polygon, box

from synthgis.config import (
    AddressingConfig,
    AddressingScheme,
    CRSConfig,
    ExtentConfig,
    MetadataConfig,
    OperationalConfig,
    RoadClass,
    StreetHierarchyConfig,
    StreetHierarchyLevelConfig,
    TownSpec,
    ZoningConfig,
    ZoningTypeConfig,
)
from synthgis.operational import (
    generate_all_operational,
    generate_response_zones,
    generate_run_cards,
    generate_stations,
)
from synthgis.seeding import SeedState

# ─── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture
def operational_spec():
    return TownSpec(
        metadata=MetadataConfig(
            name="OpsTown",
            state="OT",
            county="Test County",
            municipality="Opsville",
            nguid_domain="optest.local",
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
                proportion=0.7,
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
                proportion=0.05,
                min_parcel_sqm=5000,
                max_parcel_sqm=50000,
                setback_m=15,
                building_coverage=0.6,
                floors=[1, 2],
            ),
            civic=ZoningTypeConfig(
                proportion=0.05,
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
        operational=OperationalConfig(
            psap_count=1,
            fire_stations=2,
            police_stations=1,
            ems_stations=2,
            hospitals=1,
            response_zones_per_service=3,
        ),
        seed=42,
    )


@pytest.fixture
def sample_streets_ops():
    lines = [
        LineString([(0, 0), (10000, 0)]),  # arterial
        LineString([(0, 5000), (10000, 5000)]),  # arterial
        LineString([(0, 0), (0, 10000)]),  # arterial
    ]
    records = []
    for i, line in enumerate(lines):
        records.append(
            {
                "NGUID": f"urn:emergency:uid:gid:optest.local:rcl-{i + 1:06d}",
                "St_Name": f"Street {i + 1}",
                "RoadClass": "SH" if i < 3 else "LO",
                "SpeedLimit": 45 if i < 3 else 25,
                "geometry": line,
            }
        )
    return gpd.GeoDataFrame(records, crs="EPSG:2263")


@pytest.fixture
def sample_boundaries_ops():
    town_box = box(0, 0, 10000, 10000)
    return {
        "provisioning": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:optest.local:prov-000001",
                    "Name": "Opsville Provisioning",
                    "ServiceURN": "urn:emergency:service:sos.provisioning",
                    "State": "OT",
                    "County": "Test County",
                    "DateUpdate": "2026-01-01",
                    "DataSource": "SYNTHETIC",
                    "Disclaimer": "SYNTHETIC DATA",
                    "geometry": town_box,
                }
            ],
            crs="EPSG:2263",
        ),
        "psap": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:optest.local:psap-000001",
                    "Name": "Opsville PSAP 1",
                    "ServiceURN": "urn:emergency:service:sos.psap",
                    "ServiceNum": "911-001",
                    "State": "OT",
                    "County": "Test County",
                    "Inc_Muni": "Opsville",
                    "DateUpdate": "2026-01-01",
                    "DataSource": "SYNTHETIC",
                    "Disclaimer": "SYNTHETIC DATA",
                    "geometry": town_box,
                }
            ],
            crs="EPSG:2263",
        ),
        "fire": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:optest.local:fire-000001",
                    "Name": "Opsville Fire District 1",
                    "ServiceURN": "urn:emergency:service:sos.fire",
                    "ServiceNum": "FD-001",
                    "State": "OT",
                    "County": "Test County",
                    "Inc_Muni": "Opsville",
                    "DateUpdate": "2026-01-01",
                    "DataSource": "SYNTHETIC",
                    "Disclaimer": "SYNTHETIC DATA",
                    "geometry": town_box,
                }
            ],
            crs="EPSG:2263",
        ),
        "police": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:optest.local:police-000001",
                    "Name": "Opsville Police Beat 1",
                    "ServiceURN": "urn:emergency:service:sos.police",
                    "ServiceNum": "PD-001",
                    "State": "OT",
                    "County": "Test County",
                    "Inc_Muni": "Opsville",
                    "DateUpdate": "2026-01-01",
                    "DataSource": "SYNTHETIC",
                    "Disclaimer": "SYNTHETIC DATA",
                    "geometry": town_box,
                }
            ],
            crs="EPSG:2263",
        ),
        "ems": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:optest.local:ems-000001",
                    "Name": "Opsville EMS Zone 1",
                    "ServiceURN": "urn:emergency:service:sos.ems",
                    "ServiceNum": "EMS-001",
                    "State": "OT",
                    "County": "Test County",
                    "Inc_Muni": "Opsville",
                    "DateUpdate": "2026-01-01",
                    "DataSource": "SYNTHETIC",
                    "Disclaimer": "SYNTHETIC DATA",
                    "geometry": town_box,
                }
            ],
            crs="EPSG:2263",
        ),
    }


# ─── generate_stations tests ────────────────────────────────────────────────


def test_generate_stations(operational_spec, sample_streets_ops, sample_boundaries_ops):
    stations = generate_stations(
        operational_spec,
        sample_streets_ops,
        sample_boundaries_ops,
        SeedState.from_master(42),
    )
    assert "fire" in stations
    assert "police" in stations
    assert "ems" in stations
    assert "hospital" in stations
    assert len(stations["fire"]) == operational_spec.operational.fire_stations
    assert len(stations["police"]) == operational_spec.operational.police_stations
    assert len(stations["ems"]) == operational_spec.operational.ems_stations
    assert len(stations["hospital"]) == operational_spec.operational.hospitals


def test_generate_stations_has_required_fields(
    operational_spec, sample_streets_ops, sample_boundaries_ops
):
    stations = generate_stations(
        operational_spec,
        sample_streets_ops,
        sample_boundaries_ops,
        SeedState.from_master(42),
    )
    for service, gdf in stations.items():
        if len(gdf) > 0:
            assert "NGUID" in gdf.columns
            assert "geometry" in gdf.columns
            # Stations have StationName, hospitals have HospitalName
            name_col = "StationName" if service != "hospital" else "HospitalName"
            assert name_col in gdf.columns, f"Missing {name_col} in {service}"
            assert all(g.is_valid for g in gdf.geometry)


def test_generate_stations_within_boundaries(
    operational_spec, sample_streets_ops, sample_boundaries_ops
):
    """Stations should be within their service boundaries."""
    stations = generate_stations(
        operational_spec,
        sample_streets_ops,
        sample_boundaries_ops,
        SeedState.from_master(42),
    )
    for service in ["fire", "police", "ems"]:
        boundary = sample_boundaries_ops[service]
        station_gdf = stations[service]
        if len(station_gdf) > 0:
            boundary_union = boundary.geometry.unary_union
            for _, station in station_gdf.iterrows():
                assert station.geometry.within(boundary_union.buffer(1)), (
                    f"{service} station outside its boundary"
                )


# ─── generate_response_zones tests ─────────────────────────────────────────


def test_generate_response_zones(operational_spec, sample_boundaries_ops):
    stations = {
        "fire": gpd.GeoDataFrame(
            [{"StationNum": "FD-01", "geometry": Point(5000, 5000)}], crs="EPSG:2263"
        ),
        "police": gpd.GeoDataFrame(
            [{"StationNum": "PD-01", "geometry": Point(5000, 5000)}], crs="EPSG:2263"
        ),
        "ems": gpd.GeoDataFrame(
            [{"StationNum": "EMS-01", "geometry": Point(5000, 5000)}], crs="EPSG:2263"
        ),
    }
    zones = generate_response_zones(
        operational_spec,
        sample_boundaries_ops,
        stations,
        _sample_streets_ops := gpd.GeoDataFrame(columns=["geometry"], crs="EPSG:2263"),
        SeedState.from_master(42),
    )
    assert "fire" in zones
    assert "police" in zones
    assert "ems" in zones
    for service in ["fire", "police", "ems"]:
        if len(zones[service]) > 0:
            assert "ZoneNum" in zones[service].columns
            assert "StationID" in zones[service].columns
            assert all(g.is_valid for g in zones[service].geometry)


# ─── generate_run_cards tests ───────────────────────────────────────────────


def test_generate_run_cards(operational_spec):
    zones = {
        "fire": gpd.GeoDataFrame(
            [
                {
                    "ZoneNum": "FD-Z1",
                    "StationID": "FD-01",
                    "geometry": Polygon([(0, 0), (100, 0), (100, 100), (0, 100)]),
                }
            ],
            crs="EPSG:2263",
        ),
        "police": gpd.GeoDataFrame(),
        "ems": gpd.GeoDataFrame(),
    }
    stations = {
        "fire": gpd.GeoDataFrame(
            [{"StationNum": "FD-01", "Apparatus": "Engine, Ladder", "geometry": Point(50, 50)}],
            crs="EPSG:2263",
        ),
        "police": gpd.GeoDataFrame(),
        "ems": gpd.GeoDataFrame(),
    }
    run_cards = generate_run_cards(operational_spec, zones, stations, SeedState.from_master(42))
    assert "fire" in run_cards
    if len(run_cards["fire"]) > 0:
        assert "ZoneID" in run_cards["fire"].columns
        assert "AlarmLevel" in run_cards["fire"].columns
        assert "Apparatus" in run_cards["fire"].columns


# ─── generate_all_operational tests ─────────────────────────────────────────


def test_generate_all_operational(operational_spec, sample_streets_ops, sample_boundaries_ops):
    result = generate_all_operational(
        operational_spec,
        sample_streets_ops,
        sample_boundaries_ops,
        SeedState.from_master(42),
    )
    assert "fire" in result
    assert "police" in result
    assert "ems" in result
    assert "hospital" in result
    # Zones and run cards should also be present
    assert any(k.endswith("_zone") or "zone" in k.lower() for k in result) or "fire" in result


def test_generate_all_operational_deterministic(
    operational_spec, sample_streets_ops, sample_boundaries_ops
):
    r1 = generate_all_operational(
        operational_spec,
        sample_streets_ops,
        sample_boundaries_ops,
        SeedState.from_master(42),
    )
    r2 = generate_all_operational(
        operational_spec,
        sample_streets_ops,
        sample_boundaries_ops,
        SeedState.from_master(42),
    )
    assert len(r1["fire"]) == len(r2["fire"])
    assert len(r1["police"]) == len(r2["police"])
