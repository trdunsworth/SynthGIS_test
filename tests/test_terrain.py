"""
Tests for terrain/DEM handling in synthgis.terrain.

Covers TerrainModel loading, slope/aspect computation, zonal statistics,
and street grade constraint checking.
"""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pytest
import rasterio
from rasterio.transform import from_bounds
from shapely.geometry import box

from synthgis.terrain import TerrainModel, create_terrain_model

# ─── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture
def sample_dem(tmp_path):
    """Create a small synthetic DEM GeoTIFF for testing."""
    dem_path = tmp_path / "test_dem.tif"

    # Create a simple 10x10 DEM with a slope
    width, height = 10, 10
    transform = from_bounds(0, 0, 1000, 1000, width, height)
    data = np.zeros((height, width), dtype=np.float32)
    for i in range(height):
        data[i, :] = i * 10  # Slope in Y direction

    with rasterio.open(
        dem_path,
        "w",
        driver="GTiff",
        height=height,
        width=width,
        count=1,
        dtype=np.float32,
        crs="EPSG:2263",
        transform=transform,
        nodata=-9999,
    ) as dst:
        dst.write(data, 1)

    return str(dem_path)


# ─── TerrainModel tests ─────────────────────────────────────────────────────


def test_terrain_model_load(sample_dem):
    """TerrainModel should load a DEM file."""
    model = TerrainModel(sample_dem)
    assert model.crs == "EPSG:2263"
    assert model.dem is not None


def test_terrain_model_none_path():
    """create_terrain_model with None should return None."""
    model = create_terrain_model(None)
    assert model is None


def test_terrain_model_slope_aspect(sample_dem):
    """Slope and aspect computation should return DataArrays."""
    model = TerrainModel(sample_dem)
    slope, aspect = model.slope_aspect()
    assert slope is not None
    assert aspect is not None
    assert slope.name == "slope"
    assert aspect.name == "aspect"


def test_terrain_model_zonal_stats(sample_dem):
    """Zonal statistics should compute DEM stats for zones."""
    model = TerrainModel(sample_dem)
    zones = gpd.GeoDataFrame(
        [
            {"zone_id": 0, "geometry": box(0, 0, 500, 500)},
            {"zone_id": 1, "geometry": box(500, 500, 1000, 1000)},
        ],
        crs="EPSG:2263",
    )
    result = model.zonal_stats(zones, stats=["mean", "min", "max"])
    assert "dem_mean" in result.columns
    assert "dem_min" in result.columns
    assert "dem_max" in result.columns
    assert len(result) == 2


def test_terrain_model_constrain_streets(sample_dem):
    """Street grade constraint checking should work."""
    model = TerrainModel(sample_dem)
    from shapely.geometry import LineString

    streets = gpd.GeoDataFrame(
        [
            {
                "geometry": LineString([(100, 100), (200, 100)]),
                "RoadClass": "LOCAL",
            },
        ],
        crs="EPSG:2263",
    )
    result = model.constrain_streets(streets, max_grade_pct=8.0)
    assert "exceeds_max_grade" in result.columns
    assert result.iloc[0]["exceeds_max_grade"] in (True, False)


def test_terrain_model_bounds(sample_dem):
    """TerrainModel should expose bounds."""
    model = TerrainModel(sample_dem)
    bounds = model.bounds
    assert bounds is not None
    assert len(bounds) == 4
    assert bounds[0] == 0  # minx
    assert bounds[2] == 1000  # maxx
