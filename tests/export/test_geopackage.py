"""
Tests for GeoPackage export in synthgis.export.geopackage.

Covers GeoPackageExporter and export_geopackage convenience function.
"""

from __future__ import annotations

import geopandas as gpd
import pytest
from shapely.geometry import LineString, Point, Polygon, box

from synthgis.config import TownSpec
from synthgis.export.geopackage import (
    NENA_LAYER_ORDER,
    GeoPackageExporter,
    export_geopackage,
)
from synthgis.seeding import SeedState

# ─── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture
def export_spec():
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
            name="ExportTown",
            state="EX",
            county="Test County",
            municipality="Exportville",
            nguid_domain="exporttest.local",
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


@pytest.fixture
def sample_layers():
    """A minimal set of valid layers for export testing."""
    line = LineString([(0, 0), (100, 0)])
    point = Point(50, 50)
    poly = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    return {
        "RoadCenterLine": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:exporttest.local:rcl-000001",
                    "St_Name": "Main St",
                    "State": "EX",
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
                    "NGUID": "urn:emergency:uid:gid:exporttest.local:ssap-000001",
                    "AddNum": 100,
                    "St_Name": "Main St",
                    "State": "EX",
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
                    "NGUID": "urn:emergency:uid:gid:exporttest.local:psap-000001",
                    "Name": "PSAP 1",
                    "ServiceURN": "urn:emergency:service:sos.psap",
                    "State": "EX",
                    "County": "Test County",
                    "DateUpdate": "2026-01-01",
                    "geometry": poly,
                }
            ],
            crs="EPSG:2263",
        ),
        "ProvisioningPolygon": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:exporttest.local:prov-000001",
                    "Name": "Provisioning",
                    "ServiceURN": "urn:emergency:service:sos.provisioning",
                    "State": "EX",
                    "County": "Test County",
                    "DateUpdate": "2026-01-01",
                    "geometry": box(0, 0, 1000, 1000),
                }
            ],
            crs="EPSG:2263",
        ),
    }


# ─── NENA_LAYER_ORDER tests ─────────────────────────────────────────────────


def test_nena_layer_order_starts_with_required():
    assert NENA_LAYER_ORDER[0] == "RoadCenterLine"
    assert "SiteStructureAddressPoint" in NENA_LAYER_ORDER
    assert "PsapPolygon" in NENA_LAYER_ORDER


# ─── GeoPackageExporter tests ───────────────────────────────────────────────


def test_exporter_init(export_spec):
    exporter = GeoPackageExporter(export_spec, SeedState.from_master(42))
    assert exporter.spec is export_spec


def test_export_creates_file(export_spec, sample_layers, tmp_path):
    output = tmp_path / "test.gpkg"
    result_path = export_geopackage(sample_layers, export_spec, SeedState.from_master(42), output)
    assert result_path.exists()
    assert result_path.stat().st_size > 0


def test_export_contains_metadata_layer(export_spec, sample_layers, tmp_path):
    output = tmp_path / "test_metadata.gpkg"
    export_geopackage(sample_layers, export_spec, SeedState.from_master(42), output)
    layers = gpd.read_file(output, layer="metadata")
    assert len(layers) > 0
    assert "key" in layers.columns
    assert "value" in layers.columns


def test_export_all_layers_written(export_spec, sample_layers, tmp_path):
    output = tmp_path / "test_all.gpkg"
    export_geopackage(sample_layers, export_spec, SeedState.from_master(42), output)
    gpd.read_file(output).columns.tolist() if False else None
    # Use pyogrio to list layers
    import pyogrio

    layer_names = pyogrio.list_layers(output)
    layer_names = [ln[0] for ln in layer_names]
    for layer_name in sample_layers:
        assert layer_name in layer_names, f"Layer {layer_name} not in export"


def test_export_geopackage_convenience(export_spec, sample_layers, tmp_path):
    output = tmp_path / "test_convenience.gpkg"
    result = export_geopackage(sample_layers, export_spec, SeedState.from_master(42), output)
    assert result == output
    assert output.stat().st_size > 0


def test_export_preserves_crs(export_spec, sample_layers, tmp_path):
    output = tmp_path / "test_crs.gpkg"
    export_geopackage(sample_layers, export_spec, SeedState.from_master(42), output)
    for layer_name in sample_layers:
        df = gpd.read_file(output, layer=layer_name)
        assert df.crs is not None, f"Layer {layer_name} lost CRS"
