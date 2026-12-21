"""
Tests for configuration models in synthgis.config.

Covers TownSpec, CRSConfig, StreetHierarchyConfig, ZoningConfig,
AddressingConfig, enum types, YAML loading, and validation rules.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from synthgis.config import (
    AddressingConfig,
    AddressingScheme,
    CRSConfig,
    ExtentConfig,
    RoadClass,
    StreetHierarchyConfig,
    StreetHierarchyLevelConfig,
    TownSpec,
    ZoningConfig,
    ZoningTypeConfig,
    load_town_spec,
)

# ─── Enum tests ─────────────────────────────────────────────────────────────


def test_road_class_values():
    assert RoadClass.INTERSTATE.value == "I"
    assert RoadClass.US_HIGHWAY.value == "US"
    assert RoadClass.STATE_HIGHWAY.value == "SH"
    assert RoadClass.COUNTY.value == "CO"
    assert RoadClass.LOCAL.value == "LO"
    assert RoadClass.PRIVATE.value == "PV"
    assert RoadClass.RAMP.value == "RA"


def test_addressing_scheme_values():
    assert AddressingScheme.GRID_QUADRANT.value == "grid_quadrant"
    assert AddressingScheme.MILE_MARKER.value == "mile_marker"
    assert AddressingScheme.SEQUENTIAL.value == "sequential"


# ─── CRSConfig tests ────────────────────────────────────────────────────────


def test_crs_config_defaults():
    crs = CRSConfig()
    assert crs.projected == "EPSG:2263"
    assert crs.geographic == "EPSG:4326"


def test_crs_config_invalid_crs():
    with pytest.raises(ValidationError):
        CRSConfig(projected="invalid_crs", geographic="EPSG:4326")
    with pytest.raises(ValidationError):
        CRSConfig(projected="EPSG:2263", geographic="not_epsg")


# ─── ExtentConfig tests ─────────────────────────────────────────────────────


def test_extent_properties():
    extent = ExtentConfig(minx=0, maxx=1000, miny=0, maxy=500)
    assert extent.width == 1000
    assert extent.height == 500
    assert extent.area_sqm == 500_000
    assert extent.area_sqkm == 0.5


# ─── StreetHierarchyLevelConfig tests ──────────────────────────────────────


def test_street_hierarchy_level_defaults():
    level = StreetHierarchyLevelConfig(
        target_length_km=10,
        spacing_m=500,
        road_class=RoadClass.LOCAL,
        speed_mph=25,
    )
    assert level.lanes == 2
    assert level.divided is False


def test_street_hierarchy_level_validation():
    with pytest.raises(ValidationError):
        StreetHierarchyLevelConfig(
            target_length_km=-1,  # ge=0 violated
            spacing_m=500,
            road_class=RoadClass.LOCAL,
            speed_mph=25,
        )
    with pytest.raises(ValidationError):
        StreetHierarchyLevelConfig(
            target_length_km=10,
            spacing_m=0,  # gt=0 violated
            road_class=RoadClass.LOCAL,
            speed_mph=25,
        )
    with pytest.raises(ValidationError):
        StreetHierarchyLevelConfig(
            target_length_km=10,
            spacing_m=500,
            road_class=RoadClass.LOCAL,
            speed_mph=4,  # ge=5 violated
        )


# ─── StreetHierarchyConfig tests ────────────────────────────────────────────


def test_street_hierarchy_total_target_km(small_spec):
    total = small_spec.street_hierarchy.total_target_km()
    expected = (
        small_spec.street_hierarchy.arterial.target_length_km
        + small_spec.street_hierarchy.collector.target_length_km
        + small_spec.street_hierarchy.local.target_length_km
    )
    assert total == expected


# ─── ZoningTypeConfig tests ─────────────────────────────────────────────────


def test_zoning_type_config_valid():
    zone = ZoningTypeConfig(
        proportion=0.5,
        min_parcel_sqm=500,
        max_parcel_sqm=2000,
        setback_m=6,
        building_coverage=0.35,
        floors=[1, 2],
    )
    assert zone.proportion == 0.5


def test_zoning_max_gt_min():
    with pytest.raises(ValidationError):
        ZoningTypeConfig(
            proportion=0.5,
            min_parcel_sqm=2000,
            max_parcel_sqm=500,  # max < min
            setback_m=6,
            building_coverage=0.35,
            floors=[1, 2],
        )


def test_zoning_proportion_out_of_range():
    with pytest.raises(ValidationError):
        ZoningTypeConfig(
            proportion=1.5,  # le=1 violated
            min_parcel_sqm=500,
            max_parcel_sqm=2000,
            setback_m=6,
            building_coverage=0.35,
            floors=[1, 2],
        )


# ─── ZoningConfig tests ─────────────────────────────────────────────────────


def test_zoning_proportions_sum_to_one(small_spec):
    # Should pass: 0.65 + 0.20 + 0.10 + 0.05 = 1.0
    small_spec.zoning.validate_proportions()  # no exception


def test_zoning_proportions_not_sum_to_one():
    zoning = ZoningConfig(
        residential=ZoningTypeConfig(
            proportion=0.5,
            min_parcel_sqm=400,
            max_parcel_sqm=2000,
            setback_m=6,
            building_coverage=0.35,
            floors=[1, 2],
        ),
        commercial=ZoningTypeConfig(
            proportion=0.5,
            min_parcel_sqm=1000,
            max_parcel_sqm=10000,
            setback_m=10,
            building_coverage=0.5,
            floors=[1, 3],
        ),
        industrial=ZoningTypeConfig(
            proportion=0.5,
            min_parcel_sqm=5000,
            max_parcel_sqm=50000,
            setback_m=15,
            building_coverage=0.6,
            floors=[1, 2],
        ),
        civic=ZoningTypeConfig(
            proportion=0.5,
            min_parcel_sqm=2000,
            max_parcel_sqm=20000,
            setback_m=10,
            building_coverage=0.4,
            floors=[1, 3],
        ),
    )
    # 0.5 * 4 = 2.0 != 1.0, should raise
    with pytest.raises(ValueError, match="must sum to 1.0"):
        zoning.validate_proportions()


# ─── TownSpec tests ─────────────────────────────────────────────────────────


def test_town_spec_defaults():
    spec = TownSpec(
        extent=ExtentConfig(minx=0, maxx=1000, miny=0, maxy=1000),
        street_hierarchy=StreetHierarchyConfig(
            arterial=StreetHierarchyLevelConfig(
                target_length_km=10,
                spacing_m=500,
                road_class=RoadClass.STATE_HIGHWAY,
                speed_mph=45,
            ),
            collector=StreetHierarchyLevelConfig(
                target_length_km=20,
                spacing_m=300,
                road_class=RoadClass.COUNTY,
                speed_mph=35,
            ),
            local=StreetHierarchyLevelConfig(
                target_length_km=50,
                spacing_m=100,
                road_class=RoadClass.LOCAL,
                speed_mph=25,
            ),
            cul_de_sac=StreetHierarchyLevelConfig(
                target_length_km=5,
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
    )
    assert spec.metadata.name == "Synthville"
    assert spec.seed is None


def test_town_spec_zoning_validation_on_creation():
    # Proportions don't sum to 1.0 → should raise on validation
    with pytest.raises(ValueError, match="must sum to 1.0"):
        TownSpec(
            extent=ExtentConfig(minx=0, maxx=1000, miny=0, maxy=1000),
            street_hierarchy=StreetHierarchyConfig(
                arterial=StreetHierarchyLevelConfig(
                    target_length_km=10,
                    spacing_m=500,
                    road_class=RoadClass.STATE_HIGHWAY,
                    speed_mph=45,
                ),
                collector=StreetHierarchyLevelConfig(
                    target_length_km=20,
                    spacing_m=300,
                    road_class=RoadClass.COUNTY,
                    speed_mph=35,
                ),
                local=StreetHierarchyLevelConfig(
                    target_length_km=50,
                    spacing_m=100,
                    road_class=RoadClass.LOCAL,
                    speed_mph=25,
                ),
                cul_de_sac=StreetHierarchyLevelConfig(
                    target_length_km=5,
                    spacing_m=50,
                    road_class=RoadClass.LOCAL,
                    speed_mph=15,
                ),
            ),
            zoning=ZoningConfig(
                residential=ZoningTypeConfig(
                    proportion=0.9,
                    min_parcel_sqm=400,
                    max_parcel_sqm=2000,
                    setback_m=6,
                    building_coverage=0.35,
                    floors=[1, 2],
                ),
                commercial=ZoningTypeConfig(
                    proportion=0.1,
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
        )


# ─── YAML loading tests ─────────────────────────────────────────────────────


def test_load_town_spec_from_yaml():
    path = Path("config/town_spec.yaml")
    assert path.exists(), "config/town_spec.yaml not found"
    spec = load_town_spec(path)
    assert isinstance(spec, TownSpec)
    assert spec.metadata.name == "Synthville"
    assert spec.seed == 42


def test_addressing_config_defaults():
    addr = AddressingConfig()
    assert addr.scheme == AddressingScheme.GRID_QUADRANT
    assert addr.quadrant_origin == "center"
    assert addr.base_interval == 100
    assert addr.parity == "even_odd"
