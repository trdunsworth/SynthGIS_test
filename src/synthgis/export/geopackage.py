"""
GeoPackage export with NENA metadata.

Produces a single .gpkg file containing all NENA layers plus metadata.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import geopandas as gpd
import pyogrio

from ..config import TownSpec
from ..seeding import SeedState
from ..versioning import TownVersion, create_version_metadata

# NENA layer order (required first, then strongly recommended, then recommended)
NENA_LAYER_ORDER = [
    # Required
    "RoadCenterLine",
    "SiteStructureAddressPoint",
    "PsapPolygon",
    "FirePolygon",
    "PolicePolygon",
    "EmsPolygon",
    "ProvisioningPolygon",
    # Strongly Recommended
    "CoastGuardPolygon",
    "PoisonControlPolygon",
    "A1Polygon",
    "A2Polygon",
    "A3Polygon",
    "A4Polygon",
    "A5Polygon",
    # Recommended
    "RailroadCenterLine",
    "HydrologyLine",
    "HydrologyPolygon",
    "LocationMarkerPoint",
    "DistanceMarkerPoint",
    "SiteStructureAddressPolygon",
    "SchoolPolygon",
    # Operational (SynthGIS extensions)
    "FireStationPoint",
    "PoliceStationPoint",
    "EmsStationPoint",
    "HospitalPoint",
    "FireZonePolygon",
    "PoliceZonePolygon",
    "EmsZonePolygon",
    "FireRunCard",
    "PoliceRunCard",
    "EmsRunCard",
    # SynthGIS authoring layers (support buildings-3d command, DEM/ESDA workflows)
    "Parcel",
    "BuildingFootprint",
    "Building3D",
    # H3 index layers (when h3.zones_as_h3 enabled)
    "FireZoneH3Polygon",
    "PoliceZoneH3Polygon",
    "EmsZoneH3Polygon",
    # Engineering layers (terrain & CAD/Dispatch)
    "FireHydrantPoint",
    "TrafficSignalPoint",
    "DrivewayPolygon",
    "ContourLine",
]


class GeoPackageExporter:
    """Exports SynthGIS layers to GeoPackage."""

    def __init__(
        self,
        spec: TownSpec,
        seed_state: SeedState,
        metadata_extra: dict[str, Any] | None = None,
        version: TownVersion | None = None,
    ):
        self.spec = spec
        self.seed_state = seed_state
        # Extra key/value facts merged into the metadata layer (e.g.
        # demographics estimates computed during generation).
        self.metadata_extra = dict(metadata_extra or {})
        self.version = version

    def export(self, layers: dict[str, gpd.GeoDataFrame], output_path: str | Path) -> Path:
        """
        Export all layers to a single GeoPackage.

        Args:
            layers: Dict of layer_name -> GeoDataFrame
            output_path: Output .gpkg file path

        Returns:
            Path to created file
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        # Start from a clean file: pyogrio's overwrite only drops the
        # first layer, so re-running generate into an existing .gpkg
        # would APPEND to every other layer (doubling feature counts).
        if output_path.exists():
            output_path.unlink()

        # Prepare metadata
        metadata = self._build_metadata(layers)

        # Write layers in NENA order
        first_layer = True
        for layer_name in NENA_LAYER_ORDER:
            if layer_name not in layers:
                continue

            gdf = layers[layer_name].copy()

            # Ensure CRS is set
            if gdf.crs is None:
                gdf.set_crs(self.spec.crs.projected, inplace=True)

            # Write layer
            pyogrio.write_dataframe(
                gdf,
                output_path,
                layer=layer_name,
                driver="GPKG",
                overwrite=first_layer,
                append=not first_layer,
            )
            first_layer = False

        # Write metadata table
        self._write_metadata_table(output_path, metadata)

        # Write version table if version provided
        if self.version:
            self._write_version_table(output_path, self.version)

        return output_path

    def _build_metadata(self, layers: dict[str, gpd.GeoDataFrame]) -> dict[str, Any]:
        """Build metadata dictionary for the GeoPackage."""
        feature_counts = {name: len(gdf) for name, gdf in layers.items()}

        metadata = {
            "standard": "NENA-STA-006.3-2026",
            "standard_version": "3.0",
            "generator": "SynthGIS",
            "generator_version": "0.1.0",
            "generation_timestamp": datetime.utcnow().isoformat() + "Z",
            "master_seed": self.seed_state.master_seed,
            "substreams": self.seed_state.substreams,
            "town_name": self.spec.metadata.name,
            "state": self.spec.metadata.state,
            "county": self.spec.metadata.county,
            "municipality": self.spec.metadata.municipality,
            "nguid_domain": self.spec.metadata.nguid_domain,
            "crs_projected": self.spec.crs.projected,
            "crs_geographic": self.spec.crs.geographic,
            "extent": {
                "minx": self.spec.extent.minx,
                "maxx": self.spec.extent.maxx,
                "miny": self.spec.extent.miny,
                "maxy": self.spec.extent.maxy,
            },
            "disclaimer": self.spec.metadata.disclaimer,
            "license": self.spec.metadata.license,
            "feature_counts": feature_counts,
            "layer_count": len(layers),
            **self.metadata_extra,
        }

        # Add version metadata if version provided
        if self.version:
            metadata.update(create_version_metadata(self.version))

        return metadata

    def _write_metadata_table(self, gpkg_path: Path, metadata: dict[str, Any]) -> None:
        """Write metadata as a non-spatial table in the GeoPackage."""
        # Create a simple key-value table
        meta_gdf = gpd.GeoDataFrame(
            {
                "key": list(metadata.keys()),
                "value": [
                    json.dumps(v, default=str) if not isinstance(v, str) else v
                    for v in metadata.values()
                ],
            },
            geometry=None,
            crs=None,
        )

        pyogrio.write_dataframe(
            meta_gdf,
            gpkg_path,
            layer="metadata",
            driver="GPKG",
            append=True,
        )

    def _write_version_table(self, gpkg_path: Path, version) -> None:
        """Write version and changelog as non-spatial tables in the GeoPackage."""
        # Version table
        version_gdf = gpd.GeoDataFrame(
            {
                "key": ["version", "base_version", "tags", "changelog_count"],
                "value": [
                    version.version,
                    version.base_version or "",
                    json.dumps(version.tags),
                    str(len(version.changelog)),
                ],
            },
            geometry=None,
            crs=None,
        )

        pyogrio.write_dataframe(
            version_gdf,
            gpkg_path,
            layer="version",
            driver="GPKG",
            append=True,
        )

        # Changelog table
        if version.changelog:
            changelog_gdf = gpd.GeoDataFrame(
                {
                    "id": [e.id for e in version.changelog],
                    "timestamp": [e.timestamp for e in version.changelog],
                    "version": [e.version for e in version.changelog],
                    "change_type": [e.change_type.value for e in version.changelog],
                    "category": [e.category.value for e in version.changelog],
                    "description": [e.description for e in version.changelog],
                    "details": [json.dumps(e.details) for e in version.changelog],
                    "author": [e.author for e in version.changelog],
                    "layer_affected": [e.layer_affected or "" for e in version.changelog],
                    "feature_count_delta": [e.feature_count_delta for e in version.changelog],
                },
                geometry=None,
                crs=None,
            )

            pyogrio.write_dataframe(
                changelog_gdf,
                gpkg_path,
                layer="changelog",
                driver="GPKG",
                append=True,
            )

            # Tags table
            if version.tags:
                tags_gdf = gpd.GeoDataFrame(
                    {
                        "tag_name": list(version.tags.keys()),
                        "version": list(version.tags.values()),
                    },
                    geometry=None,
                    crs=None,
                )

                pyogrio.write_dataframe(
                    tags_gdf,
                    gpkg_path,
                    layer="tags",
                    driver="GPKG",
                    append=True,
                )


def export_geopackage(
    layers: dict[str, gpd.GeoDataFrame],
    spec: TownSpec,
    seed_state: SeedState,
    output_path: str | Path,
    metadata_extra: dict[str, Any] | None = None,
    version=None,
) -> Path:
    """Convenience function to export to GeoPackage."""
    exporter = GeoPackageExporter(spec, seed_state, metadata_extra=metadata_extra, version=version)
    return exporter.export(layers, output_path)
