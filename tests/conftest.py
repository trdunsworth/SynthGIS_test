"""
Shared pytest fixtures for SynthGIS tests.

Provides small, deterministic fixtures for fast unit testing of
individual modules without running the full generation pipeline.
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import LineString, Polygon, box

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


@pytest.fixture
def small_spec() -> TownSpec:
    """A minimal TownSpec with a small extent for fast tests."""
    return TownSpec(
        metadata=MetadataConfig(
            name="TestTown",
            state="TS",
            county="Test County",
            municipality="Testville",
            nguid_domain="test.local",
            disclaimer="SYNTHETIC DATA - NOT FOR OPERATIONAL USE",
        ),
        crs=CRSConfig(projected="EPSG:2263", geographic="EPSG:4326"),
        extent=ExtentConfig(minx=0, maxx=10000, miny=0, maxy=10000),
        street_hierarchy=StreetHierarchyConfig(
            arterial=StreetHierarchyLevelConfig(
                target_length_km=10,
                spacing_m=1000,
                road_class=RoadClass.STATE_HIGHWAY,
                speed_mph=45,
                lanes=2,
                divided=False,
            ),
            collector=StreetHierarchyLevelConfig(
                target_length_km=20,
                spacing_m=300,
                road_class=RoadClass.COUNTY,
                speed_mph=35,
                lanes=2,
                divided=False,
            ),
            local=StreetHierarchyLevelConfig(
                target_length_km=50,
                spacing_m=100,
                road_class=RoadClass.LOCAL,
                speed_mph=25,
                lanes=2,
                divided=False,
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
                proportion=0.65,
                min_parcel_sqm=400,
                max_parcel_sqm=2000,
                setback_m=6,
                building_coverage=0.35,
                floors=[1, 2],
            ),
            commercial=ZoningTypeConfig(
                proportion=0.20,
                min_parcel_sqm=1000,
                max_parcel_sqm=10000,
                setback_m=10,
                building_coverage=0.50,
                floors=[1, 3],
            ),
            industrial=ZoningTypeConfig(
                proportion=0.10,
                min_parcel_sqm=5000,
                max_parcel_sqm=50000,
                setback_m=15,
                building_coverage=0.60,
                floors=[1, 2],
            ),
            civic=ZoningTypeConfig(
                proportion=0.05,
                min_parcel_sqm=2000,
                max_parcel_sqm=20000,
                setback_m=10,
                building_coverage=0.40,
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
def seed_state(small_spec: TownSpec) -> SeedState:
    """A SeedState with a fixed master seed."""
    return SeedState.from_master(small_spec.seed or 42)


@pytest.fixture
def sample_streets() -> gpd.GeoDataFrame:
    """A simple street network with intersecting lines forming blocks."""
    lines = [
        LineString([(0, 0), (1000, 0)]),  # E-W street at y=0
        LineString([(0, 1000), (1000, 1000)]),  # E-W street at y=1000
        LineString([(0, 0), (0, 1000)]),  # N-S street at x=0
        LineString([(1000, 0), (1000, 1000)]),  # N-S street at x=1000
        LineString([(500, 0), (500, 1000)]),  # N-S street at x=500
    ]
    records = []
    for i, line in enumerate(lines):
        records.append(
            {
                "NGUID": f"urn:emergency:uid:gid:test.local:rcl-{i + 1:06d}",
                "St_Name": f"Street {i + 1}",
                "RoadClass": "LO",
                "SpeedLimit": 25,
                "Lanes": 2,
                "OneWay": "B",
                "FromAddr_L": 100,
                "ToAddr_L": 200,
                "FromAddr_R": 101,
                "ToAddr_R": 201,
                "Parity_L": "E",
                "Parity_R": "O",
                "State": "TS",
                "County": "Test County",
                "Inc_Muni": "Testville",
                "DateUpdate": "2026-01-01",
                "DataSource": "SYNTHETIC",
                "Disclaimer": "SYNTHETIC DATA - NOT FOR OPERATIONAL USE",
                "geometry": line,
            }
        )
    return gpd.GeoDataFrame(records, crs="EPSG:2263")


@pytest.fixture
def sample_blocks() -> gpd.GeoDataFrame:
    """Sample block polygons forming a simple grid."""
    polys = [
        Polygon([(0, 0), (500, 0), (500, 500), (0, 500)]),
        Polygon([(500, 0), (1000, 0), (1000, 500), (500, 500)]),
        Polygon([(0, 500), (500, 500), (500, 1000), (0, 1000)]),
        Polygon([(500, 500), (1000, 500), (1000, 1000), (500, 1000)]),
    ]
    records = []
    for i, poly in enumerate(polys):
        records.append(
            {
                "block_id": i,
                "geometry": poly,
            }
        )
    return gpd.GeoDataFrame(records, crs="EPSG:2263")


@pytest.fixture
def sample_parcels(sample_blocks: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Sample parcel polygons within blocks."""
    records = []
    pid = 0
    for _, block in sample_blocks.iterrows():
        # Split each block into 2 parcels
        bounds = block.geometry.bounds
        midx = (bounds[0] + bounds[2]) / 2
        p1 = Polygon(
            [(bounds[0], bounds[1]), (midx, bounds[1]), (midx, bounds[3]), (bounds[0], bounds[3])]
        )
        p2 = Polygon(
            [(midx, bounds[1]), (bounds[2], bounds[1]), (bounds[2], bounds[3]), (midx, bounds[3])]
        )
        for p in [p1, p2]:
            records.append(
                {
                    "parcel_id": pid,
                    "zone_type": "residential",
                    "block_id": block["block_id"],
                    "geometry": p,
                }
            )
            pid += 1
    return gpd.GeoDataFrame(records, crs="EPSG:2263")


