"""
Terrain & DEM handling for SynthGIS.

Provides elevation model loading, slope/aspect computation, and
terrain-constrained street generation. Integrates rasterio, rioxarray,
xarray, and rasterstats for raster/vector operations.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import geopandas as gpd
import numpy as np
import rasterio
import rasterstats
import rioxarray as rxr
import xarray as xr
from shapely.geometry import Point, box

from .config import TownSpec


class TerrainModel:
    """
    Loads and analyzes a Digital Elevation Model (DEM) for terrain-aware
    generation.

    Provides slope, aspect, and flow accumulation derivatives, plus
    zonal statistics for parcels and zones.
    """

    def __init__(self, dem_path: str | Path, target_crs: Optional[str] = None):
        """
        Load a DEM raster and optionally reproject to target CRS.

        Args:
            dem_path: Path to a GeoTIFF or other GDAL-readable DEM.
            target_crs: Target CRS string (e.g., "EPSG:2263"). If None,
                the DEM's native CRS is used.
        """
        self.dem_path = Path(dem_path)
        self._dem: Optional[xr.DataArray] = None
        self.target_crs = target_crs
        self._load()

    def _load(self) -> None:
        """Load the DEM with rioxarray and optionally reproject."""
        self._dem = rxr.open_rasterio(self.dem_path, masked=True)
        if self.target_crs is not None:
            self._dem = self._dem.rio.reproject(self.target_crs)

    @property
    def dem(self) -> xr.DataArray:
        """The loaded DEM data array."""
        if self._dem is None:
            raise RuntimeError("DEM not loaded")
        return self._dem

    @property
    def crs(self) -> str:
        """The CRS of the DEM."""
        return self.dem.rio.crs.to_string() if self.dem.rio.crs else "unknown"

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        """The spatial bounds of the DEM as (minx, miny, maxx, maxy)."""
        return self.dem.rio.bounds()

    def slope_aspect(self) -> tuple[xr.DataArray, xr.DataArray]:
        """
        Compute slope (degrees) and aspect (degrees) from the DEM.

        Uses rasterio's terrain analysis via rioxarray's built-in methods.

        Returns:
            (slope, aspect) as xarray DataArrays in degrees.
        """
        # rioxarray provides slope/aspect through rioxarray methods
        # or via rasterio.shaded_relief for slope/aspect
        elevation = self.dem.values[0]  # First band
        transform = self.dem.rio.transform()

        # Affine transform: x = a*col + b*row + c, y = d*col + e*row + f
        pixel_width = transform.a
        pixel_height = abs(transform.e)  # Usually negative (y decreases with row)

        # Compute gradient using numpy
        dy, dx = np.gradient(elevation, pixel_height, pixel_width)
        slope = np.degrees(np.arctan(np.sqrt(dx**2 + dy**2)))
        aspect = np.degrees(np.arctan2(-dx, dy)) % 360

        slope_da = xr.DataArray(
            slope,
            dims=self.dem.dims[1:],  # Skip band dimension
            coords={k: v for k, v in self.dem.coords.items() if k != "band"},
            name="slope",
        )
        aspect_da = xr.DataArray(
            aspect,
            dims=self.dem.dims[1:],  # Skip band dimension
            coords={k: v for k, v in self.dem.coords.items() if k != "band"},
            name="aspect",
        )

        return slope_da, aspect_da

    def zonal_stats(
        self, zones: gpd.GeoDataFrame, stats: list[str] | None = None
    ) -> gpd.GeoDataFrame:
        """
        Compute zonal statistics for vector zones against the DEM.

        Args:
            zones: GeoDataFrame of zones/parcels.
            stats: List of statistics (e.g., ["mean", "max", "min", "std"]).
                Defaults to ["mean", "min", "max"].

        Returns:
            GeoDataFrame with added statistic columns.
        """
        if stats is None:
            stats = ["mean", "min", "max"]

        # Use rasterstats.zonal_stats for efficient zonal statistics
        zone_stats = rasterstats.zonal_stats(
            zones,
            self.dem_path,
            stats=stats,
            all_touched=True,
            nodata=self.dem.rio.nodata,
        )

        zones_copy = zones.copy()
        for stat in stats:
            zones_copy[f"dem_{stat}"] = [s[stat] for s in zone_stats]

        return zones_copy

    def constrain_streets(
        self, streets: gpd.GeoDataFrame, max_grade_pct: float = 8.0
    ) -> gpd.GeoDataFrame:
        """
        Flag street segments that exceed maximum grade based on DEM.

        Args:
            streets: Street centerline GeoDataFrame.
            max_grade_pct: Maximum allowable grade in percent.

        Returns:
            Streets with an added 'exceeds_max_grade' boolean column.
        """
        slope_da, _ = self.slope_aspect()

        streets = streets.copy()
        streets["exceeds_max_grade"] = False

        transform = self.dem.rio.transform()

        # Sample slope at each street segment midpoint
        for idx, street in streets.iterrows():
            mid = street.geometry.interpolate(0.5, normalized=True)
            # Find nearest DEM pixel row/col from transform
            try:
                col = int((mid.x - transform.c) / transform.a)
                row = int((mid.y - transform.f) / transform.e)
                slope_val = float(slope_da.values[row, col])
                # Convert slope degrees to percent grade
                grade_pct = np.tan(np.radians(slope_val)) * 100
                if grade_pct > max_grade_pct:
                    streets.at[idx, "exceeds_max_grade"] = True
            except (IndexError, ValueError):
                # Point outside DEM bounds
                pass

        return streets

    def to_geopackage(
        self, output_path: str | Path, layer_name: str = "dem"
    ) -> None:
        """Export DEM slope/aspect as raster bands in a GeoPackage."""
        slope_da, aspect_da = self.slope_aspect()
        # Note: GeoPackage raster band storage requires GDAL 3.5+ with
        # the appropriate driver. This is a placeholder for future use.
        raise NotImplementedError(
            "GeoPackage raster export requires GDAL 3.5+ with raster driver"
        )


def create_terrain_model(
    dem_path: Optional[str | Path], target_crs: Optional[str] = None
) -> Optional[TerrainModel]:
    """
    Factory function to create a TerrainModel from a DEM path.

    Returns None if dem_path is None (flat terrain assumption).
    """
    if dem_path is None:
        return None
    return TerrainModel(dem_path, target_crs)
