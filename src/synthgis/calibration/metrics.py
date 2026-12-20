"""
Morphology metrics computation for SynthGIS calibration.

Computes urban morphology metrics using momepy and ESDA for comparing
synthetic towns to real-city targets.
"""

from __future__ import annotations

from typing import Optional

import geopandas as gpd
import momepy
import numpy as np
import pandas as pd
from shapely.geometry import Point

from ..validation.morphology import MorphologyValidator, validate_morphology


class MorphologyMetrics:
    """
    Computes urban morphology metrics for a synthetic town.

    Metrics include:
    - Street network: average segment length, node density, intersection density,
      street orientation entropy, circuity
    - Parcels: average area, area variance, shape complexity, size distribution
    - Buildings: average footprint area, floor area ratio, height variance,
      alignment to streets
    - Spatial autocorrelation: Moran's I for key variables
    """

    def __init__(self, gdf_layers: dict[str, gpd.GeoDataFrame]):
        """
        Initialize with town layers.

        Args:
            gdf_layers: Dict of layer_name -> GeoDataFrame (e.g.,
                'RoadCenterLine', 'Parcel', 'BuildingFootprint').
        """
        self.layers = gdf_layers

    def compute_all(self) -> dict[str, float]:
        """
        Compute all available morphology metrics.

        Returns:
            Dictionary of metric_name -> value.
        """
        metrics: dict[str, float] = {}

        # Street network metrics
        if "RoadCenterLine" in self.layers:
            metrics.update(self._street_metrics())

        # Parcel metrics
        if "Parcel" in self.layers:
            metrics.update(self._parcel_metrics())

        # Building metrics
        if "BuildingFootprint" in self.layers:
            metrics.update(self._building_metrics())

        # Spatial autocorrelation metrics
        for layer_name in ["RoadCenterLine", "Parcel", "BuildingFootprint"]:
            if layer_name in self.layers:
                metrics.update(self._spatial_autocorrelation(layer_name))

        return metrics

    def _street_metrics(self) -> dict[str, float]:
        """Compute street network morphology metrics."""
        streets = self.layers["RoadCenterLine"]
        if len(streets) == 0:
            return {}

        metrics: dict[str, float] = {}

        # Average segment length
        metrics["street_avg_length_m"] = float(streets.geometry.length.mean())

        # Total street length
        metrics["street_total_length_m"] = float(streets.geometry.length.sum())

        # Node density (intersections per km²)
        # Count unique endpoints as approximate nodes
        all_coords = []
        for geom in streets.geometry:
            if geom.geom_type == "LineString":
                coords = list(geom.coords)
                all_coords.extend(coords)
        if all_coords:
            unique_coords = set((round(c[0], 3), round(c[1], 3)) for c in all_coords)
            metrics["street_node_count"] = float(len(unique_coords))

        # Intersection density (nodes with degree > 1)
        from collections import Counter
        coord_counts = Counter(
            (round(c[0], 3), round(c[1], 3))
            for c in all_coords
        )
        intersections = sum(1 for c, count in coord_counts.items() if count > 1)
        metrics["street_intersection_count"] = float(intersections)

        # Circuity (route length / straight-line distance)
        if len(streets) > 0:
            total_length = streets.geometry.length.sum()
            # Straight-line distance between network bounds
            bounds = streets.total_bounds
            straight_distance = np.sqrt(
                (bounds[2] - bounds[0])**2 + (bounds[3] - bounds[1])**2
            )
            if straight_distance > 0:
                metrics["street_circuity"] = float(total_length / straight_distance)

        return metrics

    def _parcel_metrics(self) -> dict[str, float]:
        """Compute parcel morphology metrics."""
        parcels = self.layers["Parcel"]
        if len(parcels) == 0:
            return {}

        metrics: dict[str, float] = {}

        # Average parcel area
        parcel_areas = parcels.geometry.area
        metrics["parcel_avg_area_m2"] = float(parcel_areas.mean())
        metrics["parcel_area_std_m2"] = float(parcel_areas.std())
        metrics["parcel_area_cv"] = float(parcel_areas.std() / parcel_areas.mean() if parcel_areas.mean() > 0 else 0)

        # Shape complexity (perimeter / sqrt(area))
        parcel_perimeters = parcels.geometry.length
        metrics["parcel_avg_shape_complexity"] = float(
            (parcel_perimeters / np.sqrt(parcel_areas)).mean()
        )

        # Size distribution metrics
        metrics["parcel_area_median_m2"] = float(parcel_areas.median())
        metrics["parcel_area_p90_m2"] = float(parcel_areas.quantile(0.9))

        return metrics

    def _building_metrics(self) -> dict[str, float]:
        """Compute building morphology metrics."""
        buildings = self.layers["BuildingFootprint"]
        if len(buildings) == 0:
            return {}

        metrics: dict[str, float] = {}

        # Average footprint area
        building_areas = buildings.geometry.area
        metrics["building_avg_area_m2"] = float(building_areas.mean())
        metrics["building_area_std_m2"] = float(building_areas.std())

        # Floor area ratio (if floors column exists)
        if "floors" in buildings.columns:
            building_floors = buildings["floors"].astype(float)
            metrics["building_avg_floors"] = float(building_floors.mean())
            metrics["building_floor_area_ratio"] = float(
                (building_areas * building_floors).sum() / building_areas.sum()
                if building_areas.sum() > 0 else 0
            )

        # Building orientation (alignment to streets)
        if "RoadCenterLine" in self.layers:
            streets = self.layers["RoadCenterLine"]
            if len(streets) > 0:
                street_angles = []
                for geom in streets.geometry:
                    if geom.geom_type == "LineString":
                        coords = list(geom.coords)
                        if len(coords) >= 2:
                            dx = coords[-1][0] - coords[0][0]
                            dy = coords[-1][1] - coords[0][1]
                            angle = np.arctan2(dy, dx)
                            street_angles.append(angle)

                if street_angles:
                    # Mean street orientation
                    metrics["street_mean_orientation_rad"] = float(
                        np.arctan2(
                            np.mean(np.sin(street_angles)),
                            np.mean(np.cos(street_angles)),
                        )
                    )
                    # Orientation entropy
                    hist, _ = np.histogram(street_angles, bins=12, range=(-np.pi, np.pi))
                    probs = hist / hist.sum()
                    probs = probs[probs > 0]
                    metrics["street_orientation_entropy"] = float(-np.sum(probs * np.log(probs)))

        return metrics

    def _spatial_autocorrelation(self, layer_name: str) -> dict[str, float]:
        """Compute Moran's I for key variables on a layer."""
        metrics: dict[str, float] = {}
        gdf = self.layers[layer_name]

        # Find a numeric variable to analyze
        numeric_cols = gdf.select_dtypes(include=[np.number]).columns.tolist()
        # Exclude ID-like columns
        exclude = {"zone_id", "block_id", "parcel_id", "building_id"}
        candidate_cols = [c for c in numeric_cols if c not in exclude]

        if not candidate_cols:
            return {}

        # Use the first suitable numeric variable
        var = candidate_cols[0]

        try:
            result = validate_morphology(gdf, var, k_neighbors=8)
            metrics[f"{layer_name}_{var}_moran_i"] = float(result["I"])
            metrics[f"{layer_name}_{var}_moran_z"] = float(result["z_score"])
        except Exception:
            # Morphology validation may fail for small datasets
            pass

        return metrics