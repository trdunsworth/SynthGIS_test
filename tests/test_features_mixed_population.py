"""Tests: building-type weights, mixed-use, features, population target."""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import Polygon
from typer.testing import CliRunner

from synthgis.buildings.footprints import generate_building_footprints
from synthgis.cli import app
from synthgis.config import (
    CRSConfig,
    ExtentConfig,
    FeatureConfig,
    MetadataConfig,
    MixedUseConfig,
    PopulationConfig,
    RoadClass,
    StreetHierarchyConfig,
    StreetHierarchyLevelConfig,
    TownSpec,
    ZoningConfig,
    ZoningTypeConfig,
    load_town_spec,
)
from synthgis.demographics import calibrate_population, estimate_population
from synthgis.features import generate_features
from synthgis.seeding import SeedState

runner = CliRunner()


def _lvl(cls=RoadClass.LOCAL, spacing=200):
    return StreetHierarchyLevelConfig(
        target_length_km=5, spacing_m=spacing, road_class=cls, speed_mph=25
    )


def make_spec(**overrides) -> TownSpec:
    spec = TownSpec(
        metadata=MetadataConfig(
            name="T", state="TS", county="C", municipality="Tville", nguid_domain="test.local"
        ),
        crs=CRSConfig(projected="EPSG:3857"),
        extent=ExtentConfig(minx=0, maxx=1000, miny=0, maxy=1000),
        street_hierarchy=StreetHierarchyConfig(
            arterial=_lvl(RoadClass.STATE_HIGHWAY, 500),
            collector=_lvl(spacing=300),
            local=_lvl(),
            cul_de_sac=_lvl(spacing=100),
        ),
        zoning=ZoningConfig(
            residential=ZoningTypeConfig(
                proportion=0.7,
                min_parcel_sqm=100,
                max_parcel_sqm=10000,
                setback_m=5,
                building_coverage=0.4,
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
        seed=42,
    )
    for k, v in overrides.items():
        setattr(spec, k, v)
    return spec


def _parcels(zone="residential", n=6):
    polys = [
        Polygon([(i * 100, 0), (i * 100 + 100, 0), (i * 100 + 100, 100), (i * 100, 100)])
        for i in range(n)
    ]
    return gpd.GeoDataFrame(
        [{"parcel_id": i, "zone_type": zone, "geometry": p} for i, p in enumerate(polys)],
        crs="EPSG:3857",
    )


def _buildings(rows):
    geoms = []
    for i in range(len(rows)):
        x = i * 20
        geoms.append(Polygon([(x, 0), (x + 10, 0), (x + 10, 10), (x, 10)]))
    return gpd.GeoDataFrame(rows, geometry=geoms, crs="EPSG:3857")


# ─── Building-type weights ──────────────────────────────────────────────────


def test_building_type_weights_apartment_only():
    spec = make_spec()
    spec.zoning.residential.building_type_weights = {"apartment": 1.0}
    out = generate_building_footprints(_parcels(), spec, SeedState.from_master(42))
    assert len(out) > 0
    assert set(out["building_type"]) == {"apartment"}


def test_building_type_weights_house_dominant():
    spec = make_spec()
    spec.zoning.residential.building_type_weights = {"house": 9, "apartment": 1}
    out = generate_building_footprints(_parcels(n=30), spec, SeedState.from_master(42))
    frac_house = (out["building_type"] == "house").mean()
    assert frac_house > 0.6


def test_building_type_weights_invalid():
    with pytest.raises(ValueError):
        ZoningTypeConfig(
            proportion=0.5,
            min_parcel_sqm=100,
            max_parcel_sqm=1000,
            setback_m=5,
            building_coverage=0.4,
            floors=[1],
            building_type_weights={"house": -1},
        )


# ─── Mixed-use ──────────────────────────────────────────────────────────────


def test_mixed_use_buildings():
    spec = make_spec()
    spec.mixed_use = MixedUseConfig(
        enabled=True, share=1.0, commercial_floors=1, residential_floors=[3]
    )
    out = generate_building_footprints(_parcels(zone="commercial"), spec, SeedState.from_master(42))
    mixed = out[out["building_type"] == "mixed_use"]
    assert len(mixed) > 0
    assert (mixed["mixed_use"] == True).all()  # noqa: E712
    assert (mixed["commercial_floors"] == 1).all()
    assert (mixed["residential_floors"] == 3).all()
    assert (mixed["floors"] == 4).all()


def test_mixed_use_demographics_counts_residential_portion():
    b = _buildings(
        [
            {
                "zone_type": "commercial",
                "building_type": "mixed_use",
                "mixed_use": True,
                "floors": 4,
                "residential_floors": 3,
                "commercial_floors": 1,
                "building_area": 200.0,
            },
        ]
    )
    est = estimate_population(b, household_size=2.5, vacancy_rate=0.0)
    # residential: 3 floors x 4 = 12 units -> 30 people; residential GFA 200*3
    assert est.residential_units == 12
    assert est.population == pytest.approx(30)
    assert est.residential_gfa_sqm == pytest.approx(600)
    # daytime: only the retail floor counts -> 200 m2 / 20 = 10 employees
    assert est.daytime_population == pytest.approx(10)


# ─── Features ───────────────────────────────────────────────────────────────


def _blocks(n_side=5, cell=200):
    polys, ids = [], []
    for i in range(n_side):
        for j in range(n_side):
            polys.append(
                Polygon(
                    [
                        (i * cell, j * cell),
                        ((i + 1) * cell, j * cell),
                        ((i + 1) * cell, (j + 1) * cell),
                        (i * cell, (j + 1) * cell),
                    ]
                )
            )
            ids.append(i * n_side + j)
    return gpd.GeoDataFrame(
        {"block_id": ids, "zone_type": "residential"}, geometry=polys, crs="EPSG:3857"
    )


def test_university_feature():
    spec = make_spec()
    spec.features = [
        FeatureConfig(
            type="university", name="State U", area_sqm=160_000, building_count=8, students=1000
        )
    ]
    result = generate_features(spec, SeedState.from_master(42), _blocks())
    assert len(result.sites) == 1
    assert result.sites.iloc[0]["feature_name"] == "State U"
    assert len(result.used_block_positions) >= 1
    assert len(result.buildings) > 0
    assert set(result.buildings["feature_type"]) == {"university"}
    assert set(result.buildings["zone_type"]) == {"civic"}
    assert result.buildings["feature_daytime"].sum() == pytest.approx(1000, rel=0.01)
    # buildings sit inside the consumed blocks
    site = result.sites.geometry.iloc[0]
    assert all(g.within(site.buffer(1)) for g in result.buildings.geometry)


def test_industrial_park_and_corporate_campus():
    spec = make_spec()
    spec.features = [
        FeatureConfig(type="industrial_park", area_sqm=160_000),
        FeatureConfig(type="corporate_campus", area_sqm=160_000, building_count=5),
    ]
    result = generate_features(spec, SeedState.from_master(42), _blocks())
    assert len(result.sites) == 2
    kinds = set(result.sites["feature_type"])
    assert kinds == {"industrial_park", "corporate_campus"}
    zones = set(result.buildings["zone_type"])
    assert zones <= {"industrial", "commercial"}


def test_county_seat_feature_anchors():
    spec = make_spec()
    spec.features = [FeatureConfig(type="county_seat", name="Seat County")]
    result = generate_features(spec, SeedState.from_master(42), _blocks())
    assert len(result.sites) == 1
    types = set(result.buildings["building_type"])
    # Defining county buildings are guaranteed, not just weighted
    assert {"courthouse", "county_administration", "sheriff_office"} <= types
    assert set(result.buildings["zone_type"]) == {"civic"}
    assert set(result.buildings["feature_name"]) == {"Seat County"}


def test_civic_center_feature_anchors():
    spec = make_spec()
    spec.features = [FeatureConfig(type="civic_center", building_count=6, employees=800)]
    result = generate_features(spec, SeedState.from_master(42), _blocks())
    types = set(result.buildings["building_type"])
    assert {"city_hall", "police_headquarters"} <= types
    assert result.buildings["feature_daytime"].sum() == pytest.approx(800, rel=0.01)


def test_no_features_by_default():
    spec = make_spec()
    result = generate_features(spec, SeedState.from_master(42), _blocks())
    assert len(result.buildings) == 0 and len(result.sites) == 0


# ─── Population calibration ─────────────────────────────────────────────────


def _houses(n=10):
    return _buildings(
        [
            {
                "zone_type": "residential",
                "building_type": "house",
                "floors": 1,
                "building_area": 100.0,
            }
            for _ in range(n)
        ]
    )


def test_calibrate_increases_population():
    b = _houses(10)  # 10 units -> 25 people at hh 2.5, no vacancy
    out, info = calibrate_population(
        b, 50, tolerance=0.1, household_size=2.5, vacancy_rate=0.0, max_residential_floors=2
    )
    assert info["target_met"] is True
    assert estimate_population(
        out, household_size=2.5, vacancy_rate=0.0
    ).population == pytest.approx(50, abs=5)


def test_calibrate_decreases_population():
    b = _buildings(
        [
            {
                "zone_type": "residential",
                "building_type": "apartment",
                "floors": 2,
                "building_area": 200.0,
            }
            for _ in range(10)
        ]
    )
    # 80 units -> 200 people; target 50
    out, info = calibrate_population(
        b, 50, tolerance=0.15, household_size=2.5, vacancy_rate=0.0, max_residential_floors=2
    )
    assert info["target_met"] is True
    pop = estimate_population(out, household_size=2.5, vacancy_rate=0.0).population
    assert pop == pytest.approx(50, abs=8)


def test_calibrate_protects_feature_buildings():
    b = _buildings(
        [
            {
                "zone_type": "civic",
                "building_type": "university_dormitory",
                "floors": 4,
                "building_area": 500.0,
                "feature_type": "university",
                "feature_name": "State U",
            },
            *[
                {
                    "zone_type": "residential",
                    "building_type": "house",
                    "floors": 1,
                    "building_area": 100.0,
                }
                for _ in range(10)
            ],
        ]
    )
    out, info = calibrate_population(
        b, 30, tolerance=0.15, household_size=2.5, vacancy_rate=0.0, max_residential_floors=2
    )
    dorms = out[out["building_type"] == "university_dormitory"]
    assert len(dorms) == 1 and int(dorms.iloc[0]["floors"]) == 4


# ─── Config round-trip + CLI integration ────────────────────────────────────


def test_new_config_blocks_roundtrip(tmp_path: Path):
    spec = make_spec()
    spec.zoning.residential.building_type_weights = {
        "house": 6,
        "apartment": 2,
        "duplex": 1,
        "townhouse": 1,
    }
    spec.mixed_use = MixedUseConfig(enabled=True, share=0.4)
    spec.features = [
        FeatureConfig(type="university", name="State U", students=5000),
        FeatureConfig(type="industrial_park"),
    ]
    spec.population = PopulationConfig(target=10000, tolerance=0.2)
    path = tmp_path / "spec.yaml"
    spec.to_yaml(path)
    back = load_town_spec(path)
    assert back.zoning.residential.building_type_weights["apartment"] == 2
    assert back.mixed_use.enabled is True and back.mixed_use.share == 0.4
    assert [f.type.value for f in back.features] == ["university", "industrial_park"]
    assert back.features[0].students == 5000
    assert back.population.target == 10000 and back.population.tolerance == 0.2


def test_generate_with_features_and_population_target(tmp_path: Path):
    spec = make_spec()
    spec.extent = ExtentConfig(minx=0, maxx=2000, miny=0, maxy=2000)
    spec.features = [FeatureConfig(type="industrial_park", area_sqm=120_000)]
    spec_path = tmp_path / "spec.yaml"
    spec.to_yaml(spec_path)
    out = tmp_path / "town.gpkg"
    result = runner.invoke(
        app,
        [
            "generate",
            "-c",
            str(spec_path),
            "-o",
            str(out),
            "--no-validate",
            "--population-target",
            "800",
        ],
    )
    assert result.exit_code == 0, result.output
    b = gpd.read_file(out, layer="BuildingFootprint")
    assert "industrial_park" in set(b["feature_type"].dropna())
    meta = gpd.read_file(out, layer="metadata")
    md = dict(zip(meta["key"], meta["value"], strict=False))
    assert md.get("population_target") == "800"
    assert "population_estimate" in md
