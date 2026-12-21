"""
Regional Assembly & Merging for SynthGIS.

Assembles multiple synthetic towns into a regional GIS,
with connector infrastructure, service boundary harmonization,
and a unified regional routing graph.

Supports:
- Merging multiple town GeoPackages into one region
- Connector infrastructure (highway, arterial, rail) between towns
- Regional PSAP and mutual aid service boundaries
- Regional routing graph generation
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
from shapely import make_valid, set_precision
from shapely.geometry import LineString, Point, box
from shapely.ops import unary_union

from .boundaries import SERVICE_URN, BoundaryLayers
from .config import TownSpec
from .seeding import SeedState, make_nguid


class ConnectorType(StrEnum):
    """Types of regional connector infrastructure."""

    HIGHWAY = "highway"  # Limited-access regional highway
    ARTERIAL = "arterial"  # Regional arterial road
    RAIL = "rail"  # Regional rail line


@dataclass(slots=True)
class TownRef:
    """Reference to a member town in the region."""

    name: str
    gpkg_path: Path
    center: Point
    extent: box
    layers: dict[str, gpd.GeoDataFrame]


@dataclass(slots=True)
class ConnectorConfig:
    """Configuration for regional connector infrastructure."""

    highway_spacing_km: float = 25.0  # Target spacing between highways
    arterial_spacing_km: float = 10.0  # Target spacing between arterials
    rail_spacing_km: float = 50.0  # Target spacing between rail lines
    connector_buffer_m: float = 200.0  # Buffer around connectors for access roads
    min_town_connection_dist_m: float = 5000.0  # Min distance before connecting towns


@dataclass(slots=True)
class RegionSpec:
    """Specification for a regional assembly."""

    name: str
    crs: str = "EPSG:3857"
    connector_config: ConnectorConfig = field(default_factory=ConnectorConfig)
    create_regional_psap: bool = True
    create_mutual_aid_zones: bool = True
    build_regional_routing: bool = True


@dataclass(slots=True)
class AssemblyResult:
    """Result of a regional assembly operation."""

    success: bool
    region_gpkg: Path | None = None
    towns: list[TownRef] = field(default_factory=list)
    connectors: dict[str, gpd.GeoDataFrame] = field(default_factory=dict)
    regional_boundaries: BoundaryLayers | None = None
    regional_routing_graph: nx.Graph | None = None
    area_sq_km: float = 0.0
    total_population: int = 0
    warnings: list[str] = field(default_factory=list)


class RegionAssembler:
    """
    Assembles multiple synthetic towns into a regional GIS.

    Merges town layers, adds connector infrastructure between towns,
    harmonizes service boundaries (regional PSAP, mutual aid),
    and builds a unified regional routing graph.
    """

    def __init__(
        self,
        region_spec: RegionSpec,
        seed: int | None = None,
    ):
        """
        Initialize region assembler.

        Args:
            region_spec: Regional assembly specification
            seed: Master seed for reproducible generation
        """
        self.region_spec = region_spec
        self.seed = seed or int(np.random.default_rng().integers(2**32))
        self.rng = np.random.default_rng(self.seed)
        self.towns: list[TownRef] = []
        self.regional_layers: dict[str, gpd.GeoDataFrame] = {}
        self.regional_graph: nx.Graph | None = None

    def add_town(self, gpkg_path: Path | str, name: str | None = None) -> TownRef:
        """
        Load a town GeoPackage and add it to the region.

        Args:
            gpkg_path: Path to town GeoPackage
            name: Optional town name (defaults to filename stem)

        Returns:
            TownRef for the added town
        """
        gpkg_path = Path(gpkg_path)
        if name is None:
            name = gpkg_path.stem

        import pyogrio

        layers = {}
        for layer_row in pyogrio.list_layers(gpkg_path):
            # pyogrio.list_layers returns rows like [layer_name, geometry_type]
            layer_name = layer_row[0] if hasattr(layer_row, "__getitem__") else layer_row
            try:
                gdf = gpd.read_file(gpkg_path, layer=layer_name)
                if len(gdf) > 0 and gdf.geometry is not None:
                    layers[layer_name] = gdf
            except Exception:
                continue

        # Compute town center and extent
        developed = []
        for name_key in [
            "BuildingFootprint",
            "Parcel",
            "RoadCenterLine",
            "SiteStructureAddressPoint",
        ]:
            if name_key in layers and len(layers[name_key]) > 0:
                developed.append(layers[name_key].geometry.unary_union)

        if developed:
            extent_union = unary_union(developed)
            center = extent_union.centroid
            extent = box(*extent_union.bounds)
        else:
            roads = layers.get("RoadCenterLine")
            if roads is not None and len(roads) > 0:
                extent_union = roads.geometry.unary_union
                center = extent_union.centroid
                extent = box(*roads.total_bounds)
            else:
                center = Point(0, 0)
                extent = box(-1000, -1000, 1000, 1000)

        town_ref = TownRef(
            name=name,
            gpkg_path=gpkg_path,
            center=center,
            extent=extent,
            layers=layers,
        )
        self.towns.append(town_ref)
        return town_ref

    def assemble(self) -> AssemblyResult:
        """
        Assemble all added towns into a region.

        Returns:
            AssemblyResult with merged layers, connectors, and routing graph
        """
        if len(self.towns) < 1:
            return AssemblyResult(
                success=False,
                warnings=["No towns added to region"],
            )

        warnings: list[str] = []

        # Merge all town layers
        self._merge_town_layers()

        # Generate connector infrastructure between towns
        if len(self.towns) >= 2:
            connectors = self._generate_connectors()
            self.regional_layers.update(connectors)
        else:
            connectors = {}

        # Harmonize service boundaries (regional PSAP, mutual aid)
        regional_boundaries = None
        if self.region_spec.create_regional_psap or self.region_spec.create_mutual_aid_zones:
            regional_boundaries = self._harmonize_boundaries()
            if regional_boundaries:
                self.regional_layers["ProvisioningPolygon"] = regional_boundaries.provisioning
                self.regional_layers["PsapPolygon"] = regional_boundaries.psap
                self.regional_layers["FirePolygon"] = regional_boundaries.fire
                self.regional_layers["PolicePolygon"] = regional_boundaries.police
                self.regional_layers["EmsPolygon"] = regional_boundaries.ems

        # Build regional routing graph
        regional_graph = None
        if self.region_spec.build_regional_routing:
            regional_graph = self._build_regional_routing_graph()
            self.regional_graph = regional_graph

        # Calculate stats
        area_sq_km = 0.0
        total_population = 0
        for town in self.towns:
            area_sq_km += town.extent.area / 1e6
            if "SiteStructureAddressPoint" in town.layers:
                total_population += len(town.layers["SiteStructureAddressPoint"]) * 2.5

        return AssemblyResult(
            success=True,
            towns=self.towns,
            connectors=connectors,
            regional_boundaries=regional_boundaries,
            regional_routing_graph=regional_graph,
            area_sq_km=area_sq_km,
            total_population=int(total_population),
            warnings=warnings,
        )

    def _merge_town_layers(self):
        """Merge layers from all towns into regional layers."""
        layer_names = [
            "RoadCenterLine",
            "Parcel",
            "BuildingFootprint",
            "SiteStructureAddressPoint",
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
        ]

        for layer_name in layer_names:
            merged_gdfs = []
            for town in self.towns:
                if layer_name in town.layers and len(town.layers[layer_name]) > 0:
                    gdf = town.layers[layer_name].copy()
                    gdf["town_name"] = town.name
                    gdf["town_source"] = str(town.gpkg_path)
                    merged_gdfs.append(gdf)

            if merged_gdfs:
                # Ensure all have same CRS
                crs = self.region_spec.crs
                for gdf in merged_gdfs:
                    if gdf.crs is None:
                        gdf.set_crs(crs, inplace=True)
                    elif str(gdf.crs) != crs:
                        gdf = gdf.to_crs(crs)

                merged = gpd.GeoDataFrame(
                    pd.concat(merged_gdfs, ignore_index=True),
                    crs=crs,
                )
                self.regional_layers[layer_name] = merged

    def _generate_connectors(self) -> dict[str, gpd.GeoDataFrame]:
        """
        Generate connector infrastructure between towns.

        Creates highways, arterials, and (optionally) rail lines
        connecting town centers and following regional patterns.
        """
        connectors: dict[str, gpd.GeoDataFrame] = {}

        if len(self.towns) < 2:
            return connectors

        town_pairs = []
        for i in range(len(self.towns)):
            for j in range(i + 1, len(self.towns)):
                t1, t2 = self.towns[i], self.towns[j]
                dist = t1.center.distance(t2.center)
                if dist >= self.region_spec.connector_config.min_town_connection_dist_m:
                    town_pairs.append((t1, t2, dist))

        # Sort by distance (connect closest towns first)
        town_pairs.sort(key=lambda x: x[2])

        if not town_pairs:
            # No town pairs meet the minimum distance - skip connectors
            return connectors

        highway_lines = []
        arterial_lines = []
        rail_lines = []

        connected_towns = {town_pairs[0][0].name, town_pairs[0][1].name}
        highway_count = 0
        arterial_count = 0
        rail_count = 0

        for t1, t2, dist in town_pairs:
            # Create a straight-line connector between town centers
            line = LineString([t1.center, t2.center])
            line = make_valid(set_precision(line, 0.01))

            # Determine connector type based on distance and existing connectivity
            t1_connected = t1.name in connected_towns
            t2_connected = t2.name in connected_towns

            if dist > self.region_spec.connector_config.highway_spacing_km * 1000:
                # Long-distance: highway
                highway_lines.append(
                    {
                        "connector_id": f"HWY{highway_count:03d}",
                        "connector_type": "highway",
                        "town_from": t1.name,
                        "town_to": t2.name,
                        "length_m": dist,
                        "geometry": line,
                    }
                )
                highway_count += 1
                connected_towns.add(t1.name)
                connected_towns.add(t2.name)
            elif not (t1_connected and t2_connected):
                # Medium-distance: arterial
                arterial_lines.append(
                    {
                        "connector_id": f"ART{arterial_count:03d}",
                        "connector_type": "arterial",
                        "town_from": t1.name,
                        "town_to": t2.name,
                        "length_m": dist,
                        "geometry": line,
                    }
                )
                arterial_count += 1
                connected_towns.add(t1.name)
                connected_towns.add(t2.name)
            else:
                # Already connected: optional rail
                if self.rng.random() < 0.3:
                    rail_lines.append(
                        {
                            "connector_id": f"RAIL{rail_count:03d}",
                            "connector_type": "rail",
                            "town_from": t1.name,
                            "town_to": t2.name,
                            "length_m": dist,
                            "geometry": line,
                        }
                    )
                    rail_count += 1

        if highway_lines:
            connectors["RegionalHighway"] = gpd.GeoDataFrame(
                highway_lines, crs=self.region_spec.crs
            )
        if arterial_lines:
            connectors["RegionalArterial"] = gpd.GeoDataFrame(
                arterial_lines, crs=self.region_spec.crs
            )
        if rail_lines:
            connectors["RegionalRail"] = gpd.GeoDataFrame(rail_lines, crs=self.region_spec.crs)

        return connectors

    def _harmonize_boundaries(self) -> BoundaryLayers | None:
        """
        Harmonize service boundaries across towns into regional boundaries.

        Creates a regional provisioning boundary (union of all town extents),
        regional PSAP boundaries (merged/voronoi), and mutual aid zones.
        """
        # Regional provisioning boundary = union of all town extents
        extents = [t.extent for t in self.towns]
        regional_extent = unary_union(extents)

        provisioning = gpd.GeoDataFrame(
            [
                {
                    "NGUID": make_nguid(self.region_spec.name, "prov", 1),
                    "Name": f"{self.region_spec.name} Regional Provisioning",
                    "ServiceURN": SERVICE_URN["psap"],
                    "State": "REGIONAL",
                    "County": "REGIONAL",
                    "DateUpdate": "2026-01-01",
                    "DataSource": "SYNTHETIC",
                    "Disclaimer": "SYNTHETIC DATA",
                    "geometry": regional_extent,
                }
            ],
            crs=self.region_spec.crs,
        )

        # Regional PSAP: one PSAP per town, merged into regional layer
        psap_features = []
        for i, town in enumerate(self.towns):
            psap_features.append(
                {
                    "NGUID": make_nguid(self.region_spec.name, "psap", i + 1),
                    "Name": f"{town.name} Regional PSAP",
                    "ServiceURN": SERVICE_URN["psap"],
                    "State": "REGIONAL",
                    "County": "REGIONAL",
                    "DateUpdate": "2026-01-01",
                    "DataSource": "SYNTHETIC",
                    "Disclaimer": "SYNTHETIC DATA",
                    "town_served": town.name,
                    "geometry": town.extent,
                }
            )

        psap = gpd.GeoDataFrame(psap_features, crs=self.region_spec.crs)

        # Fire, police, EMS boundaries: use town extents as base zones
        fire_features = []
        police_features = []
        ems_features = []
        for i, town in enumerate(self.towns):
            base = {
                "NGUID": make_nguid(self.region_spec.name, "svc", i + 1),
                "Name": f"{town.name} Service Area",
                "ServiceURN": SERVICE_URN["fire"],
                "State": "REGIONAL",
                "County": "REGIONAL",
                "DateUpdate": "2026-01-01",
                "DataSource": "SYNTHETIC",
                "Disclaimer": "SYNTHETIC DATA",
                "town_served": town.name,
                "geometry": town.extent,
            }
            fire_features.append({**base, "ServiceURN": SERVICE_URN["fire"]})
            police_features.append({**base, "ServiceURN": SERVICE_URN["police"]})
            ems_features.append({**base, "ServiceURN": SERVICE_URN["ems"]})

        fire = gpd.GeoDataFrame(fire_features, crs=self.region_spec.crs)
        police = gpd.GeoDataFrame(police_features, crs=self.region_spec.crs)
        ems = gpd.GeoDataFrame(ems_features, crs=self.region_spec.crs)

        return BoundaryLayers(
            provisioning=provisioning,
            psap=psap,
            fire=fire,
            police=police,
            ems=ems,
        )

    def _build_regional_routing_graph(self) -> nx.Graph | None:
        """
        Build a unified regional routing graph connecting all town street networks
        via connector infrastructure.

        Returns:
            NetworkX graph with all town streets plus connectors
        """
        G = nx.Graph()

        # Add all town street networks
        for town in self.towns:
            roads = town.layers.get("RoadCenterLine")
            if roads is None or len(roads) == 0:
                continue

            for _, row in roads.iterrows():
                geom = row.geometry
                if geom is None or geom.is_empty:
                    continue
                if geom.geom_type not in ("LineString", "MultiLineString"):
                    continue

                coords = list(geom.coords)
                if len(coords) < 2:
                    continue

                # Add nodes and edges
                for i in range(len(coords) - 1):
                    p1 = coords[i]
                    p2 = coords[i + 1]
                    dist = Point(p1).distance(Point(p2))
                    G.add_node(p1, x=p1[0], y=p1[1], town=town.name)
                    G.add_node(p2, x=p2[0], y=p2[1], town=town.name)
                    G.add_edge(
                        p1,
                        p2,
                        length=dist,
                        town=town.name,
                        road_class=row.get("RoadClass", "LOCAL"),
                    )

        # Add connector edges between town networks
        connector_layers = [
            ("RegionalHighway", "highway", 65.0),  # mph
            ("RegionalArterial", "arterial", 45.0),
            ("RegionalRail", "rail", 50.0),
        ]

        for layer_name, road_class, speed_mph in connector_layers:
            if layer_name not in self.regional_layers:
                continue
            gdf = self.regional_layers[layer_name]
            for _, row in gdf.iterrows():
                geom = row.geometry
                if geom is None or geom.is_empty:
                    continue
                coords = list(geom.coords)
                if len(coords) < 2:
                    continue

                # Connect to nearest town network nodes
                start_pt = Point(coords[0])
                end_pt = Point(coords[-1])

                # Find nearest existing nodes in each town's network
                start_node = self._find_nearest_node(G, start_pt)
                end_node = self._find_nearest_node(G, end_pt)

                if start_node is not None and end_node is not None:
                    dist = start_pt.distance(end_pt)
                    G.add_edge(
                        start_node,
                        end_node,
                        length=dist,
                        town="REGIONAL",
                        road_class=road_class,
                        speed_mph=speed_mph,
                    )

        return G if len(G.nodes) > 0 else None

    def _find_nearest_node(self, G: nx.Graph, pt: Point) -> tuple | None:
        """Find the nearest node in graph G to point pt."""
        if len(G.nodes) == 0:
            return None
        best_node = None
        best_dist = float("inf")
        for node in G.nodes:
            d = pt.distance(Point(node))
            if d < best_dist:
                best_dist = d
                best_node = node
        return best_node

    def export_region(self, output_path: Path | str) -> Path:
        """
        Export the assembled region to a GeoPackage.

        Args:
            output_path: Path for output GeoPackage

        Returns:
            Path to exported GeoPackage
        """
        output_path = Path(output_path)

        # Collect all layers
        all_layers = {}
        all_layers.update(self.regional_layers)

        # Add town-specific layers with town prefix
        for town in self.towns:
            for name, gdf in town.layers.items():
                if name not in all_layers:
                    prefixed = f"{town.name}_{name}"
                    gdf_copy = gdf.copy()
                    gdf_copy["town_name"] = town.name
                    all_layers[prefixed] = gdf_copy

        # Export using existing geopackage exporter
        from .export.geopackage import export_geopackage

        # Build a minimal spec for export
        spec = TownSpec.model_validate(
            {
                "extent": {
                    "minx": min(t.extent.bounds[0] for t in self.towns),
                    "miny": min(t.extent.bounds[1] for t in self.towns),
                    "maxx": max(t.extent.bounds[2] for t in self.towns),
                    "maxy": max(t.extent.bounds[3] for t in self.towns),
                },
                "street_hierarchy": {
                    "arterial": {"road_class": "SH", "speed_mph": 55},
                    "collector": {"road_class": "CO", "speed_mph": 35},
                    "local": {"road_class": "LO", "speed_mph": 25},
                    "cul_de_sac": {"road_class": "LO", "speed_mph": 15},
                },
                "zoning": {
                    "residential": {
                        "proportion": 0.65,
                        "min_parcel_sqm": 400,
                        "max_parcel_sqm": 2000,
                        "setback_m": 6,
                        "building_coverage": 0.35,
                        "floors": [1, 2],
                    },
                    "commercial": {
                        "proportion": 0.20,
                        "min_parcel_sqm": 800,
                        "max_parcel_sqm": 5000,
                        "setback_m": 10,
                        "building_coverage": 0.5,
                        "floors": [1, 2, 3],
                    },
                    "industrial": {
                        "proportion": 0.10,
                        "min_parcel_sqm": 2000,
                        "max_parcel_sqm": 20000,
                        "setback_m": 15,
                        "building_coverage": 0.4,
                        "floors": [1],
                    },
                    "civic": {
                        "proportion": 0.05,
                        "min_parcel_sqm": 1000,
                        "max_parcel_sqm": 10000,
                        "setback_m": 10,
                        "building_coverage": 0.4,
                        "floors": [1, 2],
                    },
                },
                "crs": {"projected": self.region_spec.crs, "geographic": "EPSG:4326"},
            }
        )

        export_geopackage(
            layers=all_layers,
            spec=spec,
            seed_state=SeedState(self.seed),
            output_path=output_path,
        )

        # Write extra layers not in NENA_LAYER_ORDER (connectors, prefixed town layers)
        import pyogrio

        from .export.geopackage import NENA_LAYER_ORDER

        extra_layers = {
            name: gdf
            for name, gdf in all_layers.items()
            if name not in NENA_LAYER_ORDER and len(gdf) > 0
        }

        if extra_layers:
            for layer_name, gdf in extra_layers.items():
                gdf = gdf.copy()
                if gdf.crs is None:
                    gdf.set_crs(self.spec.crs.projected, inplace=True)
                pyogrio.write_dataframe(
                    gdf,
                    output_path,
                    layer=layer_name,
                    driver="GPKG",
                    overwrite=False,
                    append=True,
                )

        return output_path
