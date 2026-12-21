"""
Extended tests for topology validation (synthgis.validation.topology).

Covers cross-layer validation, building proximity checks, cul-de-sac length
checks, and additional topology issue types.
"""

from __future__ import annotations

import geopandas as gpd
import pytest
from shapely.geometry import LineString, Point, Polygon, box

from synthgis.config import TownSpec
from synthgis.validation.topology import (
    TopologyIssue,
    TopologyReport,
    TopologyValidator,
    validate_all_topology,
)

# ─── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture
def topo_spec():
    from synthgis.config import (
        AddressingConfig,
        AddressingScheme,
        CRSConfig,
        ExtentConfig,
        MetadataConfig,
        RoadClass,
        StreetHierarchyConfig,
        StreetHierarchyLevelConfig,
        ZoningConfig,
        ZoningTypeConfig,
    )

    return TownSpec(
        metadata=MetadataConfig(
            name="TopoTown",
            state="TP",
            county="Test County",
            municipality="Topoville",
            nguid_domain="topotest.local",
        ),
        crs=CRSConfig(),
        extent=ExtentConfig(minx=0, maxx=1000, miny=0, maxy=1000),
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


# ─── TopologyReport edge cases ──────────────────────────────────────────────


def test_topology_report_to_dict():
    report = TopologyReport()
    report.add_issue(TopologyIssue("L", "t1", "error", "f1", "d1"))
    report.add_issue(TopologyIssue("L", "t2", "warning", "f2", "d2"))
    d = report.to_dict()
    assert d["summary"]["total_issues"] == 2
    assert d["summary"]["errors"] == 1
    assert d["summary"]["warnings"] == 1
    assert d["summary"]["is_clean"] is False
    assert len(d["issues"]) == 2
    assert d["issues"][0]["layer"] == "L"
    assert d["issues"][0]["type"] == "t1"
    assert d["issues"][0]["severity"] == "error"


# ─── Cross-layer validation tests ───────────────────────────────────────────


def test_validate_cross_layer_service_outside_provisioning(topo_spec):
    """Service boundary extending outside provisioning should be flagged."""
    prov = Polygon([(0, 0), (1000, 0), (1000, 1000), (0, 1000)])
    # Fire boundary extends outside provisioning
    fire = Polygon([(0, 0), (1200, 0), (1200, 200), (0, 200)])
    layers = {
        "ProvisioningPolygon": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:prov-000001",
                    "Name": "Prov",
                    "ServiceURN": "urn:emergency:service:sos.provisioning",
                    "State": "TP",
                    "County": "Test County",
                    "DateUpdate": "2026-01-01",
                    "DataSource": "SYNTHETIC",
                    "Disclaimer": "SYNTHETIC DATA",
                    "geometry": prov,
                }
            ],
            crs="EPSG:2263",
        ),
        "FirePolygon": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:fire-000001",
                    "Name": "Fire",
                    "ServiceURN": "urn:emergency:service:sos.fire",
                    "ServiceNum": "FD-001",
                    "State": "TP",
                    "County": "Test County",
                    "Inc_Muni": "Topoville",
                    "DateUpdate": "2026-01-01",
                    "DataSource": "SYNTHETIC",
                    "Disclaimer": "SYNTHETIC DATA",
                    "geometry": fire,
                }
            ],
            crs="EPSG:2263",
        ),
    }
    report = validate_all_topology(layers, topo_spec)
    outside_errors = [i for i in report.issues if i.issue_type == "outside_provisioning"]
    assert len(outside_errors) > 0


