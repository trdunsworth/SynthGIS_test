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
from shapely.geometry import LineString, Point, box, MultiLineString
from shapely.ops import unary_union, linemerge
from shapely import make_valid

try:
    import h5netcdf
    H5NETCDF_AVAILABLE = True
except ImportError:  # pragma: no cover
    H5NETCDF_AVAILABLE = False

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

    # ------------------------------------------------------------------
    # Flow accumulation & hydrology
    # ------------------------------------------------------------------

    def flow_accumulation(self) -> xr.DataArray:
        """
        Compute D8 flow accumulation from the DEM.

        Uses a simple D8 single-direction flow algorithm: each cell
        flows to its steepest downslope neighbor. Accumulation counts
        upstream contributing cells.

        Returns:
            xarray DataArray with flow accumulation values (cell count).
        """
        elevation = self.dem.values[0].astype(np.float64)
        transform = self.dem.rio.transform()
        rows, cols = elevation.shape

        # D8 neighbor offsets (row, col)
        d8_dr = np.array([-1, -1, 0, 1, 1, 1, 0, -1], dtype=int)
        d8_dc = np.array([0, 1, 1, 1, 0, -1, -1, -1], dtype=int)

        pixel_width = transform.a
        pixel_height = abs(transform.e)

        flow_dir = np.full((rows, cols), -1, dtype=int)

        for r in range(rows):
            for c in range(cols):
                elev_center = elevation[r, c]
                if np.isnan(elev_center):
                    continue

                best_drop = -np.inf
                best_dir = -1

                for d in range(8):
                    nr = r + d8_dr[d]
                    nc = c + d8_dc[d]
                    if not (0 <= nr < rows and 0 <= nc < cols):
                        continue
                    elev_n = elevation[nr, nc]
                    if np.isnan(elev_n):
                        continue

                    dist = pixel_width if d % 2 == 0 else np.sqrt(2) * pixel_width
                    drop = (elev_center - elev_n) / dist
                    if drop > best_drop:
                        best_drop = drop
                        best_dir = d

                flow_dir[r, c] = best_dir

        accumulation = np.ones((rows, cols), dtype=np.float64)

        flat_idx = np.argsort(elevation.flatten())[::-1]
        for idx in flat_idx:
            r = idx // cols
            c = idx % cols
            if np.isnan(elevation[r, c]):
                continue
            d = flow_dir[r, c]
            if d < 0:
                continue
            nr = r + d8_dr[d]
            nc = c + d8_dc[d]
            if 0 <= nr < rows and 0 <= nc < cols and not np.isnan(elevation[nr, nc]):
                accumulation[nr, nc] += accumulation[r, c]

        flow_acc_da = xr.DataArray(
            accumulation,
            dims=self.dem.dims[1:],
            coords={k: v for k, v in self.dem.coords.items() if k != "band"},
            name="flow_accumulation",
        )
        return flow_acc_da

    def derive_streams(
        self,
        threshold: int | None = None,
    ) -> gpd.GeoDataFrame:
        """
        Derive stream network from flow accumulation threshold.

        Cells with flow accumulation >= threshold are classified as
        stream cells. Adjacent stream cells are merged into line
        features.

        Args:
            threshold: Minimum flow accumulation to classify as stream.
                Defaults to spec.terrain.flow_accum_threshold or 1000.

        Returns:
            GeoDataFrame of stream line features with 'accumulation'
            attribute.
        """
        if threshold is None:
            terrain_cfg = getattr(self.spec, "terrain", None) if self.spec else None
            threshold = (
                getattr(terrain_cfg, "flow_accum_threshold", 1000)
                if terrain_cfg is not None
                else 1000
            )

        flow_acc = self.flow_accumulation().values
        elevation = self.dem.values[0]
        transform = self.dem.rio.transform()
        rows, cols = flow_acc.shape

        stream_mask = flow_acc >= threshold

        lines = []
        visited = np.zeros((rows, cols), dtype=bool)
        d8_dr = np.array([-1, -1, 0, 1, 1, 1, 0, -1], dtype=int)
        d8_dc = np.array([0, 1, 1, 1, 0, -1, -1, -1], dtype=int)

        for r in range(rows):
            for c in range(cols):
                if not stream_mask[r, c] or visited[r, c]:
                    continue

                component = []
                stack = [(r, c)]
                visited[r, c] = True
                while stack:
                    cr, cc = stack.pop()
                    component.append((cr, cc))
                    for d in range(8):
                        nr = cr + d8_dr[d]
                        nc = cc + d8_dc[d]
                        if (
                            0 <= nr < rows
                            and 0 <= nc < cols
                            and stream_mask[nr, nc]
                            and not visited[nr, nc]
                        ):
                            visited[nr, nc] = True
                            stack.append((nr, nc))

                comp_set = set(component)
                for (cr, cc) in component:
                    for d in range(8):
                        nr = cr + d8_dr[d]
                        nc = cc + d8_dc[d]
                        if (nr, nc) in comp_set:
                            p1 = (
                                transform.c + (cc + 0.5) * transform.a,
                                transform.f + (cr + 0.5) * transform.e,
                            )
                            p2 = (
                                transform.c + (nc + 0.5) * transform.a,
                                transform.f + (nr + 0.5) * transform.e,
                            )
                            lines.append(LineString([p1, p2]))

        if not lines:
            return gpd.GeoDataFrame(
                columns=["geometry", "accumulation"],
                crs=self.crs,
            )

        merged = linemerge(unary_union(lines))
        if hasattr(merged, "geoms"):
            geoms = list(merged.geoms)
        else:
            geoms = [merged]

        gdf = gpd.GeoDataFrame(
            {"geometry": geoms},
            crs=self.crs,
        )
        return gdf

    # ------------------------------------------------------------------
    # Ridge / valley detection
    # ------------------------------------------------------------------

    def detect_ridges_valleys(
        self,
        window: int = 3,
    ) -> tuple[xr.DataArray, xr.DataArray]:
        """
        Detect ridge and valley cells from the DEM.

        Uses curvature-based detection: ridges have positive profile
        curvature (convex), valleys have negative profile curvature
        (concave).

        Args:
            window: Window size (cells) for curvature computation.

        Returns:
            (ridges, valleys) as boolean xarray DataArrays.
        """
        elevation = self.dem.values[0].astype(np.float64)
        rows, cols = elevation.shape

        pad = window // 2
        elev_padded = np.pad(elevation, pad, mode="edge")
        curvature = np.zeros_like(elevation)

        for r in range(rows):
            for c in range(cols):
                window_vals = elev_padded[r : r + 2 * pad + 1, c : c + 2 * pad + 1]
                center = window_vals[pad, pad]
                neighbor_mean = (
                    np.mean(window_vals) - center / (window_vals.size - 1)
                )
                curvature[r, c] = neighbor_mean - center

        ridges = curvature > 0
        valleys = curvature < 0

        ridge_da = xr.DataArray(
            ridges,
            dims=self.dem.dims[1:],
            coords={k: v for k, v in self.dem.coords.items() if k != "band"},
            name="ridges",
        )
        valley_da = xr.DataArray(
            valleys,
            dims=self.dem.dims[1:],
            coords={k: v for k, v in self.dem.coords.items() if k != "band"},
            name="valleys",
        )
        return ridge_da, valley_da

    # ------------------------------------------------------------------
    # Terrain-informed zoning suitability
    # ------------------------------------------------------------------

    def zoning_suitability(
        self,
        zones: gpd.GeoDataFrame,
        slope_threshold_deg: float | None = None,
    ) -> gpd.GeoDataFrame:
        """
        Compute terrain-informed zoning suitability for each zone.

        Adds columns: slope_suitability (0-1), aspect_suitability (0-1),
        overall_suitability (0-1).

        Args:
            zones: GeoDataFrame of zones/parcels.
            slope_threshold_deg: Max slope for full suitability.
                Defaults to spec.terrain.slope_threshold_deg or 15.0.

        Returns:
            GeoDataFrame with suitability columns added.
        """
        if slope_threshold_deg is None:
            terrain_cfg = getattr(self.spec, "terrain", None) if self.spec else None
            slope_threshold_deg = (
                getattr(terrain_cfg, "slope_threshold_deg", 15.0)
                if terrain_cfg is not None
                else 15.0
            )

        slope_da, aspect_da = self.slope_aspect()
        zones = self.zonal_stats(zones, stats=["mean", "max"])

        zones_copy = zones.copy()

        if "dem_mean" in zones_copy.columns:
            mean_slope = zones_copy["dem_mean"].fillna(0)
        else:
            mean_slope = 0.0

        slope_suitability = np.clip(
            1.0 - (mean_slope / max(slope_threshold_deg, 0.1)), 0.0, 1.0
        )

        if "dem_mean" in zones_copy.columns:
            mean_aspect = zones_copy.get("dem_mean", 180).fillna(180)
            aspect_suitability = 0.5 + 0.5 * np.cos(np.radians(mean_aspect - 180))
            aspect_suitability = np.clip(aspect_suitability, 0.0, 1.0)
        else:
            aspect_suitability = 0.5

        zones_copy["slope_suitability"] = slope_suitability
        zones_copy["aspect_suitability"] = aspect_suitability
        zones_copy["overall_suitability"] = slope_suitability * 0.7 + aspect_suitability * 0.3

        return zones_copy

    # ------------------------------------------------------------------
    # Building base elevation from DEM
    # ------------------------------------------------------------------

    def building_base_elevations(
        self,
        buildings: gpd.GeoDataFrame,
    ) -> gpd.GeoDataFrame:
        """
        Assign base ground elevation to buildings from the DEM.

        Samples the DEM at each building centroid and adds a
        'ground_elevation' column (meters above the DEM vertical datum).

        Args:
            buildings: GeoDataFrame of building footprints.

        Returns:
            GeoDataFrame with 'ground_elevation' column added.
        """
        elevation = self.dem.values[0]
        transform = self.dem.rio.transform()

        buildings = buildings.copy()
        elevations = []

        for _, b in buildings.iterrows():
            centroid = b.geometry.centroid
            try:
                col = int((centroid.x - transform.c) / transform.a)
                row = int((centroid.y - transform.f) / transform.e)
                elev_val = float(elevation[row, col])
                elevations.append(elev_val if not np.isnan(elev_val) else 0.0)
            except (IndexError, ValueError):
                elevations.append(0.0)

        buildings["ground_elevation"] = elevations
        return buildings

    # ------------------------------------------------------------------
    # h5netcdf / NetCDF DEM loading
    # ------------------------------------------------------------------

    @staticmethod
    def load_netcdf_dem(
        nc_path: str | Path,
        variable: str = "elevation",
        target_crs: Optional[str] = None,
    ) -> xr.DataArray:
        """
        Load a DEM from a NetCDF file using h5netcdf/xarray.

        Args:
            nc_path: Path to NetCDF file.
            variable: Name of the elevation variable.
            target_crs: Optional target CRS for reprojection.

        Returns:
            xarray DataArray with elevation data.
        """
        if not H5NETCDF_AVAILABLE:
            raise ImportError(
                "h5netcdf is required for NetCDF DEM loading. "
                "Install with: pip install h5netcdf"
            )

        ds = xr.open_dataset(nc_path, engine="h5netcdf")
        elev = ds[variable]

        if target_crs is not None:
            elev = elev.rio.write_crs(target_crs)
            elev = elev.rio.reproject(target_crs)

        return elev

    # ------------------------------------------------------------------
    # Raster band export
    # ------------------------------------------------------------------

    def export_raster_bands(
        self,
        output_path: str | Path,
        band_names: list[str] | None = None,
    ) -> None:
        """
        Export DEM derivatives as GeoTIFF raster bands.

        Args:
            output_path: Output GeoTIFF path.
            band_names: List of bands to export.
                Defaults to ["elevation", "slope", "aspect"].
        """
        if band_names is None:
            band_names = ["elevation", "slope", "aspect"]

        elevation = self.dem.values[0]
        slope_da, aspect_da = self.slope_aspect()
        slope = slope_da.values
        aspect = aspect_da.values

        bands = []
        for name in band_names:
            if name == "elevation":
                bands.append(elevation)
            elif name == "slope":
                bands.append(slope)
            elif name == "aspect":
                bands.append(aspect)
            else:
                raise ValueError(f"Unknown band: {name}")

        stack = np.stack(bands, axis=0)
        transform = self.dem.rio.transform()
        crs = self.dem.rio.crs

        with rasterio.open(
            output_path,
            "w",
            driver="GTiff",
            height=stack.shape[1],
            width=stack.shape[2],
            count=len(bands),
            dtype=stack.dtype,
            crs=crs,
            transform=transform,
        ) as dst:
            for i, band in enumerate(stack, 1):
                dst.write(band, i)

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
