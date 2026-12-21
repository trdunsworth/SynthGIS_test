"""
Tests for the SynthGIS terminal user interface (synthgis.tui).

The interactive menu itself needs a TTY, so these tests cover the pure
command builders, command preview quoting, subprocess execution plumbing,
GeoPackage inspection, and the non-interactive --version/--check entry
points. The menu loop is exercised by feeding it scripted stdin in manual
testing (see USERS_GUIDE.md § TUI).
"""

from __future__ import annotations

import sys
from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import Point

from synthgis.tui import (
    build_buildings_3d_argv,
    build_export_graph_argv,
    build_generate_argv,
    build_serve_lost_argv,
    build_serve_routing_argv,
    build_validate_argv,
    cli_argv,
    inspect_geopackage,
    main,
    preview_command,
    run_command,
)


def test_cli_argv_uses_module_form():
    argv = cli_argv("version")
    assert argv[0] == sys.executable
    assert argv[1:] == ["-m", "synthgis.cli", "version"]


def test_build_generate_argv_defaults():
    argv = build_generate_argv("config/town_spec.yaml", "output/town.gpkg")
    assert argv[3:] == [
        "generate",
        "--config",
        "config/town_spec.yaml",
        "--output",
        "output/town.gpkg",
        "--validate",
    ]
    assert "--3d" not in argv
    assert "--seed" not in argv
    assert "--qc" not in argv


def test_build_generate_argv_full_options():
    argv = build_generate_argv(
        "spec.yaml",
        "out.gpkg",
        seed=7,
        buildings_3d=True,
        validate=False,
        postgis="postgresql://u:p@db/town",
        qc=True,
        pgrouting="out.sql",
        export_graph="graph.pkl",
    )
    assert "--seed" in argv and argv[argv.index("--seed") + 1] == "7"
    assert "--3d" in argv
    assert "--no-validate" in argv
    assert "--pgrouting" in argv and "out.sql" in argv
    assert "--export-graph" in argv and "graph.pkl" in argv
    assert "--postgis" in argv and "--qc" in argv


def test_build_generate_argv_qc_only_with_postgis():
    argv = build_generate_argv("s.yaml", "o.gpkg", qc=True)
    assert "--qc" not in argv
    assert "--postgis" not in argv


def test_build_validate_argv():
    assert build_validate_argv("town.gpkg")[3:] == ["validate", "town.gpkg"]
    argv = build_validate_argv("town.gpkg", config="s.yaml", postgis="postgresql://x")
    assert argv[3:] == [
        "validate",
        "town.gpkg",
        "--config",
        "s.yaml",
        "--postgis",
        "postgresql://x",
    ]


def test_build_misc_argvs():
    assert build_export_graph_argv("t.gpkg", "g.pkl")[3:] == [
        "export-graph",
        "t.gpkg",
        "--output",
        "g.pkl",
    ]
    assert build_buildings_3d_argv("t.gpkg", "t3d.gpkg", dem="dem.tif")[3:] == [
        "buildings-3d",
        "t.gpkg",
        "--output",
        "t3d.gpkg",
        "--dem",
        "dem.tif",
    ]
    routing = build_serve_routing_argv("t.gpkg", port=9000, graph_pickle="g.pkl")
    assert routing[3:] == [
        "serve-routing",
        "t.gpkg",
        "--host",
        "0.0.0.0",
        "--port",
        "9000",
        "--graph-pickle",
        "g.pkl",
    ]
    assert build_serve_lost_argv("t.gpkg")[3:] == [
        "serve-lost",
        "t.gpkg",
        "--host",
        "0.0.0.0",
        "--port",
        "8001",
    ]


def test_preview_command_quotes_spaces():
    preview = preview_command(["synthgis", "generate", "--output", "my town.gpkg"])
    assert "'my town.gpkg'" in preview or '"my town.gpkg"' in preview


def test_run_command_returns_exit_code():
    assert run_command([sys.executable, "-c", "raise SystemExit(0)"]) == 0
    assert run_command([sys.executable, "-c", "raise SystemExit(3)"]) == 3


def test_inspect_missing_file_raises(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        inspect_geopackage(tmp_path / "nope.gpkg")


def test_inspect_geopackage_counts(tmp_path: Path):
    path = tmp_path / "sample.gpkg"
    gdf = gpd.GeoDataFrame(
        {"NGUID": ["a", "b"]}, geometry=[Point(0, 0), Point(1, 1)], crs="EPSG:3857"
    )
    gdf.to_file(path, layer="RoadCenterLine", driver="GPKG")
    rows = dict(inspect_geopackage(path))
    assert rows == {"RoadCenterLine": 2}


def test_main_version_and_check(capsys):
    assert main(["--version"]) == 0
    assert "SynthGIS v" in capsys.readouterr().out
    assert main(["--check"]) == 0
    assert "TUI OK" in capsys.readouterr().out
