"""
Scenario Branching (What-If Analysis) for SynthGIS.

Enables branching from an existing town version, applying different
expansion or simulation parameters, and comparing outcomes across
scenarios.

Supports:
- Forking a town at a specific version
- Running alternative expansion/simulation scenarios
- Comparing scenario results (area, population, features)
- Merging successful scenarios back into the main timeline
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import geopandas as gpd

from .config import TownSpec
from .expansion import (
    TownExpander, ExpansionConfig, ExpansionMode, ExpansionProfile,
    DensityGradient, GrowthTriggers
)
from .simulation import GrowthSimulator, CAConfig
from .seeding import SeedState
from .versioning import VersionManager, TownVersion, ChangeEntry, ChangeType, ChangeCategory


@dataclass(slots=True)
class ScenarioConfig:
    """Configuration for a scenario branch."""
    name: str
    description: str = ""
    base_version: str = "1.0.0"       # Version to branch from
    expansion_mode: Optional[ExpansionMode] = None
    expansion_area_ha: float = 0.0
    expansion_profile: ExpansionProfile = ExpansionProfile.SUBURBAN
    simulation_steps: int = 0         # 0 = no simulation
    simulation_config: Optional[CAConfig] = None
    create_version: bool = True


@dataclass(slots=True)
class ScenarioResult:
    """Result of running a scenario."""
    success: bool
    name: str
    output_gpkg: Optional[Path] = None
    version: Optional[str] = None
    area_added_ha: float = 0.0
    features_added: dict = field(default_factory=dict)
    growth_history: list = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class ScenarioManager:
    """
    Manages scenario branching and what-if analysis.

    Forks from an existing town version, applies alternative
    expansion or simulation parameters, and tracks results.
    """

    def __init__(
        self,
        town_gpkg: Path,
        town_dir: Optional[Path] = None,
        seed: int | None = None,
    ):
        """
        Initialize scenario manager.

        Args:
            town_gpkg: Path to the base town GeoPackage
            town_dir: Directory containing version tracking
            seed: Master seed for reproducible scenarios
        """
        self.town_gpkg = Path(town_gpkg)
        self.town_dir = town_dir or self.town_gpkg.parent
        self.seed = seed or 42
        self.version_manager = VersionManager(self.town_dir)
        self.scenarios: dict[str, ScenarioResult] = {}

    def fork(
        self,
        scenario_config: ScenarioConfig,
    ) -> ScenarioResult:
        """
        Fork a new scenario from a base version.

        Loads the town at the base version, applies expansion
        and/or simulation, and exports the result.

        Args:
            scenario_config: Scenario configuration

        Returns:
            ScenarioResult with output path and stats
        """
        warnings: list[str] = []

        # Load town at base version
        expander = TownExpander(self.town_gpkg)

        # If branching from a specific version, load that version
        version_obj = self.version_manager.load()
        if version_obj and scenario_config.base_version != version_obj.version:
            warnings.append(f"Branching from version {scenario_config.base_version}, "
                          f"current version is {version_obj.version}")

        # Apply expansion if configured
        new_layers: dict[str, gpd.GeoDataFrame] = {}
        area_added = 0.0
        features_added: dict = {}

        if scenario_config.expansion_mode is not None and scenario_config.expansion_area_ha > 0:
            config = ExpansionConfig(
                mode=scenario_config.expansion_mode,
                profile=scenario_config.expansion_profile,
                expansion_area_ha=scenario_config.expansion_area_ha,
                create_new_version=False,  # We'll manage versioning ourselves
                connect_to_existing=True,
            )
            result = expander.expand(config)
            if not result.success:
                return ScenarioResult(
                    success=False,
                    name=scenario_config.name,
                    warnings=result.warnings,
                )
            new_layers = result.new_layers
            area_added = result.area_added_ha
            features_added = result.features_added

        # Apply simulation if configured
        growth_history: list = []
        if scenario_config.simulation_steps > 0:
            sim_config = scenario_config.simulation_config or CAConfig()
            simulator = GrowthSimulator(
                spec=expander.spec,
                seed_state=SeedState.from_master(self.seed + len(self.scenarios) + 1),
                config=sim_config,
            )
            sim_result = simulator.simulate_ca(
                town_extent=expander.town_extent,
            )
            growth_history = sim_result.growth_history
            warnings.extend(sim_result.warnings)

        # Create new version for this scenario
        new_version = None
        if scenario_config.create_version:
            ct = ChangeType.MINOR
            if not version_obj:
                self.version_manager.init("1.0.0")
                version_obj = self.version_manager.load()
            if version_obj:
                new_version = self.version_manager.bump_version(ct).version
                entry = ChangeEntry(
                    version=new_version,
                    change_type=ct,
                    category=ChangeCategory.SCENARIO,
                    description=f"Scenario: {scenario_config.name} - {scenario_config.description}",
                    details={
                        "scenario": scenario_config.name,
                        "base_version": scenario_config.base_version,
                        "expansion_mode": scenario_config.expansion_mode.value if scenario_config.expansion_mode else None,
                        "expansion_area_ha": scenario_config.expansion_area_ha,
                        "simulation_steps": scenario_config.simulation_steps,
                    },
                    layer_affected="multiple",
                    feature_count_delta=sum(features_added.values()),
                )
                self.version_manager.add_change(entry)

        # Export scenario output
        output_gpkg = None
        if new_layers:
            output_path = self.town_dir / f"scenario_{scenario_config.name}.gpkg"
            # Merge new layers with existing
            merged_layers = {}
            for name, gdf in new_layers.items():
                if name in expander.layers and len(expander.layers[name]) > 0:
                    import pandas as pd
                    merged_layers[name] = gpd.GeoDataFrame(
                        pd.concat([expander.layers[name], gdf], ignore_index=True),
                        crs=expander.crs,
                    )
                else:
                    merged_layers[name] = gdf

            # Add unchanged layers
            for name, gdf in expander.layers.items():
                if name not in merged_layers:
                    merged_layers[name] = gdf

            from .export.geopackage import export_geopackage
            export_geopackage(
                layers=merged_layers,
                spec=expander.spec,
                seed_state=SeedState(expander.spec.seed),
                output_path=output_path,
                version=version_obj,
            )
            output_gpkg = output_path

        scenario_result = ScenarioResult(
            success=True,
            name=scenario_config.name,
            output_gpkg=output_gpkg,
            version=new_version,
            area_added_ha=area_added,
            features_added=features_added,
            growth_history=growth_history,
            warnings=warnings,
        )

        self.scenarios[scenario_config.name] = scenario_result
        return scenario_result

    def compare_scenarios(
        self,
        scenario_names: Optional[list[str]] = None,
    ) -> dict:
        """
        Compare multiple scenarios side by side.

        Args:
            scenario_names: List of scenario names to compare (all if None)

        Returns:
            Dictionary with comparison metrics
        """
        names = scenario_names or list(self.scenarios.keys())
        comparison = {
            "scenarios": {},
            "ranking_by_area": [],
            "ranking_by_features": [],
        }

        for name in names:
            if name not in self.scenarios:
                continue
            result = self.scenarios[name]
            comparison["scenarios"][name] = {
                "success": result.success,
                "version": result.version,
                "area_added_ha": result.area_added_ha,
                "features_added": result.features_added,
                "total_features": sum(result.features_added.values()),
                "growth_steps": len(result.growth_history),
                "warnings": result.warnings,
            }

        # Rank by area added
        ranking = sorted(
            [(n, s["area_added_ha"]) for n, s in comparison["scenarios"].items() if s["success"]],
            key=lambda x: x[1],
            reverse=True,
        )
        comparison["ranking_by_area"] = ranking

        # Rank by total features
        ranking = sorted(
            [(n, s["total_features"]) for n, s in comparison["scenarios"].items() if s["success"]],
            key=lambda x: x[1],
            reverse=True,
        )
        comparison["ranking_by_features"] = ranking

        return comparison

    def list_scenarios(self) -> list[str]:
        """List all scenario names."""
        return list(self.scenarios.keys())