@pytest.fixture
def sample_buildings(sample_parcels: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Sample building footprints within parcels."""
    records = []
    for i, parcel in sample_parcels.iterrows():
        bounds = parcel.geometry.bounds
        midx = (bounds[0] + bounds[2]) / 2
        midy = (bounds[1] + bounds[3]) / 2
        # Small building in center of parcel
        b = Polygon(
            [
                (midx - 10, midy - 10),
                (midx + 10, midy - 10),
                (midx + 10, midy + 10),
                (midx - 10, midy + 10),
            ]
        )
        records.append(
            {
                "building_id": i,
                "parcel_id": parcel["parcel_id"],
                "zone_type": parcel["zone_type"],
                "floors": 2,
                "building_type": "house",
                "geometry": b,
            }
        )
    return gpd.GeoDataFrame(records, crs="EPSG:2263")


@pytest.fixture
def sample_boundaries() -> dict[str, gpd.GeoDataFrame]:
    """Sample service boundary polygons."""
    town_box = box(0, 0, 10000, 10000)
    return {
        "provisioning": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:test.local:prov-000001",
                    "Name": "Testville Provisioning Boundary",
                    "ServiceURN": "urn:emergency:service:sos.provisioning",
                    "State": "TS",
                    "County": "Test County",
                    "DateUpdate": "2026-01-01",
                    "DataSource": "SYNTHETIC",
                    "Disclaimer": "SYNTHETIC DATA - NOT FOR OPERATIONAL USE",
                    "geometry": town_box,
                }
            ],
            crs="EPSG:2263",
        ),
        "psap": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:test.local:psap-000001",
                    "Name": "Testville PSAP 1",
                    "ServiceURN": "urn:emergency:service:sos.psap",
                    "ServiceNum": "911-001",
                    "State": "TS",
                    "County": "Test County",
                    "Inc_Muni": "Testville",
                    "DateUpdate": "2026-01-01",
                    "DataSource": "SYNTHETIC",
                    "Disclaimer": "SYNTHETIC DATA - NOT FOR OPERATIONAL USE",
                    "geometry": town_box,
                }
            ],
            crs="EPSG:2263",
        ),
        "fire": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:test.local:fire-000001",
                    "Name": "Testville Fire District 1",
                    "ServiceURN": "urn:emergency:service:sos.fire",
                    "ServiceNum": "FD-001",
                    "State": "TS",
                    "County": "Test County",
                    "Inc_Muni": "Testville",
                    "DateUpdate": "2026-01-01",
                    "DataSource": "SYNTHETIC",
                    "Disclaimer": "SYNTHETIC DATA - NOT FOR OPERATIONAL USE",
                    "geometry": town_box,
                }
            ],
            crs="EPSG:2263",
        ),
        "police": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:test.local:police-000001",
                    "Name": "Testville Police Beat 1",
                    "ServiceURN": "urn:emergency:service:sos.police",
                    "ServiceNum": "PD-001",
                    "State": "TS",
                    "County": "Test County",
                    "Inc_Muni": "Testville",
                    "DateUpdate": "2026-01-01",
                    "DataSource": "SYNTHETIC",
                    "Disclaimer": "SYNTHETIC DATA - NOT FOR OPERATIONAL USE",
                    "geometry": town_box,
                }
            ],
            crs="EPSG:2263",
        ),
        "ems": gpd.GeoDataFrame(
            [
                {
                    "NGUID": "urn:emergency:uid:gid:test.local:ems-000001",
                    "Name": "Testville EMS Zone 1",
                    "ServiceURN": "urn:emergency:service:sos.ems",
                    "ServiceNum": "EMS-001",
                    "State": "TS",
                    "County": "Test County",
                    "Inc_Muni": "Testville",
                    "DateUpdate": "2026-01-01",
                    "DataSource": "SYNTHETIC",
                    "Disclaimer": "SYNTHETIC DATA - NOT FOR OPERATIONAL USE",
                    "geometry": town_box,
                }
            ],
            crs="EPSG:2263",
        ),
    }


@pytest.fixture
def tmp_output_path(tmp_path: Path) -> Path:
    """A temporary output path for generated files."""
    return tmp_path / "output.gpkg"
