"""
Cartographic visualization for SynthGIS.

Provides publication-quality map production using Cartopy, with
proper projection handling, Natural Earth data, and cartographic
styling elements (graticules, scale bars, north arrows).
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import geopandas as gpd
import matplotlib.pyplot as plt
import cartopy.crs as ccrs
import cartopy.feature as cfeature
from cartopy.mpl.gridliner import LONGITUDE_FORMATTER, LATITUDE_FORMATTER


def plot_town(
    gpkg_path: str | Path,
    output_png: str | Path,
    projection: Optional[ccrs.Projection] = None,
    layers: Optional[list[str]] = None,
    figsize: tuple[int, int] = (12, 10),
    dpi: int = 300,
) -> None:
    """
    Produce a publication-quality cartographic map of a synthetic town.

    Args:
        gpkg_path: Path to the input GeoPackage.
        output_png: Path to save the output PNG.
        projection: Cartopy CRS for the map (default: the GeoPackage's
            CRS, or PlateCarree if unknown).
        layers: List of layer names to plot. If None, plots all
            non-metadata layers.
        figsize: Figure size in inches.
        dpi: Output resolution in dots per inch.
    """
    gpkg_path = Path(gpkg_path)
    output_png = Path(output_png)

    # Determine which layers to plot
    try:
        import pyogrio
    except ImportError:
        pyogrio = None

    if pyogrio is None:
        raise ImportError("pyogrio is required for reading GeoPackage layers")

    all_layers = [ln[0] for ln in pyogrio.list_layers(str(gpkg_path))]
    if layers is None:
        layers = [ln for ln in all_layers if ln != "metadata"]

    # Determine projection
    if projection is None:
        # Try to read CRS from first layer
        first_gdf = gpd.read_file(gpkg_path, layer=layers[0])
        if first_gdf.crs is not None:
            try:
                epsg = first_gdf.crs.to_epsg()
                if epsg:
                    projection = ccrs.epsg(epsg)
                else:
                    projection = ccrs.PlateCarree()
            except Exception:
                projection = ccrs.PlateCarree()
        else:
            projection = ccrs.PlateCarree()

    # Create figure
    fig = plt.figure(figsize=figsize)
    ax = fig.add_subplot(1, 1, 1, projection=projection)

    # Add geographic context
    ax.add_feature(cfeature.COASTLINE, linewidth=0.5, color="gray")
    ax.add_feature(cfeature.BORDERS, linestyle=":", linewidth=0.3)
    ax.add_feature(cfeature.STATES, linestyle="--", linewidth=0.3)

    # Plot each layer
    layer_styles = {
        "RoadCenterLine": {"linewidth": 0.5, "alpha": 0.8},
        "SiteStructureAddressPoint": {"markersize": 2, "alpha": 0.6},
        "PsapPolygon": {"facecolor": "red", "alpha": 0.3, "edgecolor": "darkred"},
        "FirePolygon": {"facecolor": "orange", "alpha": 0.3, "edgecolor": "darkorange"},
        "PolicePolygon": {"facecolor": "blue", "alpha": 0.3, "edgecolor": "darkblue"},
        "EmsPolygon": {"facecolor": "green", "alpha": 0.3, "edgecolor": "darkgreen"},
        "ProvisioningPolygon": {"facecolor": "gray", "alpha": 0.2, "edgecolor": "black"},
        "SchoolPolygon": {"facecolor": "purple", "alpha": 0.3, "edgecolor": "darkmagenta"},
        "BuildingFootprint": {"facecolor": "black", "alpha": 0.7, "edgecolor": "none"},
    }

    for layer_name in layers:
        try:
            gdf = gpd.read_file(gpkg_path, layer=layer_name)
        except Exception:
            continue

        if len(gdf) == 0:
            continue

        # Reproject to map projection if needed
        if gdf.crs is not None:
            try:
                gdf_plot = gdf.to_crs(projection)
            except Exception:
                gdf_plot = gdf
        else:
            gdf_plot = gdf

        style = layer_styles.get(layer_name, {"linewidth": 0.5, "alpha": 0.7})
        gdf_plot.plot(ax=ax, **style)

    # Add graticules (latitude/longitude grid)
    gl = ax.gridlines(draw_labels=True, linewidth=0.5, color="gray", alpha=0.3)
    gl.xformatter = LONGITUDE_FORMATTER
    gl.yformatter = LATITUDE_FORMATTER
    gl.xlabel_style = {"size": 8}
    gl.ylabel_style = {"size": 8}

    # Add title
    ax.set_title("SynthGIS Synthetic Town Map", fontsize=14, fontweight="bold", pad=15)

    # Add scale bar (approximate, in map projection units)
    _add_scale_bar(ax, projection)

    # Add north arrow
    _add_north_arrow(ax)

    plt.tight_layout()
    plt.savefig(output_png, dpi=dpi, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def _add_scale_bar(ax, projection: ccrs.Projection, location: tuple[float, float] = (0.1, 0.05)) -> None:
    """
    Add a simple scale bar to the map.

    Args:
        ax: Matplotlib axis with Cartopy projection.
        projection: Map projection.
        location: (x, y) position in axis fraction coordinates.
    """
    # This is a simplified scale bar; production use should compute
    # based on the actual projection and map extent
    from matplotlib.patches import Rectangle
    from matplotlib.lines import Line2D

    # Get axis bounds in data coordinates
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    map_width = x1 - x0

    # Scale bar length: ~1% of map width
    bar_length = map_width * 0.01

    x, y = location
    bar_x = x0 + x * map_width
    bar_y = y0 + y * (y1 - y0)

    ax.add_patch(
        Rectangle(
            (bar_x, bar_y),
            bar_length,
            map_width * 0.002,
            transform=ax.transData,
            facecolor="black",
            edgecolor="black",
        )
    )
    ax.text(
        bar_x + bar_length / 2,
        bar_y + map_width * 0.005,
        "1 km",
        ha="center",
        va="bottom",
        fontsize=8,
        transform=ax.transData,
    )


def _add_north_arrow(
    ax,
    location: tuple[float, float] = (0.95, 0.95),
    size: float = 0.1,
) -> None:
    """
    Add a north arrow to the map.

    Args:
        ax: Matplotlib axis.
        location: (x, y) position in axis fraction coordinates.
        size: Size of the arrow as a fraction of axis height.
    """
    from matplotlib.patches import FancyArrowPatch

    x, y = location
    arrow_length = size * 100  # Convert to points-ish

    ax.annotate(
        "N",
        xy=(x, y + size),
        xytext=(x, y),
        xycoords="axes fraction",
        textcoords="axes fraction",
        ha="center",
        va="center",
        fontsize=14,
        fontweight="bold",
        arrowprops=dict(
            arrowstyle="-|>",
            mutation_scale=20 * size * 10,
            color="black",
            lw=2,
        ),
    )


def create_multi_panel_map(
    gpkg_path: str | Path,
    output_png: str | Path,
    layer_panels: Optional[dict[str, str]] = None,
    figsize: tuple[int, int] = (16, 12),
    dpi: int = 300,
) -> None:
    """
    Create a multi-panel map with different layers in separate panels.

    Args:
        gpkg_path: Path to the input GeoPackage.
        output_png: Path to save the output PNG.
        layer_panels: Dict mapping panel title to layer name.
        figsize: Figure size in inches.
        dpi: Output resolution.
    """
    if layer_panels is None:
        layer_panels = {
            "Road Network": "RoadCenterLine",
            "Address Points": "SiteStructureAddressPoint",
            "Service Boundaries": "PsapPolygon",
            "Buildings": "BuildingFootprint",
        }

    n_panels = len(layer_panels)
    n_cols = min(2, n_panels)
    n_rows = (n_panels + n_cols - 1) // n_cols

    fig = plt.figure(figsize=figsize)

    for i, (panel_title, layer_name) in enumerate(layer_panels.items()):
        ax = fig.add_subplot(n_rows, n_cols, i + 1, projection=ccrs.PlateCarree())

        try:
            gdf = gpd.read_file(gpkg_path, layer=layer_name)
        except Exception:
            ax.set_title(f"{panel_title}\n(layer not found)")
            continue

        if len(gdf) > 0:
            if gdf.crs is not None:
                gdf = gdf.to_crs("EPSG:4326")
            gdf.plot(ax=ax, linewidth=0.5, alpha=0.7)

        ax.add_feature(cfeature.COASTLINE, linewidth=0.3)
        ax.set_title(panel_title, fontsize=10)

    plt.tight_layout()
    plt.savefig(output_png, dpi=dpi, bbox_inches="tight", facecolor="white")
    plt.close(fig)
