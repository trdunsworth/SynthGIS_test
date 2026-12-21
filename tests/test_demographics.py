"""Tests for the demographics population estimator and CLI wiring."""

from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import Polygon
from typer.testing import CliRunner

from synthgis.cli import app
from synthgis.demographics import estimate_population, nominal_units

runner = CliRunner()


def _buildings(rows, crs="EPSG:3857"):
    geoms = []
    for i in range(len(rows)):
        x = i * 20
        geoms.append(Polygon([(x, 0), (x + 10, 0), (x + 10, 10), (x, 10)]))
    return gpd.GeoDataFrame(rows, geometry=geoms, crs=crs)


def test_nominal_units_table():
    assert nominal_units("house", 1) == 1
    assert nominal_units("townhouse", 2) == 1
    assert nominal_units("duplex", 1) == 2
    assert nominal_units("apartment", 1) == 4
    assert nominal_units("apartment", 3) == 12
    assert nominal_units("unknown", 1) == 1


def test_estimate_population_units_and_envelope():
    b = _buildings(
        [
            {
                "zone_type": "residential",
                "building_type": "house",
                "floors": 1,
                "building_area": 100.0,
            },
            {
                "zone_type": "residential",
                "building_type": "duplex",
                "floors": 1,
                "building_area": 100.0,
            },
            {
                "zone_type": "residential",
                "building_type": "apartment",
                "floors": 2,
                "building_area": 200.0,
            },
            {
                "zone_type": "commercial",
                "building_type": "retail",
                "floors": 1,
                "building_area": 1000.0,
            },
        ]
    )
    est = estimate_population(b, household_size=2.5, vacancy_rate=0.1, sqm_per_person=40.0)
    # units: 1 + 2 + 8 = 11; occupied 9.9; pop = 24.75
    assert est.residential_buildings == 3
    assert est.residential_units == 11
    assert est.population == pytest.approx(24.75)
    # GFA residential = 100+100+400=600 -> floor-area pop 15
    assert est.population_floor_area == pytest.approx(15.0)
    assert est.population_low <= est.population <= est.population_high
    # daytime: commercial 1000 m2 / 20 = 50 employees
    assert est.daytime_population == pytest.approx(50.0)
    meta = est.to_metadata()
    assert meta["population_estimate"] == str(round(est.population))
    assert meta["household_size_assumed"] == "2.5"


def test_estimate_population_validates_assumptions():
    b = _buildings(
        [
            {
                "zone_type": "residential",
                "building_type": "house",
                "floors": 1,
                "building_area": 100.0,
            }
        ]
    )
    with pytest.raises(ValueError):
        estimate_population(b, vacancy_rate=1.5)
    with pytest.raises(ValueError):
        estimate_population(b, household_size=0)
    with pytest.raises(ValueError):
        estimate_population(b, sqm_per_person=0)


def test_population_cli_json(tmp_path: Path):
    b = _buildings(
        [
            {
                "zone_type": "residential",
                "building_type": "house",
                "floors": 1,
                "building_area": 100.0,
            },
            {
                "zone_type": "residential",
                "building_type": "apartment",
                "floors": 1,
                "building_area": 100.0,
            },
        ]
    )
    gpkg = tmp_path / "town.gpkg"
    b.to_file(gpkg, layer="BuildingFootprint", driver="GPKG")
    result = runner.invoke(
        app, ["population", str(gpkg), "--json", "--household-size", "2.0", "--vacancy-rate", "0"]
    )
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["residential_units"] == 5.0  # 1 + 4
    assert data["population"] == 10


def test_population_cli_missing_file(tmp_path: Path):
    result = runner.invoke(app, ["population", str(tmp_path / "nope.gpkg")])
    assert result.exit_code != 0