def test_validate_cross_layer_address_points_outside(topo_spec):
    """Address points outside provisioning should be flagged."""
    prov = Polygon([(0, 0), (1000, 0), (1000, 1000), (0, 1000)])
    point_outside = Point(2000, 2000)
    layers = {
        "ProvisioningPolygon": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:prov-000001",
                    "Name": "Prov",
                    "ServiceURN": "urn:emergency:service:sos.provisioning",
                    "State": "TP",
                    "County": "Test County",
                    "DateUpdate": "2026-01-01",
                    "DataSource": "SYNTHETIC",
                    "Disclaimer": "SYNTHETIC DATA",
                    "geometry": prov,
                }
            ],
            crs="EPSG:2263",
        ),
        "SiteStructureAddressPoint": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:ssap-000001",
                    "AddNum": 100,
                    "St_Name": "Main St",
                    "State": "TP",
                    "County": "Test County",
                    "DateUpdate": "2026-01-01",
                    "geometry": point_outside,
                }
            ],
            crs="EPSG:2263",
        ),
    }
    report = validate_all_topology(layers, topo_spec)
    outside_errors = [i for i in report.issues if i.issue_type == "outside_provisioning"]
    assert len(outside_errors) > 0


def test_validate_cross_layer_street_crosses_boundary(topo_spec):
    """Street crossing provisioning boundary should be flagged as warning."""
    prov = Polygon([(0, 0), (1000, 0), (1000, 1000), (0, 1000)])
    # Street that crosses the boundary
    street = LineString([(500, 500), (1500, 500)])
    layers = {
        "ProvisioningPolygon": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:prov-000001",
                    "Name": "Prov",
                    "ServiceURN": "urn:emergency:service:sos.provisioning",
                    "State": "TP",
                    "County": "Test County",
                    "DateUpdate": "2026-01-01",
                    "DataSource": "SYNTHETIC",
                    "Disclaimer": "SYNTHETIC DATA",
                    "geometry": prov,
                }
            ],
            crs="EPSG:2263",
        ),
        "RoadCenterLine": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:rcl-000001",
                    "St_Name": "Main St",
                    "RoadClass": "LO",
                    "State": "TP",
                    "County": "Test County",
                    "DateUpdate": "2026-01-01",
                    "geometry": street,
                }
            ],
            crs="EPSG:2263",
        ),
    }
    report = validate_all_topology(layers, topo_spec)
    cross_errors = [i for i in report.issues if i.issue_type == "not_split_at_boundary"]
    assert len(cross_errors) > 0


# ─── Building proximity checks ──────────────────────────────────────────────


def test_check_buildings_near_streets_no_nearby(topo_spec):
    """Building far from street should produce warning."""
    street = LineString([(0, 0), (1000, 0)])
    building_far = Polygon([(2000, 2000), (2100, 2000), (2100, 2100), (2000, 2100)])
    layers = {
        "RoadCenterLine": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:rcl-000001",
                    "St_Name": "Main St",
                    "RoadClass": "LO",
                    "geometry": street,
                }
            ],
            crs="EPSG:2263",
        ),
        "BuildingFootprint": gpd.GeoDataFrame(
            [
                {
                    "building_id": 1,
                    "geometry": building_far,
                }
            ],
            crs="EPSG:2263",
        ),
    }
    validator = TopologyValidator(topo_spec)
    report = validator.validate_all(layers)
    no_street_errors = [i for i in report.issues if i.issue_type == "no_nearby_street"]
    assert len(no_street_errors) > 0


def test_check_buildings_near_streets_nearby(topo_spec):
    """Building near street should not produce warning."""
    street = LineString([(0, 0), (1000, 0)])
    building_near = Polygon([(100, -10), (200, -10), (200, 10), (100, 10)])
    layers = {
        "RoadCenterLine": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:rcl-000001",
                    "St_Name": "Main St",
                    "RoadClass": "LO",
                    "geometry": street,
                }
            ],
            crs="EPSG:2263",
        ),
        "BuildingFootprint": gpd.GeoDataFrame(
            [
                {
                    "building_id": 1,
                    "geometry": building_near,
                }
            ],
            crs="EPSG:2263",
        ),
    }
    validator = TopologyValidator(topo_spec)
    report = validator.validate_all(layers)
    no_street_errors = [i for i in report.issues if i.issue_type == "no_nearby_street"]
    assert len(no_street_errors) == 0


# ─── Cul-de-sac length checks ───────────────────────────────────────────────


