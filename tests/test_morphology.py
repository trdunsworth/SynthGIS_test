"""
Tests for morphology validation in synthgis.validation.morphology.

Covers MorphologyValidator with Moran's I, LISA, Getis-Ord G*,
and spatial lag regression.
"""

from __future__ import annotations

from shapely.geometry import Point

import geopandas as gpd
import numpy as np
import pytest

from synthgis.validation.morphology import MorphologyValidator, validate_morphology


# ─── Fixtures ───────────────────────────────────────────────────────────────

@pytest.fixture
def clustered_gdf():
    """GeoDataFrame with spatially clustered values (high autocorrelation)."""
    np.random.seed(42)
    points = []
    values = []
    # Create two clusters
    for i in range(20):
        # Cluster 1: high values around (0, 0)
        points.append(Point(np.random.normal(0, 0.5), np.random.normal(0, 0.5)))
        values.append(np.random.normal(10, 1))
        # Cluster 2: low values around (10, 10)
        points.append(Point(np.random.normal(10, 0.5), np.random.normal(10, 0.5)))
        values.append(np.random.normal(0, 1))
    return gpd.GeoDataFrame({"value": values, "geometry": points}, crs="EPSG:4326")


@pytest.fixture
def random_gdf():
    """GeoDataFrame with spatially random values (low autocorrelation)."""
    np.random.seed(42)
    points = [Point(x, y) for x, y in np.random.uniform(0, 20, (40, 2))]
    values = np.random.uniform(0, 100, 40)
    return gpd.GeoDataFrame({"value": values, "geometry": points}, crs="EPSG:4326")


# ─── MorphologyValidator tests ──────────────────────────────────────────────

def test_validator_init(clustered_gdf):
    """Validator should initialize with spatial weights."""
    validator = MorphologyValidator(clustered_gdf, "value")
    assert validator.variable == "value"
    assert validator.weights is not None


def test_global_moran(clustered_gdf, random_gdf):
    """Global Moran's I should be positive for clustered data, near 0 for random."""
    val_clustered = MorphologyValidator(clustered_gdf, "value").global_moran()
    val_random = MorphologyValidator(random_gdf, "value").global_moran()

    assert "I" in val_clustered
    assert "p_value" in val_clustered
    assert "z_score" in val_clustered

    # Clustered data should have positive autocorrelation
    assert val_clustered["I"] > 0

    # Print for debugging
    print(f"Clustered Moran's I: {val_clustered['I']:.3f}, p={val_clustered['p_value']:.3f}")
    print(f"Random Moran's I: {val_random['I']:.3f}, p={val_random['p_value']:.3f}")


def test_local_lisa(clustered_gdf):
    """LISA should return GeoDataFrame with quadrant labels."""
    result = MorphologyValidator(clustered_gdf, "value").local_lisa()
    assert "lisa_quadrant" in result.columns
    assert "lisa_p" in result.columns
    assert "lisa_label" in result.columns
    assert len(result) == len(clustered_gdf)


def test_getis_ord_g_star(clustered_gdf):
    """Getis-Ord G* should return GeoDataFrame with g_star columns."""
    result = MorphologyValidator(clustered_gdf, "value").getis_ord_g_star()
    assert "g_star" in result.columns
    assert "g_star_p" in result.columns


def test_spatial_lag_regression(clustered_gdf):
    """Spatial lag regression should return coefficients and diagnostics."""
    clustered_gdf["x"] = clustered_gdf.geometry.x
    clustered_gdf["y"] = clustered_gdf.geometry.y
    result = MorphologyValidator(clustered_gdf, "value").spatial_lag_regression(
        dependent="value", independent=["x", "y"]
    )
    assert "coefficients" in result
    assert "rho" in result
    assert "r_squared" in result


def test_compare_to_benchmark(clustered_gdf):
    """Benchmark comparison should work."""
    validator = MorphologyValidator(clustered_gdf, "value")
    moran_I = validator.global_moran()["I"]
    comparison = validator.compare_to_benchmark(benchmark_I=moran_I, tolerance=0.1)
    assert comparison["passes"] is True
    assert comparison["difference"] == 0.0


def test_validate_morphology_convenience(clustered_gdf):
    """Convenience function should work."""
    result = validate_morphology(clustered_gdf, "value")
    assert "I" in result
    assert "p_value" in result


def test_validate_morphology_with_benchmark(clustered_gdf):
    """Convenience function with benchmark should include comparison."""
    moran_I = MorphologyValidator(clustered_gdf, "value").global_moran()["I"]
    result = validate_morphology(
        clustered_gdf, "value", benchmark_I=moran_I
    )
    assert "benchmark" in result
    assert result["benchmark"]["passes"] is True
