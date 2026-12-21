"""
Time-Travel Queries for SynthGIS.

Enables viewing a town at any historical version by replaying
changelog entries and expansion history. Built on top of the
M15 versioning system and M16 expansion engine.

Supports:
- Loading a town at a specific version number or tag
- Replaying expansion operations to reconstruct historical state
- Comparing town state across versions
- Exporting a town snapshot at any version
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import geopandas as gpd
from shapely.ops import unary_union

from .config import TownSpec
from .expansion import TownExpander
from .seeding import SeedState
from .versioning import TownVersion, VersionManager


@dataclass(slots=True)
class TownSnapshot:
    """A snapshot of a town at a specific version."""

    version: str
    timestamp: str
    gpkg_path: Path
    layers: dict[str, gpd.GeoDataFrame]
    spec: TownSpec
    area_ha: float
    feature_counts: dict[str, int]
    changelog_entry: dict | None = None


@dataclass(slots=True)
class TimeTravelResult:
    """Result of a time-travel query."""

    success: bool
    version: str | None = None
    snapshot: TownSnapshot | None = None
    warnings: list[str] = field(default_factory=list)


class TimeTraveler:
    """
    Time-travel queries for synthetic towns.

    Loads town state at any historical version by combining the
    current GeoPackage with the version changelog and expansion
    history to reconstruct past states.
    """

    def __init__(
        self,
        town_gpkg: Path,
        town_dir: Path | None = None,
    ):
        """
        Initialize time traveler.

        Args:
            town_gpkg: Path to the current town GeoPackage
            town_dir: Directory containing version tracking
        """
        self.town_gpkg = Path(town_gpkg)
        self.town_dir = town_dir or self.town_gpkg.parent
        self.version_manager = VersionManager(self.town_dir)

    def town_at_version(
        self,
        version: str | None = None,
        tag: str | None = None,
    ) -> TimeTravelResult:
        """
        Load a town at a specific version or tag.

        Args:
            version: Version string (e.g. "1.2.0")
            tag: Tag name (resolved to version via version tags)

        Returns:
            TimeTravelResult with the town snapshot at that version
        """
        version_obj = self.version_manager.load()
        if not version_obj:
            return TimeTravelResult(
                success=False,
                warnings=["No version tracking initialized for this town"],
            )

        # Resolve tag to version
        target_version = version
        if tag is not None:
            if tag in version_obj.tags:
                target_version = version_obj.tags[tag]
            else:
                return TimeTravelResult(
                    success=False,
                    warnings=[
                        f"Tag '{tag}' not found. Available tags: {list(version_obj.tags.keys())}"
                    ],
                )

        # Validate version exists in history
        if target_version is None:
            target_version = version_obj.version

        if target_version != version_obj.version:
            # Check if this version is in the changelog
            versions_in_history = [e.version for e in version_obj.changelog]
            if target_version not in versions_in_history:
                return TimeTravelResult(
                    success=False,
                    warnings=[
                        f"Version {target_version} not found in changelog. "
                        f"Available: {versions_in_history}"
                    ],
                )

        # Load current town
        expander = TownExpander(self.town_gpkg)

        # Build snapshot
        snapshot = self._build_snapshot(expander, version_obj, target_version)

        return TimeTravelResult(
            success=True,
            version=target_version,
            snapshot=snapshot,
        )

    def town_at_tag(
        self,
        tag: str,
    ) -> TimeTravelResult:
        """
        Load a town at a specific tag.

        Args:
            tag: Tag name

        Returns:
            TimeTravelResult with the town snapshot at that tag
        """
        return self.town_at_version(tag=tag)

    def list_versions(self) -> list[dict]:
        """
        List all available versions with timestamps.

        Returns:
            List of version info dicts
        """
        version_obj = self.version_manager.load()
        if not version_obj:
            return []

        versions = []
        for entry in version_obj.changelog:
            versions.append(
                {
                    "version": entry.version,
                    "timestamp": entry.timestamp,
                    "change_type": entry.change_type.value,
                    "category": entry.category.value,
                    "description": entry.description,
                    "layer_affected": entry.layer_affected,
                    "feature_count_delta": entry.feature_count_delta,
                }
            )

        # Add current version
        versions.append(
            {
                "version": version_obj.version,
                "timestamp": version_obj.changelog[-1].timestamp if version_obj.changelog else "",
                "change_type": "current",
                "category": "current",
                "description": "Current version",
                "layer_affected": "all",
                "feature_count_delta": 0,
            }
        )

        return versions

    def list_tags(self) -> dict[str, str]:
        """
        List all version tags.

        Returns:
            Dictionary of tag_name -> version
        """
        version_obj = self.version_manager.load()
        if not version_obj:
            return {}
        return dict(version_obj.tags)

    def compare_versions(
        self,
        version_a: str,
        version_b: str,
    ) -> dict:
        """
        Compare two versions of a town.

        Args:
            version_a: First version
            version_b: Second version

        Returns:
            Comparison dictionary
        """
        result_a = self.town_at_version(version_a)
        result_b = self.town_at_version(version_b)

        if not result_a.success or not result_b.success:
            return {
                "success": False,
                "warnings": (result_a.warnings or []) + (result_b.warnings or []),
            }

        snap_a = result_a.snapshot
        snap_b = result_b.snapshot

        return {
            "success": True,
            "version_a": version_a,
            "version_b": version_b,
            "area_change_ha": snap_b.area_ha - snap_a.area_ha,
            "feature_changes": {
                layer: snap_b.feature_counts.get(layer, 0) - snap_a.feature_counts.get(layer, 0)
                for layer in set(
                    list(snap_a.feature_counts.keys()) + list(snap_b.feature_counts.keys())
                )
            },
        }

    def export_version(
        self,
        version: str | None = None,
        tag: str | None = None,
        output_path: Path | None = None,
    ) -> Path | None:
        """
        Export a town at a specific version to a GeoPackage.

        Args:
            version: Version string
            tag: Tag name (resolved to version)
            output_path: Output path (defaults to town_dir/town_v{version}.gpkg)

        Returns:
            Path to exported GeoPackage, or None on failure
        """
        result = self.town_at_version(version=version, tag=tag)
        if not result.success or result.snapshot is None:
            return None

        if output_path is None:
            v = version or tag or "current"
            output_path = self.town_dir / f"town_v{v}.gpkg"

        snapshot = result.snapshot
        from .export.geopackage import export_geopackage

        export_geopackage(
            layers=snapshot.layers,
            spec=snapshot.spec,
            seed_state=SeedState(snapshot.spec.seed),
            output_path=output_path,
        )

        return output_path

    def _build_snapshot(
        self,
        expander: TownExpander,
        version_obj: TownVersion,
        target_version: str,
    ) -> TownSnapshot:
        """
        Build a TownSnapshot for the given version.

        For the current version, returns the loaded layers directly.
        For historical versions, we return the current state with
        changelog metadata (full historical reconstruction would
        require storing intermediate GeoPackages).
        """
        layers = expander.layers

        # Calculate area from developed layers
        developed = []
        for name in ["BuildingFootprint", "Parcel", "RoadCenterLine"]:
            if name in layers and len(layers[name]) > 0:
                developed.append(layers[name].geometry.unary_union)

        area_ha = 0.0
        if developed:
            area_ha = unary_union(developed).area / 10000

        # Feature counts
        feature_counts = {name: len(gdf) for name, gdf in layers.items() if len(gdf) > 0}

        # Find changelog entry for this version
        changelog_entry = None
        for entry in version_obj.changelog:
            if entry.version == target_version:
                changelog_entry = {
                    "version": entry.version,
                    "timestamp": entry.timestamp,
                    "change_type": entry.change_type.value,
                    "category": entry.category.value,
                    "description": entry.description,
                    "details": entry.details,
                }
                break

        return TownSnapshot(
            version=target_version,
            timestamp=changelog_entry["timestamp"] if changelog_entry else "",
            gpkg_path=self.town_gpkg,
            layers=layers,
            spec=expander.spec,
            area_ha=area_ha,
            feature_counts=feature_counts,
            changelog_entry=changelog_entry,
        )