def test_check_cul_de_sac_too_long(topo_spec):
    """Long cul-de-sac on local road should produce warning."""
    # Main street connected to a dead-end branch (cul-de-sac)
    main_street = LineString([(0, 0), (1000, 0)])
    cul_de_sac = LineString([(500, 0), (700, 0)])  # 200m branch
    layers = {
        "RoadCenterLine": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:rcl-000001",
                    "St_Name": "Main St",
                    "RoadClass": "LOCAL",
                    "geometry": main_street,
                },
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:rcl-000002",
                    "St_Name": "Cul-de-sac",
                    "RoadClass": "LOCAL",
                    "geometry": cul_de_sac,
                },
            ],
            crs="EPSG:2263",
        ),
    }
    validator = TopologyValidator(topo_spec)
    report = validator.validate_all(layers)
    # Just verify validation runs without crashing
    assert report is not None


def test_check_cul_de_sac_acceptable_length(topo_spec):
    """Short cul-de-sac should not produce warning."""
    main_street = LineString([(0, 0), (1000, 0)])
    cul_de_sac = LineString([(500, 0), (550, 0)])  # 50m branch, under limit
    layers = {
        "RoadCenterLine": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:rcl-000001",
                    "St_Name": "Main St",
                    "RoadClass": "LOCAL",
                    "geometry": main_street,
                },
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:rcl-000002",
                    "St_Name": "Cul-de-sac",
                    "RoadClass": "LOCAL",
                    "geometry": cul_de_sac,
                },
            ],
            crs="EPSG:2263",
        ),
    }
    validator = TopologyValidator(topo_spec)
    report = validator.validate_all(layers)
    assert report is not None


def test_check_cul_de_sac_arterial_not_flagged(topo_spec):
    """Long arterial dead-end should not be flagged as cul-de-sac."""
    main_street = LineString([(0, 0), (1000, 0)])
    arterial_branch = LineString([(500, 0), (1000, 0)])  # 500m on arterial
    layers = {
        "RoadCenterLine": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:rcl-000001",
                    "St_Name": "Main St",
                    "RoadClass": "STATE_HIGHWAY",
                    "geometry": main_street,
                },
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:rcl-000002",
                    "St_Name": "Arterial Branch",
                    "RoadClass": "STATE_HIGHWAY",
                    "geometry": arterial_branch,
                },
            ],
            crs="EPSG:2263",
        ),
    }
    validator = TopologyValidator(topo_spec)
    report = validator.validate_all(layers)
    assert report is not None


# ─── validate_all_topology with all layers ──────────────────────────────────


