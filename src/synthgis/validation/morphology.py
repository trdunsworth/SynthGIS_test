"""
Morphology validation using Exploratory Spatial Data Analysis (ESDA).

Validates that synthetic city morphology matches real-city spatial
autocorrelation patterns using Moran's I, LISA, and Getis-Ord statistics.

Integrates libpysal, esda, and spreg for spatial statistics.
"""

from __future__ import annotations

from typing import Optional

import geopandas as gpd
import libpysal as lps
import numpy as np
import spreg
import esda
from shapely.geometry import Point

from ..config import TownSpec


class MorphologyValidator:
    """
    Validates urban morphology of synthetic cities against real benchmarks.

    Computes global and local spatial autocorrelation statistics to
    determine if synthetic street networks, parcels, and buildings
    exhibit realistic spatial clustering patterns.
    """

    def __init__(self, gdf: gpd.GeoDataFrame, variable: str, k_neighbors: int = 8):
        """
        Initialize the morphology validator.

        Args:
            gdf: GeoDataFrame with the variable to analyze.
            variable: Column name containing the variable values.
            k_neighbors: Number of nearest neighbors for spatial weights
                (used if Queen contiguity fails).
        """
        self.gdf = gdf.copy()
        self.variable = variable
        self.k_neighbors = k_neighbors
        self.weights = self._build_weights()

    def _build_weights(self) -> lps.weights.SpatialWeights:
        """Build spatial weights matrix using Queen contiguity or KNN."""
        try:
            weights = lps.weights.Queen.from_dataframe(self.gdf)
        except Exception:
            # Fallback to KNN weights
            coords = np.array(
                [(g.x, g.y) for g in self.gdf.geometry.centroid]
            )
            weights = lps.weights.KNN.from_array(coords, k=self.k_neighbors)
        weights.transform = "r"  # Row-standardize
        return weights

    def global_moran(self) -> dict:
        """
        Compute Global Moran's I for spatial autocorrelation.

        Returns:
            Dictionary with Moran's I statistic, p-value, z-score,
            and expected value under null hypothesis.
        """
        values = self.gdf[self.variable].values
        moran = esda.moran.Moran(values, self.weights)

        return {
            "I": float(moran.I),
            "expected_I": float(moran.EI),
            "p_value": float(moran.p_sim),
            "z_score": float(moran.z_sim),
            "variable": self.variable,
        }

    def local_lisa(self) -> gpd.GeoDataFrame:
        """
        Compute Local Indicators of Spatial Association (LISA).

        Identifies hotspots (high-high), coldspots (low-low), and
        spatial outliers (high-low, low-high).

        Returns:
            GeoDataFrame with added 'lisa_quadrant' and 'lisa_p' columns.
        """
        values = self.gdf[self.variable].values
        lisa = esda.moran.Moran_Local(values, self.weights)

        result = self.gdf.copy()
        result["lisa_quadrant"] = lisa.q  # 1:HH, 2:LH, 3:LL, 4:HL, 0:not significant
        result["lisa_p"] = lisa.p_sim
        result["lisa_z"] = lisa.z_sim

        quadrant_labels = {
            0: "Not Significant",
            1: "High-High (Hotspot)",
            2: "Low-High",
            3: "Low-Low (Coldspot)",
            4: "High-Low",
        }
        result["lisa_label"] = result["lisa_quadrant"].map(quadrant_labels)

        return result

    def getis_ord_g_star(self) -> gpd.GeoDataFrame:
        """
        Compute Getis-Ord G* local statistic for hotspot detection.

        Identifies statistically significant hot and cold spots.

        Returns:
            GeoDataFrame with 'g_star' and 'g_star_p' columns.
        """
        values = self.gdf[self.variable].values
        gstar = esda.getisord.G_Local(values, self.weights)

        result = self.gdf.copy()
        result["g_star"] = gstar.Gs
        result["g_star_p"] = gstar.p_sim
        result["g_star_z"] = gstar.z_sim

        return result

    def spatial_lag_regression(
        self, dependent: str, independent: list[str]
    ) -> dict:
        """
        Run spatial lag regression (SLM) to model spatial relationships.

        Useful for calibrating generation parameters: e.g., parcel size
        ~ street access + zone + elevation.

        Args:
            dependent: Name of dependent variable column.
            independent: List of independent variable column names.

        Returns:
            Dictionary with regression coefficients, p-values, and
            spatial diagnostics (rho, LR test).
        """
        y = self.gdf[dependent].values.reshape(-1, 1)
        X = self.gdf[independent].values

        model = spreg.ML_Lag(y, X, w=self.weights, name_y=dependent, name_x=independent)

        return {
            "coefficients": model.betas.flatten().tolist(),
            "coefficient_names": [dependent] + independent,
            "rho": float(model.rho),
            "r_squared": float(model.pr2),
            "log_likelihood": float(model.logll),
            "aic": float(model.aic),
        }

    def compare_to_benchmark(
        self, benchmark_I: float, tolerance: float = 0.1
    ) -> dict:
        """
        Compare Moran's I to a real-city benchmark.

        Args:
            benchmark_I: Moran's I from a real city reference.
            tolerance: Acceptable deviation (default 10%).

        Returns:
            Dictionary with comparison results and pass/fail flag.
        """
        moran_result = self.global_moran()
        synthetic_I = moran_result["I"]
        diff = abs(synthetic_I - benchmark_I)
        within_tolerance = diff <= tolerance

        return {
            "synthetic_I": synthetic_I,
            "benchmark_I": benchmark_I,
            "difference": diff,
            "tolerance": tolerance,
            "passes": within_tolerance,
            "p_value": moran_result["p_value"],
        }


def validate_morphology(
    gdf: gpd.GeoDataFrame,
    variable: str,
    benchmark_I: Optional[float] = None,
    k_neighbors: int = 8,
) -> dict:
    """
    Convenience function to validate morphology of a GeoDataFrame layer.

    Args:
        gdf: GeoDataFrame to analyze.
        variable: Column name for the variable.
        benchmark_I: Optional Moran's I benchmark from a real city.
        k_neighbors: Number of neighbors for spatial weights.

    Returns:
        Dictionary with Moran's I results and optional benchmark comparison.
    """
    validator = MorphologyValidator(gdf, variable, k_neighbors=k_neighbors)
    result = validator.global_moran()

    if benchmark_I is not None:
        result["benchmark"] = validator.compare_to_benchmark(benchmark_I)

    return result
