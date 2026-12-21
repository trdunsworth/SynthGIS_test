"""
Regression tests for the wiring fixes:

- TownSpec terrain/h3/buildings_3d/services blocks + to_yaml round-trip
- Address ranges actually written back onto centerlines (parity honored)
- pgRouting SQL stamps the town CRS SRID (not hardcoded 3857)
- buildings_3d config honors spec floor height / roofs
- CLI: validate --esda / --raster-check, nena-report, buildings-3d
  --config/--seed, generate --dem
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import pytest
from shapely.geometry import LineString
from typer.testing import CliRunner

from synthgis.cli import app
from synthgis.config import load_town_spec
from synthgis.seeding import SeedState


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture
def tiny_spec(tmp_path: Path) -> Path:
    """Small metre-CRS town spec derived from the shipped example."""
    spec = load_town_spec("config/town_spec.yaml")
    spec.seed = 7
    spec.crs.projected = "EPSG:3857"
    spec.metadata.name = "Tiny"
    spec.extent.minx, spec.extent.miny = 0, 0
    spec.extent.maxx, spec.extent.maxy = 2000, 2000
    spec.street_hierarchy.arterial.spacing_m = 1000
    spec.street_hierarchy.collector.spacing_m = 500
    spec.street_hierarchy.local.spacing_m = 250
    spec.operational.fire_stations = 1
    spec.operational.police_stations = 1
    spec.operational.ems_stations = 1
    spec.operational.response_zones_per_service = 1
    p = tmp_path / "tiny.yaml"
    spec.to_yaml(p)
    return p


def _small_dem(tmp_path: Path, crs="EPSG:3857") -> Path:
    import rasterio
    from rasterio.transform import from_bounds

    dem_path = tmp_path / "dem.tif"
    width = height = 20
    transform = from_bounds(0, 0, 2000, 2000, width, height)
    data = np.tile((np.arange(height) * 5).astype(np.float32)[:, None], (1, width))
    with rasterio.open(
        dem_path,
        "w",
        driver="GTiff",
        height=height,
        width=width,
        count=1,
        dtype=np.float32,
        crs=crs,
        transform=transform,
        nodata=-9999,
    ) as dst:
        dst.write(data, 1)
    return dem_path


# ─── Config schema ──────────────────────────────────────────────────────────


def test_shipped_spec_has_new_blocks():
    spec = load_town_spec("config/town_spec.yaml")
    assert spec.terrain.max_grade_pct == 8.0
    assert spec.h3.resolution == 9
    assert spec.buildings_3d.floor_height_m == 3.0
    assert spec.services.routing.port == 8000
    assert spec.services.lost.port == 8001


def test_to_yaml_roundtrip(tmp_path: Path):
    spec = load_town_spec("config/town_spec.yaml")
    out = tmp_path / "roundtrip.yaml"
    spec.to_yaml(out)
    spec2 = load_town_spec(out)
    assert spec2.seed == spec.seed
    assert spec2.crs.projected == spec.crs.projected
    assert spec2.terrain.max_grade_pct == spec.terrain.max_grade_pct
    assert spec2.street_hierarchy.arterial.road_class == spec.street_hierarchy.arterial.road_class


# ─── Addressing write-back ──────────────────────────────────────────────────


def _streets() -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(
        {
            "St_Name": ["Main St"] * 3,
            "geometry": [
                LineString([(0, 0), (500, 0)]),
                LineString([(500, 0), (1000, 0)]),
                LineString([(1000, 0), (1500, 0)]),
            ],
        },
        crs="EPSG:3857",
    )


def test_address_ranges_written_back(tiny_spec: Path):
    from synthgis.streets.addressing import assign_address_ranges

    spec = load_town_spec(tiny_spec)
    out = assign_address_ranges(_streets(), gpd.GeoDataFrame(), spec, SeedState.from_master(42))
    assert (out["FromAddr_L"] > 0).all()
    assert (out["FromAddr_R"] > 0).all()
    assert (out["ToAddr_L"] >= out["FromAddr_L"]).all()
    assert set(out["Parity_L"]) == {"E"}
    assert set(out["Parity_R"]) == {"O"}


def test_addressing_parity_config_honored(tiny_spec: Path):
    from synthgis.streets.addressing import assign_address_ranges

    spec = load_town_spec(tiny_spec)
    spec.addressing.parity = "all_even"
    out = assign_address_ranges(_streets(), gpd.GeoDataFrame(), spec, SeedState.from_master(42))
    assert set(out["Parity_L"]) == {"E"}
    assert set(out["Parity_R"]) == {"E"}


# ─── pgRouting SRID ─────────────────────────────────────────────────────────


def test_pgrouting_uses_town_srid(tmp_path: Path):
    from synthgis.routing import export_pgrouting_sql

    spec = load_town_spec("config/town_spec.yaml")  # EPSG:2263
    graph = nx.MultiGraph()
    graph.add_node((0.0, 0.0))
    graph.add_node((100.0, 0.0))
    graph.add_edge(
        (0.0, 0.0),
        (100.0, 0.0),
        length=100,
        speed_mph=25,
        road_class="LO",
        lanes=2,
        one_way="B",
        travel_time=1.0,
    )
    out = tmp_path / "routing.sql"
    export_pgrouting_sql(graph, spec, out)
    sql = out.read_text()
    assert "GEOMETRY(Point, 2263)" in sql
    assert "GEOMETRY(LineString, 2263)" in sql
    assert ", 3857)" not in sql


# ─── 3D building config ─────────────────────────────────────────────────────


def test_building3d_config_honors_spec(tiny_spec: Path):
    from synthgis.buildings.building_3d import RoofType, create_building_3d_config

    spec = load_town_spec(tiny_spec)
    spec.buildings_3d.floor_height_m = 4.2
    spec.buildings_3d.roof_type_by_zone["residential"] = "flat"
    cfg = create_building_3d_config(spec, "residential")
    assert cfg.floor_height_m == 4.2
    assert cfg.roof_type == RoofType.FLAT


# ─── Topology noding + export overwrite ─────────────────────────────────────


def test_clean_topology_nodes_crossings():
    from synthgis.streets.topology import clean_topology

    gdf = gpd.GeoDataFrame(
        [
            {
                "geometry": LineString([(0, 0), (200, 0)]),
                "NGUID": "urn:emergency:uid:gid:test.local:rcl-000001",
            },
            {
                "geometry": LineString([(100, -100), (100, 100)]),
                "NGUID": "urn:emergency:uid:gid:test.local:rcl-000002",
            },
        ],
        crs="EPSG:3857",
    )
    out = clean_topology(gdf)
    assert len(out) == 4  # both lines split at the crossing
    assert out["NGUID"].nunique() == 4  # segment ids stay unique


def test_export_overwrites_existing_file(tmp_path: Path):
    from synthgis.config import load_town_spec
    from synthgis.export.geopackage import export_geopackage
    from synthgis.seeding import SeedState

    spec = load_town_spec("config/town_spec.yaml")
    layers = {
        "RoadCenterLine": gpd.GeoDataFrame(
            {"NGUID": ["urn:emergency:uid:gid:t.local:rcl-000001"]},
            geometry=[LineString([(0, 0), (10, 0)])],
            crs="EPSG:3857",
        )
    }
    out = tmp_path / "town.gpkg"
    export_geopackage(layers, spec, SeedState.from_master(1), out)
    export_geopackage(layers, spec, SeedState.from_master(1), out)  # again
    assert len(gpd.read_file(out, layer="RoadCenterLine")) == 1  # not appended


# ─── CLI validate --esda / --raster-check ───────────────────────────────────


def test_validate_esda_and_raster(runner: CliRunner, tiny_spec: Path, tmp_path: Path):
    out = tmp_path / "town.gpkg"
    result = runner.invoke(app, ["generate", "-c", str(tiny_spec), "-o", str(out), "--no-validate"])
    assert result.exit_code == 0, result.output

    dem = _small_dem(tmp_path)
    result = runner.invoke(
        app, ["validate", str(out), "--esda", "--raster-check", "--dem", str(dem)]
    )
    assert result.exit_code == 0, result.output
    assert "Moran" in result.output
    assert "DEM" in result.output


def test_validate_raster_no_dem(runner: CliRunner, tiny_spec: Path, tmp_path: Path):
    out = tmp_path / "town.gpkg"
    result = runner.invoke(app, ["generate", "-c", str(tiny_spec), "-o", str(out), "--no-validate"])
    assert result.exit_code == 0, result.output
    result = runner.invoke(app, ["validate", str(out), "--raster-check"])
    assert result.exit_code == 0, result.output
    assert "skipping raster check" in " ".join(result.output.split())


# ─── CLI nena-report ────────────────────────────────────────────────────────


def test_nena_report(runner: CliRunner, tmp_path: Path):
    schema = Path("config/nena_schema_v3.yaml")
    if not schema.exists():
        pytest.skip("nena schema fixture unavailable")
    out = tmp_path / "report.xlsx"
    result = runner.invoke(app, ["nena-report", "--schema", str(schema), "--output", str(out)])
    assert result.exit_code == 0, result.output
    assert out.exists() and out.stat().st_size > 0
    from openpyxl import load_workbook

    wb = load_workbook(out, read_only=True)
    assert "Summary" in wb.sheetnames
    assert len(wb.sheetnames) > 1


# ─── CLI buildings-3d --config/--seed + generate --dem/3D layers ────────────


def test_generate_dem_and_buildings3d(runner: CliRunner, tiny_spec: Path, tmp_path: Path):
    dem = _small_dem(tmp_path)
    out = tmp_path / "town.gpkg"
    result = runner.invoke(
        app, ["generate", "-c", str(tiny_spec), "-o", str(out), "--dem", str(dem), "--no-validate"]
    )
    assert result.exit_code == 0, result.output

    import pyogrio

    layers = {name for name, _ in pyogrio.list_layers(out)}
    assert {"Parcel", "BuildingFootprint"} <= layers

    rcl = gpd.read_file(out, layer="RoadCenterLine")
    assert "exceeds_max_grade" in rcl.columns
    parcels = gpd.read_file(out, layer="Parcel")
    assert "ground_elevation" in parcels.columns

    # buildings-3d with explicit config + seed
    out3d = tmp_path / "town3d.gpkg"
    result = runner.invoke(
        app, ["buildings-3d", str(out), "-o", str(out3d), "-c", str(tiny_spec), "--seed", "7"]
    )
    assert result.exit_code == 0, result.output
    b3d = gpd.read_file(out3d, layer="Building3D")
    assert len(b3d) > 0
    assert "height_m" in b3d.columns


def test_generate_h3_layers(runner: CliRunner, tiny_spec: Path, tmp_path: Path):
    spec = load_town_spec(tiny_spec)
    spec.h3.enabled = True
    spec.h3.zones_as_h3 = True
    spec.h3.resolution = 8
    cfg = tmp_path / "h3.yaml"
    spec.to_yaml(cfg)
    out = tmp_path / "town.gpkg"
    result = runner.invoke(app, ["generate", "-c", str(cfg), "-o", str(out), "--no-validate"])
    assert result.exit_code == 0, result.output
    import pyogrio

    layers = {name for name, _ in pyogrio.list_layers(out)}
    assert "FireZoneH3Polygon" in layers