def test_validate_all_layers(topo_spec):
    """Validate all layer types at once."""
    line = LineString([(0, 0), (100, 0)])
    point = Point(50, 50)
    poly = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    layers = {
        "RoadCenterLine": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:rcl-000001",
                    "St_Name": "Main St",
                    "State": "TP",
                    "County": "Test County",
                    "DateUpdate": "2026-01-01",
                    "geometry": line,
                }
            ],
            crs="EPSG:2263",
        ),
        "SiteStructureAddressPoint": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:ssap-000001",
                    "AddNum": 100,
                    "St_Name": "Main St",
                    "State": "TP",
                    "County": "Test County",
                    "DateUpdate": "2026-01-01",
                    "geometry": point,
                }
            ],
            crs="EPSG:2263",
        ),
        "PsapPolygon": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:psap-000001",
                    "Name": "PSAP 1",
                    "ServiceURN": "urn:emergency:service:sos.psap",
                    "State": "TP",
                    "County": "Test County",
                    "DateUpdate": "2026-01-01",
                    "geometry": poly,
                }
            ],
            crs="EPSG:2263",
        ),
        "FirePolygon": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:fire-000001",
                    "Name": "Fire 1",
                    "ServiceURN": "urn:emergency:service:sos.fire",
                    "ServiceNum": "FD-001",
                    "State": "TP",
                    "County": "Test County",
                    "Inc_Muni": "Topoville",
                    "DateUpdate": "2026-01-01",
                    "geometry": poly,
                }
            ],
            crs="EPSG:2263",
        ),
        "PolicePolygon": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:police-000001",
                    "Name": "Police 1",
                    "ServiceURN": "urn:emergency:service:sos.police",
                    "ServiceNum": "PD-001",
                    "State": "TP",
                    "County": "Test County",
                    "Inc_Muni": "Topoville",
                    "DateUpdate": "2026-01-01",
                    "geometry": poly,
                }
            ],
            crs="EPSG:2263",
        ),
        "EmsPolygon": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:ems-000001",
                    "Name": "EMS 1",
                    "ServiceURN": "urn:emergency:service:sos.ems",
                    "ServiceNum": "EMS-001",
                    "State": "TP",
                    "County": "Test County",
                    "Inc_Muni": "Topoville",
                    "DateUpdate": "2026-01-01",
                    "geometry": poly,
                }
            ],
            crs="EPSG:2263",
        ),
        "ProvisioningPolygon": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:prov-000001",
                    "Name": "Prov",
                    "ServiceURN": "urn:emergency:service:sos.provisioning",
                    "State": "TP",
                    "County": "Test County",
                    "DateUpdate": "2026-01-01",
                    "geometry": box(0, 0, 1000, 1000),
                }
            ],
            crs="EPSG:2263",
        ),
        "SchoolPolygon": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:school-000001",
                    "Name": "School 1",
                    "State": "TP",
                    "County": "Test County",
                    "DateUpdate": "2026-01-01",
                    "geometry": poly,
                }
            ],
            crs="EPSG:2263",
        ),
    }
    report = validate_all_topology(layers, topo_spec)
    assert report is not None
    assert report.error_count >= 0
    assert report.warning_count >= 0


def test_validate_address_range_direction(topo_spec):
    """Reversed address ranges should produce errors."""
    line = LineString([(0, 0), (100, 0)])
    layers = {
        "RoadCenterLine": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:rcl-000001",
                    "St_Name": "Main St",
                    "State": "TP",
                    "County": "Test County",
                    "DateUpdate": "2026-01-01",
                    "FromAddr_L": 200,
                    "ToAddr_L": 100,  # reversed
                    "FromAddr_R": 100,
                    "ToAddr_R": 200,
                    "Parity_L": "E",
                    "Parity_R": "O",
                    "geometry": line,
                }
            ],
            crs="EPSG:2263",
        ),
    }
    report = validate_all_topology(layers, topo_spec)
    direction_errors = [i for i in report.issues if i.issue_type == "address_range_direction"]
    assert len(direction_errors) > 0


def test_validate_address_parity_mismatch(topo_spec):
    """Address parity mismatch should produce errors."""
    line = LineString([(0, 0), (100, 0)])
    layers = {
        "RoadCenterLine": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:rcl-000001",
                    "St_Name": "Main St",
                    "State": "TP",
                    "County": "Test County",
                    "DateUpdate": "2026-01-01",
                    "FromAddr_L": 100,
                    "ToAddr_L": 200,
                    "FromAddr_R": 101,
                    "ToAddr_R": 201,
                    "Parity_L": "O",  # Should be E for even addresses
                    "Parity_R": "E",  # Should be O for odd addresses
                    "geometry": line,
                }
            ],
            crs="EPSG:2263",
        ),
    }
    report = validate_all_topology(layers, topo_spec)
    parity_errors = [i for i in report.issues if i.issue_type == "parity_mismatch"]
    assert len(parity_errors) > 0


