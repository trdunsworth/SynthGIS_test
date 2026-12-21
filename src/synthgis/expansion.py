"""
Incremental Expansion Engine for SynthGIS.

Provides the TownExpander class for growing synthetic towns incrementally
through four expansion modes: radial, corridor, infill, and satellite.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box
from shapely.ops import unary_union

from .address_points import generate_address_points
from .buildings import generate_building_footprints
from .config import ExtentConfig, TownSpec
from .export.geopackage import export_geopackage
from .operational import generate_response_zones, generate_run_cards, generate_stations
from .parcels.subdivision import subdivide_blocks
from .parcels.tessellation import blocks_from_streets
from .parcels.zoning import assign_zoning
from .seeding import SeedState
from .streets.generator import StreetNetworkGenerator
from .versioning import ChangeCategory, ChangeEntry, ChangeType, VersionManager


class ExpansionMode(StrEnum):
    """Expansion mode types."""

    RADIAL = "radial"  # Grow outward from center
    CORRIDOR = "corridor"  # Grow along transportation corridor
    INFILL = "infill"  # Densify existing urban area
    SATELLITE = "satellite"  # Create new disconnected center


class ExpansionProfile(StrEnum):
    """Pre-defined expansion profiles."""

    URBAN = "urban"
    SUBURBAN = "suburban"
    RURAL = "rural"
    CORRIDOR = "corridor"
    TRANSIT_ORIENTED = "transit_oriented"


@dataclass(slots=True)
class DensityGradient:
    """Density gradient configuration for expansion."""

    center_density: float = 1.0  # Relative density at center
    edge_density: float = 0.3  # Relative density at edge
    decay_type: str = "exponential"  # exponential, linear, step
    decay_rate: float = 1.5  # Controls how fast density drops


@dataclass(slots=True)
class GrowthTriggers:
    """Conditions that trigger expansion."""

    population_threshold: int | None = None  # Expand when population exceeds
    density_threshold: float | None = None  # Expand when avg density exceeds
    time_interval_years: int | None = None  # Expand every N years
    demand_surplus_ratio: float = 1.2  # Expand when demand/supply > ratio


@dataclass(slots=True)
class ExpansionConfig:
    """Configuration for a single expansion step."""

    mode: ExpansionMode = ExpansionMode.RADIAL
    profile: ExpansionProfile = ExpansionProfile.SUBURBAN

    # Area to expand (hectares)
    expansion_area_ha: float = 50.0

    # Direction for corridor/satellite (degrees from north)
    direction_deg: float | None = None

    # Distance from existing town for satellite (meters)
    satellite_distance_m: float = 2000.0

    # Corridor width (meters)
    corridor_width_m: float = 500.0

    # Density gradient
    density_gradient: DensityGradient = field(default_factory=DensityGradient)

    # Growth triggers
    triggers: GrowthTriggers = field(default_factory=GrowthTriggers)

    # Street hierarchy adjustments for new area
    street_hierarchy_override: dict | None = None

    # Zoning mix override for new area
    zoning_override: dict | None = None

    # Connect to existing infrastructure
    connect_to_existing: bool = True
    min_connections: int = 2

    # Versioning
    create_new_version: bool = True
    version_change_type: str = "minor"
    version_description: str = "Incremental expansion"


@dataclass
class ExpansionResult:
    """Result of an expansion operation."""

    success: bool
    new_layers: dict[str, gpd.GeoDataFrame] = field(default_factory=dict)
    expanded_extent: box | None = None
    area_added_ha: float = 0.0
    features_added: dict[str, int] = field(default_factory=dict)
    connections_made: list[str] = field(default_factory=list)
    version: str | None = None
    warnings: list[str] = field(default_factory=list)


class TownExpander:
    """
    Expands an existing synthetic town incrementally.

    Supports four expansion modes:
    - RADIAL: Grow outward uniformly from town center
    - CORRIDOR: Grow along a transportation corridor
    - INFILL: Densify existing developed areas
    - SATELLITE: Create new disconnected urban center
    """

    def __init__(
        self,
        town_gpkg: Path,
        town_dir: Path | None = None,
        spec: TownSpec | None = None,
        version_manager: VersionManager | None = None,
    ):
        """
        Initialize expander with existing town.

        Args:
            town_gpkg: Path to existing town GeoPackage
            town_dir: Directory containing version tracking (defaults to gpkg parent)
            spec: Optional new TownSpec (loaded from gpkg if not provided)
            version_manager: Optional VersionManager (created from town_dir if not provided)
        """
        self.town_gpkg = Path(town_gpkg)
        self.town_dir = town_dir or self.town_gpkg.parent

        # Load existing town data
        self.layers = self._load_layers()
        self.spec = spec or self._load_spec()
        self.crs = self.spec.crs.projected

        # Version management
        self.version_manager = version_manager or VersionManager(self.town_dir)
        self.version_obj = self.version_manager.load()

        # Expansion history
        self.expansion_history: list[dict] = []

        # Derived properties
        self._compute_town_properties()

    def _load_layers(self) -> dict[str, gpd.GeoDataFrame]:
        """Load all layers from existing town GeoPackage."""
        layers = {}
        import pyogrio

        for layer_name in pyogrio.list_layers(self.town_gpkg):
            try:
                gdf = gpd.read_file(self.town_gpkg, layer=layer_name.name)
                if len(gdf) > 0:
                    layers[layer_name.name] = gdf
            except Exception:
                pass
        return layers

    def _load_spec(self) -> TownSpec:
        """Load TownSpec from GeoPackage metadata or config."""
        # Try to load from metadata layer
        if "metadata" in self.layers:
            meta = self.layers["metadata"]
            if {"key", "value"}.issubset(meta.columns):
                dict(zip(meta["key"], meta["value"], strict=False))
                # Try to reconstruct spec
                # For now, use default spec with metadata overrides
                pass

        # Minimal fallback
        import yaml

        from .config import TownSpec

        config_path = Path("config/town_spec.yaml")
        if config_path.exists():
            with open(config_path) as f:
                config = yaml.safe_load(f)
            return TownSpec(**config)

        extent_dict = {"minx": 0, "maxx": 10000, "miny": 0, "maxy": 10000}
        if "extent" in self.layers:
            bounds = self.layers["RoadCenterLine"].total_bounds
            extent_dict = {
                "minx": bounds[0],
                "maxx": bounds[2],
                "miny": bounds[1],
                "maxy": bounds[3],
            }

        _lvl = {"road_class": "LO", "speed_mph": 25}
        return TownSpec.model_validate(
            {
                "extent": extent_dict,
                "street_hierarchy": {
                    "arterial": _lvl,
                    "collector": _lvl,
                    "local": _lvl,
                    "cul_de_sac": _lvl,
                },
                "zoning": {
                    z: {
                        "proportion": p,
                        "min_parcel_sqm": 400,
                        "max_parcel_sqm": 2000,
                        "setback_m": 6,
                        "building_coverage": 0.35,
                        "floors": [1, 2],
                    }
                    for z, p in (
                        ("residential", 0.65),
                        ("commercial", 0.20),
                        ("industrial", 0.10),
                        ("civic", 0.05),
                    )
                },
                "crs": {"projected": "EPSG:3857", "geographic": "EPSG:4326"},
            }
        )

    def _compute_town_properties(self):
        """Compute derived properties of current town."""
        # Town center (centroid of all developed areas)
        developed_areas = []
        for name, gdf in self.layers.items():
            if (
                name
                in [
                    "BuildingFootprint",
                    "Parcel",
                    "RoadCenterLine",
                    "SiteStructureAddressPoint",
                ]
                and len(gdf) > 0
            ):
                developed_areas.append(gdf.geometry.unary_union)

        if developed_areas:
            self.town_center = unary_union(developed_areas).centroid
            self.town_extent = box(*unary_union(developed_areas).bounds)
            self.town_area_ha = unary_union(developed_areas).area / 10000
        else:
            # Fallback
            roads = self.layers.get("RoadCenterLine")
            if roads is not None and len(roads) > 0:
                self.town_center = roads.geometry.unary_union.centroid
                self.town_extent = box(*roads.total_bounds)
                self.town_area_ha = roads.total_bounds[2] * roads.total_bounds[3] / 10000
            else:
                self.town_center = Point(0, 0)
                self.town_extent = box(-1000, -1000, 1000, 1000)
                self.town_area_ha = 0

        # Existing road network for connection
        self.road_network = self.layers.get("RoadCenterLine")

        # Existing parcels for infill analysis
        self.parcels = self.layers.get("Parcel")

        # Population estimate
        self.population = 0
        if "SiteStructureAddressPoint" in self.layers:
            addrs = self.layers["SiteStructureAddressPoint"]
            self.population = len(addrs) * 2.5  # rough estimate

    def expand(self, config: ExpansionConfig) -> ExpansionResult:
        """
        Execute expansion based on configuration.

        Args:
            config: ExpansionConfig defining the expansion parameters

        Returns:
            ExpansionResult with new layers and metadata
        """
        # Create expansion area polygon
        expansion_polygon = self._create_expansion_area(config)

        if expansion_polygon is None or expansion_polygon.is_empty:
            return ExpansionResult(success=False, warnings=["Could not create expansion area"])

        # Generate new layers within expansion area
        new_layers = self._generate_expansion_layers(config, expansion_polygon)

        # Connect to existing infrastructure
        connections = []
        if config.connect_to_existing and self.road_network is not None:
            connections = self._connect_to_existing(new_layers, config)

        # Merge with existing layers
        self._merge_layers(new_layers)

        # Calculate stats
        area_added = expansion_polygon.area / 10000  # hectares
        features_added = {name: len(gdf) for name, gdf in new_layers.items() if len(gdf) > 0}

        # Version management
        new_version = None
        if config.create_new_version:
            self._record_expansion_version(config, area_added, features_added)
            self.version_obj = self.version_manager.load()
            if self.version_obj:
                new_version = self.version_obj.version

        # Record expansion
        self.expansion_history.append(
            {
                "config": self._config_to_dict(config),
                "area_added_ha": expansion_polygon.area / 10000,
                "features_added": features_added,
                "connections": connections,
                "version": new_version,
            }
        )

        return ExpansionResult(
            success=True,
            new_layers=new_layers,
            expanded_extent=box(*expansion_polygon.bounds)
            if not expansion_polygon.is_empty
            else None,
            area_added_ha=area_added,
            features_added=features_added,
            connections_made=connections,
            version=new_version,
        )

    def _create_expansion_area(self, config: ExpansionConfig) -> Polygon | None:
        """Create the polygon defining the expansion area."""
        area_ha = config.expansion_area_ha
        area_m2 = area_ha * 10000

        if config.mode == ExpansionMode.RADIAL:
            # Circular expansion around town center
            radius = (area_m2 / np.pi) ** 0.5
            # Expand from current extent
            bounds = self.town_extent.bounds
            current_radius = max(
                bounds[2] - self.town_center.x,
                self.town_center.x - bounds[0],
                bounds[3] - self.town_center.y,
                self.town_center.y - bounds[1],
            )
            new_radius = current_radius + radius
            expansion = self.town_center.buffer(new_radius).difference(
                self.town_center.buffer(current_radius)
            )

        elif config.mode == ExpansionMode.CORRIDOR:
            # Corridor along specified direction
            if config.direction_deg is None:
                config.direction_deg = 0  # North by default

            angle_rad = np.deg2rad(config.direction_deg)
            dx = np.sin(angle_rad)
            dy = np.cos(angle_rad)

            length = area_m2 / config.corridor_width_m
            # Start from town center and extend outward
            start = self.town_center
            end = Point(self.town_center.x + dx * length, self.town_center.y + dy * length)

            corridor = LineString([start, end]).buffer(config.corridor_width_m / 2, cap_style=2)
            expansion = corridor

        elif config.mode == ExpansionMode.INFILL:
            # Infill within existing developed areas
            # Compute developed union from available layers (parcels or buildings)
            has_parcels = self.parcels is not None and len(self.parcels) > 0
            has_buildings = (
                "BuildingFootprint" in self.layers and len(self.layers["BuildingFootprint"]) > 0
            )
            if has_parcels or has_buildings:
                # Find underutilized areas within town extent
                developed = self._get_developed_union()
                extent_poly = (
                    box(*self.town_extent.bounds)
                    if self.town_extent
                    else self.town_center.buffer(1000)
                )
                gaps = extent_poly.difference(developed)

                # Select largest gaps up to area_ha
                if isinstance(gaps, MultiPolygon):
                    polygons = sorted(gaps.geoms, key=lambda p: p.area, reverse=True)
                    selected = []
                    total_area = 0
                    for poly in polygons:
                        if total_area + poly.area <= area_m2 * 1.2:  # 20% buffer
                            selected.append(poly)
                            total_area += poly.area
                    expansion = unary_union(selected) if selected else None
                else:
                    expansion = gaps if gaps.area > 0 else None
            else:
                # Fallback: expand from town center within extent
                extent_poly = (
                    box(*self.town_extent.bounds)
                    if self.town_extent
                    else self.town_center.buffer(1000)
                )
                expansion = extent_poly

        elif config.mode == ExpansionMode.SATELLITE:
            # New center at specified distance
            if config.direction_deg is None:
                config.direction_deg = 0

            angle_rad = np.deg2rad(config.direction_deg)
            dx = np.sin(angle_rad)
            dy = np.cos(angle_rad)

            satellite_center = Point(
                self.town_center.x + dx * config.satellite_distance_m,
                self.town_center.y + dy * config.satellite_distance_m,
            )

            radius = (area_m2 / np.pi) ** 0.5
            expansion = satellite_center.buffer(radius)

        return expansion

    def _get_developed_union(self) -> Polygon:
        """Get union of all developed areas."""
        polys = []
        for name in ["BuildingFootprint", "Parcel", "BuildingFootprint"]:
            if name in self.layers and len(self.layers[name]) > 0:
                polys.append(self.layers[name].geometry.unary_union)
        if polys:
            return unary_union(polys)
        return Polygon()

    def _generate_expansion_layers(
        self, config: ExpansionConfig, expansion_polygon: Polygon
    ) -> dict[str, gpd.GeoDataFrame]:
        """Generate all layers within the expansion polygon."""
        new_layers = {}

        # Create a temporary spec for the expansion area
        expansion_spec = self._create_expansion_spec(config, expansion_polygon)

        # Create seed state for reproducibility
        SeedState.from_master(self.spec.seed + len(self.expansion_history) + 1)

        # Generate boundaries for expansion area
        import dataclasses

        from .boundaries import generate_all_boundaries

        boundaries_seed = SeedState.from_master(expansion_spec.seed + 1, modules=("boundaries",))
        boundaries = generate_all_boundaries(expansion_spec, boundaries_seed)

        # Clip boundaries to expansion polygon
        for dc_field in dataclasses.fields(boundaries):
            name = dc_field.name
            gdf = getattr(boundaries, name)
            if isinstance(gdf, gpd.GeoDataFrame) and len(gdf) > 0:
                gdf = gdf.copy()
                gdf.geometry = gdf.geometry.intersection(expansion_polygon)
                gdf = gdf[~gdf.geometry.is_empty]
                if len(gdf) > 0:
                    # Add expansion metadata
                    gdf["expansion_step"] = len(self.expansion_history) + 1
                    gdf["expansion_mode"] = config.mode.value
                    gdf["expansion_profile"] = config.profile.value
                    setattr(boundaries, name, gdf)

        # Generate streets within expansion area
        streets_seed = SeedState.from_master(
            expansion_spec.seed + 2,
            modules=(
                "streets.arterial",
                "streets.collector",
                "streets.local",
                "streets.addressing",
                "streets.naming",
            ),
        )
        street_gen = StreetNetworkGenerator(expansion_spec, streets_seed)
        street_network = street_gen.generate()

        # Clip streets to expansion polygon
        streets = street_network.combined.copy()
        if streets.crs is None:
            streets.set_crs(self.crs, inplace=True)
        streets.geometry = streets.geometry.intersection(expansion_polygon)
        streets = streets[~streets.geometry.is_empty]
        if len(streets) > 0:
            streets["expansion_step"] = len(self.expansion_history) + 1
            streets["expansion_mode"] = config.mode.value

        # Generate parcels from streets
        streets_for_parcels = street_network.combined.copy()
        if streets_for_parcels.crs is None:
            streets_for_parcels.set_crs(self.crs, inplace=True)
        # Create extent GeoDataFrame from expansion polygon
        extent_gdf = gpd.GeoDataFrame(geometry=[expansion_polygon], crs=self.crs)
        blocks = blocks_from_streets(streets_for_parcels, extent_gdf, precision=0.01)

        # Create zoning layer for expansion area
        zoning_gdf = gpd.GeoDataFrame(
            {
                "geometry": [expansion_polygon],
                "zone_type": ["residential"],
                "zone_id": [1],
            },
            crs=self.crs,
        )

        parcels = subdivide_blocks(
            blocks,
            zoning_gdf,
            expansion_spec,
            SeedState.from_master(expansion_spec.seed + 4, modules=("parcels.subdivision",)),
        )
        parcels = assign_zoning(
            parcels,
            expansion_spec,
            SeedState.from_master(expansion_spec.seed + 5, modules=("parcels.zoning",)),
            unit_type="parcels",
        )

        # Clip parcels
        if len(parcels) > 0:
            parcels.geometry = parcels.geometry.intersection(expansion_polygon)
            parcels = parcels[~parcels.geometry.is_empty]
            if len(parcels) > 0:
                parcels["expansion_step"] = len(self.expansion_history) + 1

        # Generate buildings
        buildings = generate_building_footprints(
            parcels,
            expansion_spec,
            SeedState.from_master(expansion_spec.seed + 6, modules=("buildings.footprints",)),
        )
        if len(buildings) > 0:
            buildings["expansion_step"] = len(self.expansion_history) + 1

        # Generate address points
        addresses = generate_address_points(
            streets,
            parcels,
            buildings,
            expansion_spec,
            SeedState.from_master(
                expansion_spec.seed + 7, modules=("address_points", "buildings.subaddress")
            ),
        )
        if len(addresses) > 0:
            addresses["expansion_step"] = len(self.expansion_history) + 1

        # Generate operational layers
        stations = generate_stations(
            expansion_spec,
            streets,
            boundaries,
            SeedState.from_master(expansion_spec.seed + 8, modules=("operational.stations",)),
        )
        if len(stations) > 0:
            stations["expansion_step"] = len(self.expansion_history) + 1

        response_zones = generate_response_zones(
            expansion_spec,
            boundaries,
            stations,
            streets,
            SeedState.from_master(expansion_spec.seed + 9, modules=("operational.zones",)),
        )
        if len(response_zones) > 0:
            response_zones["expansion_step"] = len(self.expansion_history) + 1

        run_cards = generate_run_cards(
            expansion_spec,
            response_zones,
            stations,
            SeedState.from_master(expansion_spec.seed + 10, modules=("operational.run_cards",)),
        )
        if len(run_cards) > 0:
            run_cards["expansion_step"] = len(self.expansion_history) + 1

        # Collect all new layers
        new_layers = {}
        for name, gdf in [
            ("RoadCenterLine", streets),
            ("Parcel", parcels),
            ("BuildingFootprint", buildings),
            ("SiteStructureAddressPoint", addresses),
            (
                "FireStationPoint",
                stations.get("FireStationPoint") if isinstance(stations, dict) else None,
            ),
            (
                "PoliceStationPoint",
                stations.get("PoliceStationPoint") if isinstance(stations, dict) else None,
            ),
            (
                "EmsStationPoint",
                stations.get("EmsStationPoint") if isinstance(stations, dict) else None,
            ),
            (
                "HospitalPoint",
                stations.get("HospitalPoint") if isinstance(stations, dict) else None,
            ),
            (
                "FireZonePolygon",
                response_zones.get("FireZonePolygon") if isinstance(response_zones, dict) else None,
            ),
            (
                "PoliceZonePolygon",
                response_zones.get("PoliceZonePolygon")
                if isinstance(response_zones, dict)
                else None,
            ),
            (
                "EmsZonePolygon",
                response_zones.get("EmsZonePolygon") if isinstance(response_zones, dict) else None,
            ),
            ("FireRunCard", run_cards.get("FireRunCard") if isinstance(run_cards, dict) else None),
            (
                "PoliceRunCard",
                run_cards.get("PoliceRunCard") if isinstance(run_cards, dict) else None,
            ),
            ("EmsRunCard", run_cards.get("EmsRunCard") if isinstance(run_cards, dict) else None),
        ]:
            if gdf is not None and len(gdf) > 0:
                new_layers[name] = gdf

        return new_layers

    def _create_expansion_spec(
        self, config: ExpansionConfig, expansion_polygon: Polygon
    ) -> TownSpec:
        """Create a TownSpec for the expansion area."""
        bounds = expansion_polygon.bounds

        # Base spec from existing town
        base_spec = self.spec.model_copy(deep=True)
        base_spec.extent = ExtentConfig(
            minx=bounds[0], miny=bounds[1], maxx=bounds[2], maxy=bounds[3]
        )

        # Apply profile-specific adjustments
        if config.profile == ExpansionProfile.URBAN:
            base_spec.street_hierarchy.local.target_length_km *= 0.5
            base_spec.street_hierarchy.local.spacing_m = int(
                base_spec.street_hierarchy.local.spacing_m * 0.7
            )
        elif config.profile == ExpansionProfile.RURAL:
            base_spec.street_hierarchy.local.target_length_km *= 2.0
            base_spec.street_hierarchy.local.spacing_m = int(
                base_spec.street_hierarchy.local.spacing_m * 2.0
            )

        # Apply density gradient to zoning
        if config.density_gradient:
            # Adjust zoning proportions based on distance from center
            pass  # TODO: implement density gradient zoning

        # Apply overrides
        if config.street_hierarchy_override:
            for level, params in config.street_hierarchy_override.items():
                if hasattr(base_spec.street_hierarchy, level):
                    for k, v in params.items():
                        setattr(getattr(base_spec.street_hierarchy, level), k, v)

        if config.zoning_override:
            for zone, params in config.zoning_override.items():
                if zone in base_spec.zoning:
                    for k, v in params.items():
                        setattr(base_spec.zoning[zone], k, v)

        return base_spec

    def _connect_to_existing(
        self, new_layers: dict[str, gpd.GeoDataFrame], config: ExpansionConfig
    ) -> list[str]:
        """Connect new streets to existing road network."""
        connections = []

        if "RoadCenterLine" not in new_layers or self.road_network is None:
            return connections

        new_streets = new_layers["RoadCenterLine"]
        existing_roads = self.road_network

        # Find closest endpoints between new and existing
        new_endpoints = []
        for geom in new_streets.geometry:
            if isinstance(geom, LineString):
                coords = list(geom.coords)
                new_endpoints.append(Point(coords[0]))
                new_endpoints.append(Point(coords[-1]))

        existing_endpoints = []
        for geom in existing_roads.geometry:
            if isinstance(geom, LineString):
                coords = list(geom.coords)
                existing_endpoints.append(Point(coords[0]))
                existing_endpoints.append(Point(coords[-1]))

        # Find closest pairs
        from scipy.spatial import KDTree

        if new_endpoints and existing_endpoints:
            existing_coords = np.array([(p.x, p.y) for p in existing_endpoints])
            tree = KDTree(existing_coords)

            connections_made = 0
            for new_pt in new_endpoints:
                if connections_made >= config.min_connections:
                    break
                dist, idx = tree.query([new_pt.x, new_pt.y])
                if dist < 500:  # Within 500m
                    # Create connector road
                    existing_pt = existing_endpoints[idx]
                    LineString([(new_pt.x, new_pt.y), (existing_pt.x, existing_pt.y)])
                    connections.append(f"Connector: new_endpoint to existing_node_{idx}")
                    connections_made += 1

        return connections

    def _merge_layers(self, new_layers: dict[str, gpd.GeoDataFrame]) -> dict[str, gpd.GeoDataFrame]:
        """Merge new layers with existing layers."""
        merged = {}
        for name, new_gdf in new_layers.items():
            if name in self.layers and len(self.layers[name]) > 0:
                # Concatenate
                merged[name] = gpd.GeoDataFrame(
                    pd.concat([self.layers[name], new_gdf], ignore_index=True), crs=self.crs
                )
            else:
                merged[name] = new_gdf

        # Add unchanged layers
        for name, gdf in self.layers.items():
            if name not in merged:
                merged[name] = gdf

        return merged

    def _record_expansion_version(self, config: ExpansionConfig, _area_ha: float, features: dict):
        """Record expansion as a new version."""
        if not self.version_obj:
            self.version_manager.init("1.0.0")
            self.version_obj = self.version_manager.load()

        # Determine change type
        ct = ChangeType(config.version_change_type)

        new_version = self.version_manager.bump_version(ct)

        # Add changelog entry
        entry = ChangeEntry(
            version=new_version.version,
            change_type=ChangeType(config.version_change_type),
            category=ChangeCategory.DATA,
            description=config.version_description
            or f"Expansion: {config.mode.value} ({config.expansion_area_ha} ha)",
            details={
                "mode": config.mode.value,
                "profile": config.profile.value,
                "area_ha": config.expansion_area_ha,
                "features_added": features,
            },
            layer_affected="multiple",
            feature_count_delta=sum(features.values()),
        )

        self.version_manager.add_change(entry)

    def export_updated_town(self, output_path: str | Path) -> Path:
        """Export the expanded town to a new GeoPackage."""
        merged = {}
        for name, gdf in self.layers.items():
            if len(gdf) > 0:
                merged[name] = gdf

        # Add expansion metadata
        metadata_extra = {
            "expansion_history": json.dumps(
                [
                    self._config_to_dict(c) if hasattr(c, "mode") else c
                    for c in self.expansion_history
                ]
            ),
            "expansion_count": str(len(self.expansion_history)),
        }

        export_geopackage(
            layers=self.layers,
            spec=self.spec,
            seed_state=SeedState(self.spec.seed),
            output_path=output_path,
            metadata_extra=metadata_extra,
            version=self.version_obj,
        )

        return Path(output_path)

    def preview_expansion(self, config: ExpansionConfig) -> dict:
        """Preview expansion without executing."""
        expansion_polygon = self._create_expansion_area(config)

        if expansion_polygon is None or expansion_polygon.is_empty:
            return {"error": "Could not create expansion area"}

        area_ha = expansion_polygon.area / 10000

        # Estimate features based on density
        density = config.density_gradient.center_density
        est_streets = int(area_ha * 0.5 * density)
        est_parcels = int(area_ha * 8 * density)
        est_buildings = int(area_ha * 12 * density)
        est_addresses = int(area_ha * 15 * density)

        return {
            "mode": config.mode.value,
            "profile": config.profile.value,
            "expansion_polygon": expansion_polygon,
            "area_ha": area_ha,
            "estimated_features": {
                "streets": est_streets,
                "parcels": est_parcels,
                "buildings": est_buildings,
                "addresses": est_addresses,
            },
            "overlaps_existing": self._check_overlap(expansion_polygon),
        }

    def _config_to_dict(self, config: ExpansionConfig) -> dict:
        """Convert ExpansionConfig to a JSON-serializable dict."""
        return {
            "mode": config.mode.value,
            "profile": config.profile.value,
            "expansion_area_ha": config.expansion_area_ha,
            "direction_deg": config.direction_deg,
            "corridor_width_m": config.corridor_width_m,
            "satellite_distance_m": config.satellite_distance_m,
            "density_gradient": {
                "center_density": config.density_gradient.center_density,
                "edge_density": config.density_gradient.edge_density,
                "decay_type": config.density_gradient.decay_type,
                "decay_rate": config.density_gradient.decay_rate,
            },
            "triggers": {
                "population_threshold": config.triggers.population_threshold,
                "density_threshold": config.triggers.density_threshold,
                "time_interval_years": config.triggers.time_interval_years,
                "demand_surplus_ratio": config.triggers.demand_surplus_ratio,
            },
            "street_hierarchy_override": config.street_hierarchy_override,
            "zoning_override": config.zoning_override,
            "connect_to_existing": config.connect_to_existing,
            "min_connections": config.min_connections,
            "create_new_version": config.create_new_version,
            "version_change_type": config.version_change_type,
            "version_description": config.version_description,
        }

    def _check_overlap(self, expansion_polygon: Polygon) -> bool:
        """Check if expansion area overlaps with existing development."""
        if self.town_extent:
            town_poly = box(*self.town_extent.bounds)
            return expansion_polygon.intersects(town_poly)
        return False


# ─── Profile Presets ────────────────────────────────────────────────────────

EXPANSION_PROFILES = {
    ExpansionProfile.URBAN: {
        "density_gradient": DensityGradient(
            center_density=1.0, edge_density=0.6, decay_type="exponential", decay_rate=1.0
        ),
        "street_hierarchy_override": {
            "local": {"spacing_m": 60, "target_length_km": 0.3},
        },
        "zoning_override": {
            "residential": {"proportion": 0.5, "floors": [2, 5]},
            "commercial": {"proportion": 0.3, "floors": [1, 8]},
        },
    },
    ExpansionProfile.SUBURBAN: {
        "density_gradient": DensityGradient(
            center_density=0.7, edge_density=0.3, decay_type="exponential", decay_rate=1.5
        ),
        "street_hierarchy_override": {
            "local": {"spacing_m": 80, "target_length_km": 0.5},
        },
        "zoning_override": {
            "residential": {"proportion": 0.7, "floors": [1, 3]},
            "commercial": {"proportion": 0.2, "floors": [1, 3]},
        },
    },
    ExpansionProfile.RURAL: {
        "density_gradient": DensityGradient(
            center_density=0.4, edge_density=0.1, decay_type="linear", decay_rate=1.0
        ),
        "street_hierarchy_override": {
            "local": {"spacing_m": 150, "target_length_km": 1.0},
        },
        "zoning_override": {
            "residential": {"proportion": 0.5, "floors": [1, 2]},
            "commercial": {"proportion": 0.1, "floors": [1, 2]},
        },
    },
    ExpansionProfile.CORRIDOR: {
        "density_gradient": DensityGradient(
            center_density=0.8, edge_density=0.2, decay_type="exponential", decay_rate=2.0
        ),
        "street_hierarchy_override": {
            "arterial": {"spacing_m": 300, "target_length_km": 5.0},
            "collector": {"spacing_m": 150, "target_length_km": 1.0},
        },
    },
    ExpansionProfile.TRANSIT_ORIENTED: {
        "density_gradient": DensityGradient(
            center_density=1.2, edge_density=0.4, decay_type="exponential", decay_rate=0.8
        ),
        "street_hierarchy_override": {
            "local": {"spacing_m": 50, "target_length_km": 0.2},
            "collector": {"spacing_m": 100, "target_length_km": 0.5},
        },
        "zoning_override": {
            "residential": {"proportion": 0.4, "floors": [3, 10]},
            "commercial": {"proportion": 0.4, "floors": [2, 8]},
            "civic": {"proportion": 0.1, "floors": [1, 5]},
        },
    },
}