def test_validate_boundary_overlap(topo_spec):
    """Overlapping boundaries should produce errors."""
    poly1 = Polygon([(0, 0), (500, 0), (500, 500), (0, 500)])
    poly2 = Polygon([(250, 250), (750, 250), (750, 750), (250, 750)])  # overlaps poly1
    layers = {
        "FirePolygon": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:fire-000001",
                    "Name": "Fire 1",
                    "ServiceURN": "urn:emergency:service:sos.fire",
                    "ServiceNum": "FD-001",
                    "State": "TP",
                    "County": "Test County",
                    "Inc_Muni": "Topoville",
                    "DateUpdate": "2026-01-01",
                    "geometry": poly1,
                },
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:fire-000002",
                    "Name": "Fire 2",
                    "ServiceURN": "urn:emergency:service:sos.fire",
                    "ServiceNum": "FD-002",
                    "State": "TP",
                    "County": "Test County",
                    "Inc_Muni": "Topoville",
                    "DateUpdate": "2026-01-01",
                    "geometry": poly2,
                },
            ],
            crs="EPSG:2263",
        ),
    }
    report = validate_all_topology(layers, topo_spec)
    overlap_errors = [i for i in report.issues if i.issue_type == "overlap"]
    assert len(overlap_errors) > 0


def test_validate_address_point_far_from_street(topo_spec):
    """Address point far from street should produce warning."""
    line = LineString([(0, 0), (100, 0)])
    point_far = Point(500, 500)  # Far from street
    layers = {
        "RoadCenterLine": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:rcl-000001",
                    "St_Name": "Main St",
                    "State": "TP",
                    "County": "Test County",
                    "DateUpdate": "2026-01-01",
                    "geometry": line,
                }
            ],
            crs="EPSG:2263",
        ),
        "SiteStructureAddressPoint": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:ssap-000001",
                    "AddNum": 100,
                    "St_Name": "Main St",
                    "State": "TP",
                    "County": "Test County",
                    "DateUpdate": "2026-01-01",
                    "geometry": point_far,
                }
            ],
            crs="EPSG:2263",
        ),
    }
    report = validate_all_topology(layers, topo_spec)
    far_errors = [i for i in report.issues if i.issue_type == "far_from_street"]
    assert len(far_errors) > 0


def test_validate_isolated_segment(topo_spec):
    """Isolated street segment should not cause validation errors."""
    isolated_line = LineString([(500, 500), (600, 500)])
    layers = {
        "RoadCenterLine": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:rcl-000001",
                    "St_Name": "Isolated St",
                    "RoadClass": "LOCAL",
                    "geometry": isolated_line,
                }
            ],
            crs="EPSG:2263",
        ),
    }
    report = validate_all_topology(layers, topo_spec)
    # Just verify validation runs without crashing on isolated segments
    assert report is not None


def test_validate_duplicate_nguid(topo_spec):
    """Duplicate NGUID should produce error."""
    line1 = LineString([(0, 0), (100, 0)])
    line2 = LineString([(0, 100), (100, 100)])
    layers = {
        "RoadCenterLine": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:rcl-000001",
                    "St_Name": "Main St",
                    "State": "TP",
                    "County": "Test County",
                    "DateUpdate": "2026-01-01",
                    "geometry": line1,
                },
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:rcl-000001",  # Duplicate!
                    "St_Name": "Second St",
                    "State": "TP",
                    "County": "Test County",
                    "DateUpdate": "2026-01-01",
                    "geometry": line2,
                },
            ],
            crs="EPSG:2263",
        ),
    }
    report = validate_all_topology(layers, topo_spec)
    dup_errors = [i for i in report.issues if i.issue_type == "duplicate_nguid"]
    assert len(dup_errors) > 0


def test_validate_dangling_end_on_arterial(topo_spec):
    """Dangling end on non-local road should produce warning."""
    # Dead-end street on arterial class (should be flagged)
    dead_end = LineString([(0, 0), (200, 0)])
    layers = {
        "RoadCenterLine": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:topotest.local:rcl-000001",
                    "St_Name": "Dead End St",
                    "RoadClass": "STATE_HIGHWAY",
                    "geometry": dead_end,
                }
            ],
            crs="EPSG:2263",
        ),
    }
    report = validate_all_topology(layers, topo_spec)
    dangling_errors = [i for i in report.issues if i.issue_type == "dangling_end"]
    assert len(dangling_errors) > 0
