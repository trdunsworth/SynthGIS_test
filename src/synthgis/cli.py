"""
SynthGIS Command Line Interface.

Main entry point for generating, validating, and exporting synthetic town data.
"""

from __future__ import annotations

import contextlib
import json
import pickle
from datetime import datetime
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import typer
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

from .address_points import generate_address_points
from .boundaries import generate_all_boundaries
from .buildings import generate_building_footprints, generate_buildings_3d
from .config import TownSpec, load_town_spec
from .expansion import (
    DensityGradient,
    ExpansionConfig,
    ExpansionMode,
    ExpansionProfile,
    GrowthTriggers,
    TownExpander,
)
from .expansion import ExpansionProfile as ExpansionProfileEnum
from .export.geopackage import export_geopackage
from .export.postgis import load_to_postgis
from .geocode import (
    Geocoder,
)
from .h3_index import H3Indexer
from .operational import (
    generate_response_zones,
    generate_run_cards,
    generate_stations,
)
from .parcels.subdivision import subdivide_blocks
from .parcels.tessellation import blocks_from_streets
from .parcels.zoning import assign_zoning
from .region import RegionAssembler, RegionSpec
from .routing import build_routing_graph, export_pgrouting_sql
from .scenarios import ScenarioConfig, ScenarioManager
from .schools import generate_schools
from .seeding import SeedState
from .simulation import CAConfig, GrowthSimulator
from .streets.generator import StreetNetworkGenerator
from .tiles3d import Tile3DConfig, Tiles3DExporter
from .time_travel import TimeTraveler
from .validation.qc_sql import generate_qc_report, run_qc_checks
from .validation.schema import validate_schema_compliance
from .validation.topology import validate_all_topology
from .versioning import (
    ChangeCategory,
    ChangeEntry,
    ChangeType,
    TownVersion,
    VersionManager,
)
from .viz.mapping import create_multi_panel_map, plot_town

app = typer.Typer(
    name="synthgis",
    help="Synthetic City GIS Generator for NG9-1-1 Compliance",
    add_completion=False,
)
console = Console()


@app.command()
def generate(
    config: Path = typer.Option(..., "--config", "-c", help="Town specification YAML file"),
    output: Path = typer.Option(..., "--output", "-o", help="Output GeoPackage path"),
    postgis: str | None = typer.Option(
        None, "--postgis", help="PostGIS connection string (optional)"
    ),
    pgrouting: Path | None = typer.Option(None, "--pgrouting", help="Export pgRouting SQL to file"),
    validate: bool = typer.Option(
        True, "--validate/--no-validate", help="Run topology/schema validation"
    ),
    qc: bool = typer.Option(False, "--qc", help="Run NENA QC checks (requires PostGIS)"),
    seed: int | None = typer.Option(None, "--seed", help="Override master seed"),
    buildings_3d: bool = typer.Option(
        False,
        "--3d/--2d",
        help="Generate 3D buildings (Z-enabled; config buildings_3d.enabled also works)",
    ),
    export_graph: Path | None = typer.Option(
        None, "--export-graph", help="Export routing graph as pickle"
    ),
    export_cityjson: Path | None = typer.Option(
        None, "--export-cityjson", help="Export CityJSON 1.1 (3D city model) to file"
    ),
    dem: Path | None = typer.Option(
        None, "--dem", help="DEM GeoTIFF for terrain-aware generation (overrides terrain.dem_path)"
    ),
    household_size: float = typer.Option(
        2.5,
        "--household-size",
        help="Assumed persons per occupied dwelling unit for the population estimate",
    ),
    vacancy_rate: float = typer.Option(
        0.08, "--vacancy-rate", help="Assumed fraction of dwelling units unoccupied, 0-1"
    ),
    sqm_per_person: float = typer.Option(
        40.0,
        "--sqm-per-person",
        help="Assumed residential m2 per person for the floor-area cross-check",
    ),
    population_target: int | None = typer.Option(
        None,
        "--population-target",
        help=(
            "Approximate resident population to generate for "
            "(overrides population.target in spec; scales extent and calibrates buildings)"
        ),
    ),
):
    """Generate a synthetic town from configuration."""
    console.print("[bold blue]SynthGIS[/bold blue] - Generating synthetic town...")

    # Load configuration
    spec = load_town_spec(config)
    if seed is not None:
        spec.seed = seed

    # Terrain: CLI --dem wins over terrain.dem_path in the spec
    terrain_model = None
    dem_path = dem or getattr(spec.terrain, "dem_path", None)
    if dem_path:
        from .terrain import TerrainModel

        console.print(f"[bold]Loading DEM terrain: {dem_path}[/bold]")
        terrain_model = TerrainModel(dem_path, target_crs=spec.crs.projected)

    # Population target: CLI flag wins over population.target in the spec
    target_population = population_target or getattr(
        getattr(spec, "population", None), "target", None
    )
    pop_tolerance = float(getattr(getattr(spec, "population", None), "tolerance", 0.15) or 0.15)
    calibration_info: dict | None = None
    extent_scale_factor = 1.0
    dry_run_population = None

    master_seed = spec.seed or int(datetime.utcnow().timestamp())

    # Optional dry run: estimate population for the spec extent cheaply
    # (streets -> blocks -> parcels -> buildings, fresh seed copy) and
    # scale the extent so parcel counts roughly match the target. The
    # real pipeline below then replays from the same master seed.
    if target_population and getattr(getattr(spec, "population", None), "auto_scale_extent", True):
        try:
            from .demographics import estimate_population as _est_pop

            dry_seed = SeedState.from_master(master_seed)
            dry_streets = StreetNetworkGenerator(spec, dry_seed).generate().combined
            dry_blocks = blocks_from_streets(dry_streets)
            dry_zoned = assign_zoning(
                dry_blocks, spec, dry_seed, unit_type="blocks", streets=dry_streets
            )
            dry_parcels = subdivide_blocks(dry_zoned, gpd.GeoDataFrame(), spec, dry_seed)
            dry_buildings = generate_building_footprints(dry_parcels, spec, dry_seed)
            dry_estimate = _est_pop(
                dry_buildings,
                household_size=household_size,
                vacancy_rate=vacancy_rate,
                sqm_per_person=sqm_per_person,
            )
            dry_run_population = dry_estimate.population
            if dry_run_population and dry_run_population > 0:
                import math as _math

                linear = _math.sqrt(float(target_population) / float(dry_run_population))
                linear = min(max(linear, 0.2), 5.0)  # cap extent distortion at 25x area
                if abs(linear - 1.0) > 0.01:
                    cx = (spec.extent.minx + spec.extent.maxx) / 2
                    cy = (spec.extent.miny + spec.extent.maxy) / 2
                    half_w = spec.extent.width * linear / 2
                    half_h = spec.extent.height * linear / 2
                    spec.extent.minx, spec.extent.maxx = cx - half_w, cx + half_w
                    spec.extent.miny, spec.extent.maxy = cy - half_h, cy + half_h
                    extent_scale_factor = linear
                    console.print(
                        f"[bold]Population target {target_population:,}:[/bold] "
                        f"dry run estimated {dry_run_population:,.0f} — scaling extent "
                        f"x{linear:.2f} (linear) before generation."
                    )
        except Exception as exc:  # noqa: BLE001 - scaling is best-effort; calibration still applies
            console.print(f"[yellow]Population dry-run scaling skipped: {exc}[/yellow]")

    # Initialize seed state (fresh copy: dry run above used its own)
    seed_state = SeedState.from_master(master_seed)

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        # 1. Boundaries
        task = progress.add_task("Generating boundaries...", total=None)
        boundaries = generate_all_boundaries(spec, seed_state)
        progress.update(task, completed=True)

        # 2. Street network
        task = progress.add_task("Generating street network...", total=None)
        street_gen = StreetNetworkGenerator(spec, seed_state)
        street_network = street_gen.generate()
        progress.update(task, completed=True)

        # 2b. Terrain grade flagging (adds exceeds_max_grade column)
        if terrain_model is not None:
            task = progress.add_task("Constraining streets to terrain...", total=None)
            street_network.combined = terrain_model.constrain_streets(
                street_network.combined,
                max_grade_pct=spec.terrain.max_grade_pct or 8.0,
            )
            progress.update(task, completed=True)

        # 2c. Derive streams from DEM flow accumulation (hydrology)
        if terrain_model is not None and getattr(spec.terrain, "derive_hydrology_from_dem", False):
            task = progress.add_task("Deriving streams from DEM...", total=None)
            threshold = getattr(spec.terrain, "flow_accum_threshold", 1000)
            streams = terrain_model.derive_streams(threshold=threshold)
            if len(streams) > 0:
                street_network.combined = gpd.GeoDataFrame(
                    pd.concat([street_network.combined, streams], ignore_index=True),
                    crs=street_network.combined.crs,
                )
            progress.update(task, completed=True)

        # 3. Blocks from streets
        task = progress.add_task("Generating blocks...", total=None)
        blocks = blocks_from_streets(street_network.combined)
        progress.update(task, completed=True)

        # 4. Zoning
        task = progress.add_task("Assigning zoning...", total=None)
        zoned_blocks = assign_zoning(
            blocks, spec, seed_state, unit_type="blocks", streets=street_network.combined
        )

        # 4a. Terrain-informed zoning suitability
        if terrain_model is not None:
            task = progress.add_task("Computing terrain zoning suitability...", total=None)
            zoned_blocks = terrain_model.zoning_suitability(
                zoned_blocks,
                slope_threshold_deg=getattr(spec.terrain, "slope_threshold_deg", 15.0),
            )
            progress.update(task, completed=True)

        progress.update(task, completed=True)

        # 4b. Named features (university / parks / campuses) claim whole
        # blocks; those blocks are excluded from normal subdivision.
        task = progress.add_task("Placing features...", total=None)
        feature_result = None
        used_block_positions: set[int] = set()
        feature_buildings = gpd.GeoDataFrame()
        feature_sites = gpd.GeoDataFrame()
        if getattr(spec, "features", None):
            from .features import generate_features

            feature_result = generate_features(spec, seed_state, zoned_blocks)
            used_block_positions = set(feature_result.used_block_positions)
            feature_buildings = feature_result.buildings
            feature_sites = feature_result.sites
            if len(feature_sites):
                feature_name_col = "feature_name" in feature_buildings
                counts = {
                    name: int((feature_buildings["feature_name"] == name).sum())
                    if feature_name_col
                    else 0
                    for name in feature_sites["feature_name"]
                }
                console.print(
                    "[bold]Features placed:[/bold] "
                    + ", ".join(
                        f"{row.feature_name} ({row.feature_type}, "
                        f"{counts.get(row.feature_name, 0)} buildings)"
                        for _, row in feature_sites.iterrows()
                    )
                )
        progress.update(task, completed=True)

        # 5. Parcel subdivision (remaining blocks only; feature sites are
        # appended as single parcels so they appear in the Parcel layer)
        task = progress.add_task("Subdividing parcels...", total=None)
        if used_block_positions:
            keep = [i for i in range(len(zoned_blocks)) if i not in used_block_positions]
            parcels = subdivide_blocks(
                zoned_blocks.iloc[keep].reset_index(drop=True), gpd.GeoDataFrame(), spec, seed_state
            )
        else:
            parcels = subdivide_blocks(zoned_blocks, gpd.GeoDataFrame(), spec, seed_state)
        if len(feature_sites):
            for col in ("feature_type", "feature_name"):
                if col not in parcels.columns:
                    parcels[col] = None
                if col not in feature_sites.columns:
                    feature_sites[col] = None
            site_parcels = feature_sites.copy()
            site_parcels["parcel_area"] = site_parcels.geometry.area
            site_parcels["parcel_perimeter"] = site_parcels.geometry.length
            parcels = gpd.GeoDataFrame(
                pd.concat([parcels, site_parcels], ignore_index=True),
                geometry="geometry",
                crs=parcels.crs,
            )
        progress.update(task, completed=True)

        # 5b. Terrain ground elevation per parcel (feeds 3D buildings)
        if terrain_model is not None and len(parcels) > 0:
            task = progress.add_task("Sampling parcel ground elevation...", total=None)
            parcels = terrain_model.zonal_stats(parcels, stats=["mean"])
            if "dem_mean" in parcels.columns:
                parcels["ground_elevation"] = parcels["dem_mean"]
            progress.update(task, completed=True)

        # 6. Building footprints (feature-site parcels are skipped by the
        # footprint generator; feature buildings join here)
        task = progress.add_task("Generating buildings...", total=None)
        buildings = generate_building_footprints(parcels, spec, seed_state)
        if feature_buildings is not None and len(feature_buildings):
            buildings = gpd.GeoDataFrame(
                pd.concat([buildings, feature_buildings], ignore_index=True),
                geometry="geometry",
                crs=buildings.crs if len(buildings) else feature_buildings.crs,
            )
            if "building_area" not in buildings.columns:
                buildings["building_area"] = buildings.geometry.area
            if "building_perimeter" not in buildings.columns:
                buildings["building_perimeter"] = buildings.geometry.length

        # 6a. Target-population calibration (densify / de-densify ladder;
        # feature buildings are protected inside the calibrator)
        if target_population:
            from .demographics import calibrate_population

            max_res_floors = (
                max(spec.zoning.residential.floors) if spec.zoning.residential.floors else 4
            )
            buildings, calibration_info = calibrate_population(
                buildings,
                int(target_population),
                tolerance=pop_tolerance,
                household_size=household_size,
                vacancy_rate=vacancy_rate,
                sqm_per_person=sqm_per_person,
                max_residential_floors=max_res_floors,
                allow_mixed_conversion=bool(
                    getattr(getattr(spec, "mixed_use", None), "enabled", False)
                ),
                rng=seed_state.rng("demographics.calibrate"),
            )
            console.print(
                f"[bold]Population target {target_population:,}:[/bold] "
                f"calibrated estimate {calibration_info['achieved_population']:,} "
                f"({'met' if calibration_info['target_met'] else 'NOT met within tolerance'}; "
                f"actions: {calibration_info['actions'] or 'none'})"
            )

        buildings_2d = buildings.copy()  # keep 2D footprints for export
        progress.update(task, completed=True)

        # 6b. 3D Buildings (CLI --3d or buildings_3d.enabled in spec)
        use_3d = buildings_3d or bool(getattr(spec.buildings_3d, "enabled", False))
        # Assign DEM ground elevation to buildings
        if terrain_model is not None and len(buildings) > 0:
            task = progress.add_task("Sampling building ground elevation...", total=None)
            buildings = terrain_model.building_base_elevations(buildings)
            progress.update(task, completed=True)

        if use_3d:
            task = progress.add_task("Generating 3D buildings...", total=None)
            buildings = generate_buildings_3d(buildings, spec, seed_state)
            progress.update(task, completed=True)

        # 7. Address points
        task = progress.add_task("Generating address points...", total=None)
        address_points = generate_address_points(
            street_network.combined, parcels, buildings, spec, seed_state
        )
        progress.update(task, completed=True)

        # 8. Operational layers
        # NOTE: generate_all_operational() merges stations/zones/run_cards into
        # one dict keyed by service, so the three collide (run cards win).
        # Call the stages separately so each output layer gets the right frame.
        task = progress.add_task("Generating operational layers...", total=None)
        boundary_map = {
            "provisioning": boundaries.provisioning,
            "psap": boundaries.psap,
            "fire": boundaries.fire,
            "police": boundaries.police,
            "ems": boundaries.ems,
        }
        stations = generate_stations(spec, street_network.combined, boundary_map, seed_state)
        zones = generate_response_zones(
            spec, boundary_map, stations, street_network.combined, seed_state
        )
        run_cards = generate_run_cards(spec, zones, stations, seed_state)
        # Run cards are tabular dispatch rules (no geometry); attach each
        # zone's centroid so they export as spatial point layers.
        for service, cards in run_cards.items():
            service_zones = zones.get(service)
            if cards is None or len(cards) == 0 or service_zones is None or len(service_zones) == 0:
                continue
            centroids = dict(
                zip(
                    service_zones.get("ZoneNum", []),
                    service_zones.geometry.centroid,
                    strict=False,
                )
            )
            if "geometry" not in cards.columns and centroids:
                cards = cards.copy()
                cards["geometry"] = cards.get("ZoneID", pd.Series([None] * len(cards))).map(
                    lambda z, c=centroids: c.get(z)
                )
                if cards["geometry"].notna().any():
                    run_cards[service] = gpd.GeoDataFrame(
                        cards, geometry="geometry", crs=spec.crs.projected
                    )
        progress.update(task, completed=True)

        # 8c. Engineering layers (hydrants, signals, driveways, contours)
        task = progress.add_task("Generating engineering layers...", total=None)
        from .operational import (
            generate_contours,
            generate_driveways,
            generate_hydrants,
            generate_traffic_signals,
        )

        hydrants = generate_hydrants(spec, street_network.combined, seed_state)
        signals = generate_traffic_signals(spec, street_network.combined, seed_state)
        driveways = generate_driveways(spec, parcels, street_network.combined, seed_state)
        contours = generate_contours(spec, seed_state)
        progress.update(task, completed=True)

        # 8b. H3 zone layers (opt-in via h3.enabled + h3.zones_as_h3)
        h3_layers: dict[str, gpd.GeoDataFrame] = {}
        if getattr(spec.h3, "enabled", False) and getattr(spec.h3, "zones_as_h3", False):
            task = progress.add_task("Building H3 zone layers...", total=None)
            from .h3_index import H3Indexer

            indexer = H3Indexer(resolution=spec.h3.resolution)
            for service, layer_name in (
                ("fire", "FireZoneH3Polygon"),
                ("police", "PoliceZoneH3Polygon"),
                ("ems", "EmsZoneH3Polygon"),
            ):
                service_zones = zones.get(service)
                if service_zones is not None and len(service_zones) > 0:
                    cells = indexer.zones_to_h3(service_zones)
                    if cells is not None and len(cells) > 0:
                        # Keep town CRS so all layers share one reference
                        h3_layers[layer_name] = cells.to_crs(spec.crs.projected)
            progress.update(task, completed=True)

        # 9. Routing graph
        task = progress.add_task("Building routing graph...", total=None)
        routing_graph = build_routing_graph(street_network, spec, seed_state)
        progress.update(task, completed=True)

    # 10. Schools (NEW - EXTENDING.md Section 2.1)
    task = progress.add_task("Generating schools...", total=None)
    school_zones = zones.get("fire", gpd.GeoDataFrame())
    schools = generate_schools(spec, school_zones, street_network.combined, seed_state)
    progress.update(task, completed=True)

    # Collect all layers
    layers = {
        "RoadCenterLine": street_network.combined,
        "SiteStructureAddressPoint": address_points,
        "PsapPolygon": boundaries.psap,
        "FirePolygon": boundaries.fire,
        "PolicePolygon": boundaries.police,
        "EmsPolygon": boundaries.ems,
        "ProvisioningPolygon": boundaries.provisioning,
        "SchoolPolygon": schools,
        "FireStationPoint": stations.get("fire"),
        "PoliceStationPoint": stations.get("police"),
        "EmsStationPoint": stations.get("ems"),
        "HospitalPoint": stations.get("hospital"),
        "FireZonePolygon": zones.get("fire"),
        "PoliceZonePolygon": zones.get("police"),
        "EmsZonePolygon": zones.get("ems"),
        "FireRunCard": run_cards.get("fire"),
        "PoliceRunCard": run_cards.get("police"),
        "EmsRunCard": run_cards.get("ems"),
        # Authoring layers (buildings-3d command / DEM & ESDA workflows)
        "Parcel": parcels,
        "BuildingFootprint": buildings_2d,
        **({"Building3D": buildings} if use_3d else {}),
        **h3_layers,
        # Engineering layers
        "FireHydrantPoint": hydrants,
        "TrafficSignalPoint": signals,
        "DrivewayPolygon": driveways,
        "ContourLine": contours,
    }

    # Filter out None/empty layers
    layers = {k: v for k, v in layers.items() if v is not None and len(v) > 0}

    # Population estimate (documented assumptions; lands in metadata layer)
    population_estimate = None
    metadata_extra: dict[str, str] = {}
    try:
        from .demographics import estimate_population

        population_estimate = estimate_population(
            buildings_2d,
            household_size=household_size,
            vacancy_rate=vacancy_rate,
            sqm_per_person=sqm_per_person,
            schools=schools
            if "SchoolPolygon" in layers or (schools is not None and len(schools) > 0)
            else None,
        )
        metadata_extra = population_estimate.to_metadata()
        # Record the full assumption set as JSON so the number is auditable
        metadata_extra["population_assumptions"] = json.dumps(
            population_estimate.assumptions, default=str
        )
        if target_population:
            metadata_extra["population_target"] = str(int(target_population))
            metadata_extra["population_tolerance"] = str(pop_tolerance)
            metadata_extra["extent_scale_factor"] = str(round(extent_scale_factor, 4))
            if dry_run_population is not None:
                metadata_extra["population_dry_run_estimate"] = str(round(dry_run_population))
            if calibration_info is not None:
                metadata_extra["population_target_met"] = str(
                    bool(calibration_info["target_met"])
                ).lower()
                metadata_extra["population_calibration_actions"] = json.dumps(
                    calibration_info["actions"], default=str
                )
    except (ValueError, TypeError) as exc:
        console.print(f"[yellow]Population estimate skipped: {exc}[/yellow]")

    # Validation
    if validate:
        console.print("\n[bold]Running validation...[/bold]")
        topo_report = validate_all_topology(layers, spec)
        schema_report = validate_schema_compliance(layers, spec)

        if topo_report.error_count > 0 or schema_report.error_count > 0:
            console.print(
                f"[red]Validation FAILED: {topo_report.error_count} topology errors, "
                f"{schema_report.error_count} schema errors[/red]"
            )
        else:
            console.print("[green]Validation PASSED[/green]")

    # Export GeoPackage
    console.print(f"\n[bold]Exporting to GeoPackage: {output}[/bold]")
    export_geopackage(layers, spec, seed_state, output, metadata_extra=metadata_extra)
    console.print("[green]GeoPackage export complete![/green]")

    # Export pgRouting SQL
    if pgrouting:
        console.print(f"[bold]Exporting pgRouting SQL: {pgrouting}[/bold]")
        export_pgrouting_sql(routing_graph, spec, pgrouting)
        console.print("[green]pgRouting export complete![/green]")

    # Export CityJSON (3D city model)
    if export_cityjson:
        console.print(f"[bold]Exporting CityJSON: {export_cityjson}[/bold]")
        # Prepare layers for CityJSON export
        cityjson_layers = {}
        for key in ["buildings_3d", "streets", "parcels", "terrain", "addresses"]:
            if key in layers and len(layers[key]) > 0:
                cityjson_layers[key] = layers[key]
        export_cityjson(cityjson_layers, spec, seed_state, export_cityjson)
        console.print("[green]CityJSON export complete![/green]")

    # Export routing graph as pickle for fast service startup
    if export_graph:
        console.print(f"[bold]Exporting routing graph: {export_graph}[/bold]")
        export_graph.parent.mkdir(parents=True, exist_ok=True)
        with open(export_graph, "wb") as f:
            pickle.dump(
                {
                    "graph": routing_graph,
                    "stations": {
                        "fire": layers.get("FireStationPoint", gpd.GeoDataFrame()),
                        "police": layers.get("PoliceStationPoint", gpd.GeoDataFrame()),
                        "ems": layers.get("EmsStationPoint", gpd.GeoDataFrame()),
                        "hospital": layers.get("HospitalPoint", gpd.GeoDataFrame()),
                    },
                    "crs": str(layers["RoadCenterLine"].crs)
                    if "RoadCenterLine" in layers
                    else None,
                },
                f,
            )
        console.print("[green]Routing graph export complete![/green]")

    # Load to PostGIS
    if postgis:
        console.print("[bold]Loading to PostGIS...[/bold]")
        counts = load_to_postgis(layers, spec, postgis)
        console.print(f"[green]Loaded {sum(counts.values())} features to PostGIS[/green]")

        if qc:
            console.print("[bold]Running NENA QC checks...[/bold]")
            qc_results = run_qc_checks(postgis)
            report = generate_qc_report(qc_results)
            console.print(report)

    # Summary
    table = Table(title="Generation Summary")
    table.add_column("Layer", style="cyan")
    table.add_column("Features", justify="right", style="green")

    for name, gdf in layers.items():
        table.add_row(name, str(len(gdf)))

    console.print(table)
    if population_estimate is not None:
        est = population_estimate
        console.print(
            f"[bold]Estimated population:[/bold] {est.population:,.0f} "
            f"(range {est.population_low:,.0f}–{est.population_high:,.0f}; "
            f"{est.residential_units:,.0f} residential units "
            f"× {est.household_size} persons/household, "
            f"vacancy {est.vacancy_rate:.0%} — recorded in metadata layer)"
        )
        if est.daytime_population is not None:
            console.print(f"Estimated daytime population: {est.daytime_population:,.0f}")
    console.print(f"\nMaster seed: {seed_state.master_seed}")
    console.print(f"Output: {output}")


@app.command()
def validate(
    input: Path = typer.Argument(..., help="GeoPackage file to validate"),
    postgis: str | None = typer.Option(None, "--postgis", help="PostGIS connection for QC checks"),
    config: Path | None = typer.Option(None, "--config", help="Town spec for reference"),
    esda: bool = typer.Option(False, "--esda", help="Run ESDA morphology checks (Moran's I)"),
    esda_layer: str = typer.Option("RoadCenterLine", "--esda-layer", help="Layer for ESDA checks"),
    esda_variable: str = typer.Option(
        "length",
        "--esda-variable",
        help="Numeric variable for Moran's I ('length' = geometry length; or a column name)",
    ),
    raster_check: bool = typer.Option(
        False,
        "--raster-check",
        help="Check DEM/terrain consistency (needs --dem or terrain.dem_path in --config)",
    ),
    dem: Path | None = typer.Option(None, "--dem", help="DEM GeoTIFF for --raster-check"),
):
    """Validate a GeoPackage file."""
    console.print(f"[bold]Validating {input}...[/bold]")

    # Read all layers
    layers = {}
    import pyogrio

    # list_layers() returns (name, geometry_type) rows
    for layer_row in pyogrio.list_layers(input):
        layer_name = layer_row[0]
        if layer_name != "metadata":
            layers[layer_name] = gpd.read_file(input, layer=layer_name)

    # Load spec if provided
    spec = load_town_spec(config) if config else None

    # Topology validation
    if spec:
        topo_report = validate_all_topology(layers, spec)
        schema_report = validate_schema_compliance(layers, spec)

        console.print(
            f"Topology: {topo_report.error_count} errors, {topo_report.warning_count} warnings"
        )
        console.print(
            f"Schema: {schema_report.error_count} errors, {schema_report.warning_count} warnings"
        )

    # QC checks
    if postgis:
        qc_results = run_qc_checks(postgis)
        report = generate_qc_report(qc_results)
        console.print(report)

    # ESDA morphology checks (global Moran's I via libpysal/esda)
    if esda:
        console.print(
            f"[bold]ESDA morphology: global Moran's I on {esda_layer} / {esda_variable}...[/bold]"
        )
        if esda_layer not in layers or len(layers[esda_layer]) == 0:
            console.print(f"[yellow]Layer {esda_layer} missing or empty — skipping ESDA.[/yellow]")
        else:
            from .validation.morphology import validate_morphology

            gdf = layers[esda_layer].copy()
            variable = esda_variable
            if variable == "length":
                gdf["_esda_length"] = gdf.geometry.length
                variable = "_esda_length"
            elif variable not in gdf.columns:
                console.print(
                    f"[red]Variable '{variable}' not in layer {esda_layer} "
                    f"(columns: {list(gdf.columns)}). Skipping ESDA.[/red]"
                )
                variable = None
            if variable:
                try:
                    result = validate_morphology(gdf, variable=variable)
                    console.print(
                        f"Moran's I = {result['I']:.4f} "
                        f"(expected {result['expected_I']:.4f}, "
                        f"z = {result['z_score']:.2f}, p = {result['p_value']:.4f}) "
                        f"on {len(gdf)} features"
                    )
                except Exception as exc:  # noqa: BLE001 - report, don't crash validation
                    console.print(f"[yellow]ESDA failed: {exc}[/yellow]")

    # Raster/DEM consistency checks
    if raster_check:
        console.print("[bold]Raster check: DEM terrain consistency...[/bold]")
        dem_path = dem or (getattr(spec.terrain, "dem_path", None) if spec else None)
        if not dem_path:
            console.print(
                "[yellow]No DEM supplied (--dem) and no terrain.dem_path in --config; "
                "skipping raster check.[/yellow]"
            )

        else:
            from .terrain import TerrainModel

            try:
                terrain = TerrainModel(dem_path, target_crs=spec.crs.projected if spec else None)
                slope_da, aspect_da = terrain.slope_aspect()
                import numpy as _np

                console.print(
                    f"DEM {dem_path}: CRS {terrain.crs}, bounds {terrain.bounds}, "
                    f"slope mean {_np.nanmean(slope_da.values):.2f}° / "
                    f"max {_np.nanmax(slope_da.values):.2f}°"
                )

                # Flow accumulation & streams
                flow_acc = terrain.flow_accumulation()
                n_stream_cells = int(
                    (flow_acc.values >= getattr(spec.terrain, "flow_accum_threshold", 1000)).sum()
                )
                console.print(
                    f"Flow accumulation: max {_np.nanmax(flow_acc.values):.0f} cells, "
                    f"stream cells (>= {getattr(spec.terrain, 'flow_accum_threshold', 1000)}): "
                    f"{n_stream_cells}"
                )

                # Ridges/valleys
                ridges, valleys = terrain.detect_ridges_valleys()
                console.print(
                    f"Terrain features: ridges {int(ridges.values.sum())} cells, "
                    f"valleys {int(valleys.values.sum())} cells"
                )

                rcl = layers.get("RoadCenterLine")
                if rcl is not None and "exceeds_max_grade" in rcl.columns:
                    n_over = int(rcl["exceeds_max_grade"].sum())
                    console.print(
                        f"RoadCenterLine segments exceeding max grade: {n_over}/{len(rcl)}"
                    )
                else:
                    console.print(
                        "No exceeds_max_grade column on RoadCenterLine "
                        "(regenerate with --dem to flag street grades)."
                    )

                parcels = layers.get("Parcel")
                if parcels is not None and "overall_suitability" in parcels.columns:
                    avg_suit = float(parcels["overall_suitability"].mean())
                    console.print(f"Parcel terrain suitability: mean {avg_suit:.2f} (0-1 scale)")
                else:
                    console.print(
                        "No overall_suitability on Parcel "
                        "(regenerate with --dem for terrain-informed zoning)."
                    )

            except Exception as exc:  # noqa: BLE001 - report, don't crash validation
                console.print(f"[red]Raster check failed: {exc}[/red]")


@app.command()
def population(
    input: Path = typer.Argument(..., help="GeoPackage file with BuildingFootprint layer"),
    household_size: float = typer.Option(
        2.5, "--household-size", help="Assumed persons per occupied dwelling unit"
    ),
    vacancy_rate: float = typer.Option(
        0.08, "--vacancy-rate", help="Assumed fraction of dwelling units unoccupied, 0-1"
    ),
    sqm_per_person: float = typer.Option(
        40.0,
        "--sqm-per-person",
        help="Assumed residential m2 per person for the floor-area cross-check",
    ),
    layer: str = typer.Option(
        "BuildingFootprint",
        "--layer",
        help="Building layer to estimate from (falls back to Building3D)",
    ),
    as_json: bool = typer.Option(False, "--json", help="Print the estimate as JSON"),
):
    """Estimate population for an existing town from its buildings.

    SynthGIS generates buildings, not people: this derives a documented
    estimate from building_type/floors units (× (1-vacancy) × household
    size), cross-checked against residential floor area. The result
    carries its assumptions — always report them with the number.
    """
    from .demographics import estimate_population

    if not input.exists():
        raise typer.BadParameter(f"GeoPackage not found: {input}")

    import pyogrio

    layer_names = [row[0] for row in pyogrio.list_layers(input)]
    use_layer = layer
    if use_layer not in layer_names:
        if "Building3D" in layer_names:
            use_layer = "Building3D"
        else:
            raise typer.BadParameter(
                f"No '{layer}' (or Building3D) layer in {input}; layers: {layer_names}"
            )
    buildings = gpd.read_file(input, layer=use_layer)
    schools = None
    if "SchoolPolygon" in layer_names:
        try:
            schools = gpd.read_file(input, layer="SchoolPolygon")
        except Exception:  # noqa: BLE001 - students are a daytime bonus, not required
            schools = None

    try:
        estimate = estimate_population(
            buildings,
            household_size=household_size,
            vacancy_rate=vacancy_rate,
            sqm_per_person=sqm_per_person,
            schools=schools,
        )
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc

    if as_json:
        typer.echo(json.dumps(estimate.to_dict(), indent=2, default=str))
        return

    table = Table(title=f"Population estimate — {input} ({use_layer})")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", justify="right", style="green")
    d = estimate.to_dict()
    table.add_row("Residential buildings", f"{d['residential_buildings']:,}")
    table.add_row("Residential units (nominal)", f"{estimate.residential_units:,.0f}")
    for bt, units in sorted(d["units_by_type"].items(), key=lambda kv: -kv[1]):
        table.add_row(f"  units: {bt}", f"{units:,.0f}")
    table.add_row("Household size (assumed)", str(household_size))
    table.add_row("Vacancy rate (assumed)", f"{vacancy_rate:.0%}")
    table.add_row("Population (units method)", f"{estimate.population:,.0f}")
    table.add_row("Population (floor-area method)", f"{estimate.population_floor_area:,.0f}")
    table.add_row(
        "Population range (envelope)",
        f"{estimate.population_low:,.0f} – {estimate.population_high:,.0f}",
    )
    if estimate.daytime_population is not None:
        table.add_row("Daytime population", f"{estimate.daytime_population:,.0f}")
    console.print(table)
    console.print(
        "[dim]Assumptions are caller-supplied defaults — report household "
        "size and vacancy alongside any population figure.[/dim]"
    )


@app.command()
def nena_report(
    schema: Path = typer.Option(..., "--schema", help="NENA flatfile schema YAML"),
    output: Path = typer.Option(..., "--output", "-o", help="Output Excel (.xlsx) report"),
):
    """Generate a NENA schema report (Excel workbook) from a schema YAML.

    Reads a flatfile schema (``layers: {Layer: {table_name, geometry_type,
    fields: [{name, type, length, required, domain, description}]}}``,
    e.g. ``config/nena_schema_v3.yaml``) and writes a workbook with a
    Summary sheet (layer/field counts) plus one sheet per layer.
    """
    import yaml

    try:
        from openpyxl import Workbook
    except ImportError as exc:  # pragma: no cover - exercised only without dev extra
        raise typer.Exit(code=1) from exc

    if not schema.exists():
        raise typer.BadParameter(f"Schema file not found: {schema}")

    with open(schema) as f:
        schema_data = yaml.safe_load(f) or {}
    layers_schema = schema_data.get("layers", {}) or {}

    wb = Workbook()
    ws_summary = wb.active
    ws_summary.title = "Summary"
    ws_summary.append(["Layer", "Table", "Geometry type", "Field count", "Required fields"])
    total_fields = 0
    for layer_name, layer_def in layers_schema.items():
        layer_def = layer_def or {}
        fields = layer_def.get("fields", []) or []
        total_fields += len(fields)
        n_required = sum(1 for fld in fields if fld.get("required"))
        ws_summary.append(
            [
                layer_name,
                layer_def.get("table_name", ""),
                layer_def.get("geometry_type", ""),
                len(fields),
                n_required,
            ]
        )
        ws = wb.create_sheet(title=str(layer_name)[:31])
        ws.append(["Field", "Type", "Length", "Required", "Domain", "Description"])
        for fld in fields:
            domain = fld.get("domain")
            ws.append(
                [
                    fld.get("name", ""),
                    fld.get("type", ""),
                    fld.get("length", ""),
                    bool(fld.get("required", False)),
                    ", ".join(str(d) for d in domain)
                    if isinstance(domain, list)
                    else (domain or ""),
                    fld.get("description", ""),
                ]
            )
    ws_summary.append([])
    ws_summary.append(["Total layers", len(layers_schema)])
    ws_summary.append(["Total fields", total_fields])
    ws_summary.append(["Source schema", str(schema)])

    output.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output)
    console.print(
        f"[green]NENA schema report written: {output} "
        f"({len(layers_schema)} layers, {total_fields} fields)[/green]"
    )


@app.command()
def version():
    """Show version information."""
    from . import __version__

    console.print(f"SynthGIS v{__version__}")


@app.command()
def serve_routing(
    gpkg: Path = typer.Argument(..., help="GeoPackage file with street network"),
    host: str = typer.Option("0.0.0.0", "--host", help="Host to bind to"),
    port: int = typer.Option(8000, "--port", "-p", help="Port to bind to"),
    graph_pickle: Path | None = typer.Option(
        None, "--graph-pickle", help="Pre-exported routing graph pickle"
    ),
):
    """Start the FastAPI routing service."""
    import uvicorn

    from .services.routing_api import app as routing_app
    from .services.routing_api import routing_service

    console.print(f"[bold]Loading routing data from {gpkg}...[/bold]")

    if graph_pickle and graph_pickle.exists():
        routing_service.load_from_pickle(graph_pickle)
        console.print(
            f"[green]Loaded graph from pickle: {len(routing_service.graph)} nodes[/green]"
        )
    else:
        routing_service.load_from_geopackage(gpkg)
        console.print(
            f"[green]Built graph from GeoPackage: {len(routing_service.graph)} nodes[/green]"
        )

    console.print(f"[bold]Starting routing service on {host}:{port}[/bold]")
    uvicorn.run(routing_app, host=host, port=port)


@app.command()
def serve_lost(
    gpkg: Path = typer.Argument(..., help="GeoPackage file with service boundaries"),
    host: str = typer.Option("0.0.0.0", "--host", help="Host to bind to"),
    port: int = typer.Option(8001, "--port", "-p", help="Port to bind to"),
):
    """Start the LoST (Location-to-Service Translation) service."""
    import uvicorn

    from .services import create_lost_app

    # LoSTService swallows per-layer read errors, so without this guard a
    # missing file would start an empty service and block forever.
    if not gpkg.exists():
        raise typer.BadParameter(f"GeoPackage not found: {gpkg}")

    console.print(f"[bold]Loading LoST boundaries from {gpkg}...[/bold]")
    app = create_lost_app(gpkg)
    console.print(f"[bold]Starting LoST service on {host}:{port}[/bold]")
    uvicorn.run(app, host=host, port=port)


@app.command()
def export_graph(
    gpkg: Path = typer.Argument(..., help="Input GeoPackage"),
    output: Path = typer.Option(..., "--output", "-o", help="Output pickle file"),
):
    """Export routing graph from GeoPackage as pickle for fast service startup."""
    from .services.routing_api import RoutingService

    console.print(f"[bold]Building routing graph from {gpkg}...[/bold]")
    service = RoutingService()
    service.load_from_geopackage(gpkg)
    service.save_pickle(output)
    console.print(
        f"[green]Saved graph to {output} "
        f"({len(service.graph)} nodes, {service.graph.number_of_edges()} edges)[/green]"
    )


@app.command()
def buildings_3d(
    input: Path = typer.Argument(..., help="Input GeoPackage with 2D buildings"),
    output: Path = typer.Option(..., "--output", "-o", help="Output GeoPackage with 3D buildings"),
    dem: Path | None = typer.Option(None, "--dem", help="DEM raster for ground elevation"),
    config: Path | None = typer.Option(
        None,
        "--config",
        "-c",
        help=(
            "Town spec YAML (default: config/town_spec.yaml if present, "
            "else built from the GeoPackage metadata)"
        ),
    ),
    seed: int | None = typer.Option(
        None,
        "--seed",
        help="Override master seed (default: master_seed from the metadata layer, else spec seed)",
    ),
):
    """Convert 2D buildings to 3D (Z-enabled) in a GeoPackage.

    Reads ``BuildingFootprint`` (+ ``Parcel`` when present) from the input
    GeoPackage — both are exported by ``generate``. Zone/roof/floor-height
    choices come from the spec (``--config``, or the repo default spec).
    """
    from .buildings import add_ground_elevation_to_parcels, generate_buildings_3d

    if not input.exists():
        raise typer.BadParameter(f"GeoPackage not found: {input}")

    console.print(f"[bold]Loading buildings from {input}...[/bold]")
    buildings = gpd.read_file(input, layer="BuildingFootprint")
    try:
        parcels = gpd.read_file(input, layer="Parcel")
    except Exception:  # noqa: BLE001 - Parcel layer is optional for 3D extrusion
        parcels = gpd.GeoDataFrame()

    # Spec: --config > repo default > minimal spec from metadata layer
    from .config import load_town_spec
    from .seeding import SeedState

    metadata: dict[str, str] = {}
    try:
        meta_gdf = gpd.read_file(input, layer="metadata")
        if {"key", "value"}.issubset(meta_gdf.columns):
            metadata = {
                str(k): str(v) for k, v in zip(meta_gdf["key"], meta_gdf["value"], strict=False)
            }
    except Exception:  # noqa: BLE001 - metadata is helpful, not required
        pass

    if config is not None:
        spec = load_town_spec(config)
    elif Path("config/town_spec.yaml").exists():
        spec = load_town_spec("config/town_spec.yaml")
    else:
        # Minimal valid spec (extent/street_hierarchy/zoning are required
        # fields); default zoning/roofs are enough for 3D extrusion, and
        # metadata extent/CRS override the placeholders when present.
        import json as _json

        extent = {"minx": 0, "maxx": 1000, "miny": 0, "maxy": 1000}
        if metadata.get("extent"):
            with contextlib.suppress(Exception):  # noqa: BLE001
                extent = _json.loads(metadata["extent"])
        _lvl = {"road_class": "LO", "speed_mph": 25}
        spec = TownSpec.model_validate(
            {
                "extent": extent,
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
                "crs": {
                    "projected": metadata.get("crs_projected", "EPSG:3857"),
                    "geographic": metadata.get("crs_geographic", "EPSG:4326"),
                },
                "metadata": {"name": metadata.get("town_name", "Synthetic Town")},
            }
        )

    # Seed: --seed > metadata master_seed > spec seed > 42
    resolved_seed = seed
    if resolved_seed is None and metadata.get("master_seed"):
        try:
            resolved_seed = int(float(metadata["master_seed"]))
        except ValueError:
            resolved_seed = None
    if resolved_seed is None:
        resolved_seed = spec.seed or 42
    seed_state = SeedState.from_master(resolved_seed)

    if dem:
        console.print("[bold]Adding ground elevation from DEM...[/bold]")
        if len(parcels) > 0:
            parcels = add_ground_elevation_to_parcels(parcels, dem)
            # Carry parcel elevation onto buildings (generate_buildings_3d
            # reads ground_elevation per building)
            if (
                "ground_elevation" in parcels.columns
                and "parcel_id" in buildings.columns
                and "parcel_id" in parcels.columns
            ):
                elev = dict(zip(parcels["parcel_id"], parcels["ground_elevation"], strict=False))
                buildings = buildings.copy()
                buildings["ground_elevation"] = buildings["parcel_id"].map(elev).fillna(0.0)
        else:
            console.print("[yellow]No Parcel layer — DEM elevation not applied.[/yellow]")

    console.print(f"[bold]Generating 3D buildings (seed={resolved_seed})...[/bold]")
    buildings_3d = generate_buildings_3d(buildings, spec, seed_state)

    # Export
    import pyogrio

    pyogrio.write_dataframe(buildings_3d, output, layer="Building3D", driver="GPKG")
    console.print(f"[green]3D buildings written to {output}[/green]")


# ─── Version Management ────────────────────────────────────────────

version_app = typer.Typer(help="Version management for synthetic towns")
app.add_typer(version_app, name="version")


@version_app.command("init")
def version_init(
    town_dir: Path = typer.Argument(
        ..., help="Town directory (contains .gpkg or .synthgis_version)"
    ),
    version: str = typer.Option("1.0.0", "--version", "-v", help="Initial version"),
    base: str | None = typer.Option(None, "--base", help="Base version for branching"),
):
    """Initialize version tracking for a town."""
    manager = VersionManager(town_dir)
    version_obj = manager.init(version, base)
    console.print(f"[green]Initialized version tracking for {town_dir}[/green]")
    console.print(f"  Version: {version_obj.version}")
    if version_obj.base_version:
        console.print(f"  Base: {version_obj.base_version}")


@version_app.command("show")
def version_show(
    town_dir: Path = typer.Argument(
        ..., help="Town directory (contains .gpkg or .synthgis_version)"
    ),
):
    """Show current version info."""
    manager = VersionManager(town_dir)
    version_obj = manager.load()
    if not version_obj:
        console.print("[red]No version tracking initialized.[/red]")
        raise typer.Exit(1) from None

    console.print(f"[bold]Version:[/bold] {version_obj.version}")
    console.print(f"  Base: {version_obj.base_version or 'none'}")
    console.print(f"  Tags: {version_obj.tags or 'none'}")
    console.print(f"  Changelog entries: {len(version_obj.changelog)}")
    if version_obj.changelog:
        console.print("  Recent changes:")
        for entry in version_obj.changelog[-5:]:
            console.print(
                f"  - [{entry.change_type.value}] {entry.description} ({entry.timestamp})"
            )


@version_app.command("bump")
def version_bump(
    town_dir: Path = typer.Argument(..., help="Town directory"),
    change_type: str = typer.Option(
        "patch", "--type", "-t", help="Change type: major, minor, patch, metadata"
    ),
):
    """Bump version (major/minor/patch/metadata)."""
    manager = VersionManager(town_dir)
    version_obj = manager.load()
    if not version_obj:
        console.print(
            "[red]No version tracking initialized. Run 'synthgis version init' first.[/red]"
        )
        raise typer.Exit(1) from None

    try:
        ct = ChangeType(change_type)
    except ValueError:
        console.print(
            f"[red]Invalid change type: {change_type}. Use: major, minor, patch, metadata[/red]"
        )
        raise typer.Exit(1) from None

    new_version = manager.bump_version(ct)
    console.print(f"[green]Bumped version: {version_obj.version} -> {new_version.version}[/green]")


@version_app.command("changelog")
def version_changelog(
    town_dir: Path = typer.Argument(..., help="Town directory"),
    limit: int = typer.Option(20, "--limit", "-n", help="Number of entries to show"),
    since: str | None = typer.Option(None, "--since", help="Show changes since version"),
):
    """Show changelog."""
    manager = VersionManager(town_dir)
    version_obj = manager.load()
    if not version_obj:
        console.print("[red]No version tracking initialized.[/red]")
        raise typer.Exit(1) from None

    entries = version_obj.changelog
    if since:
        from packaging.version import parse as parse_version

        target = parse_version(since)
        entries = [e for e in entries if parse_version(e.version) > target]

    entries = entries[-limit:]

    table = Table(title=f"Changelog (v{version_obj.version})")
    table.add_column("Version", style="cyan")
    table.add_column("Type", style="magenta")
    table.add_column("Category", style="yellow")
    table.add_column("Description")
    table.add_column("Date", style="dim")

    for entry in entries:
        table.add_row(
            entry.version,
            entry.change_type.value,
            entry.category.value,
            entry.description,
            entry.timestamp[:19],
        )
    console.print(table)


@version_app.command("add")
def version_add(
    town_dir: Path = typer.Argument(..., help="Town directory"),
    description: str = typer.Argument(..., help="Change description"),
    change_type: str = typer.Option(
        "patch", "--type", "-t", help="Change type: major, minor, patch, metadata"
    ),
    category: str = typer.Option(
        "data", "--category", "-c", help="Category: schema, data, config, metadata, crs, extent"
    ),
    layer: str | None = typer.Option(None, "--layer", help="Affected layer"),
    delta: int = typer.Option(0, "--delta", help="Feature count delta"),
    details: str | None = typer.Option(None, "--details", help="Additional details as JSON"),
):
    """Add a changelog entry."""
    manager = VersionManager(town_dir)
    version_obj = manager.load()
    if not version_obj:
        console.print("[red]No version tracking initialized.[/red]")
        raise typer.Exit(1) from None

    try:
        ct = ChangeType(change_type)
        cat = ChangeCategory(category)
    except ValueError as e:
        console.print(f"[red]Invalid type/category: {e}[/red]")
        raise typer.Exit(1) from None

    details_dict = {}
    if details:
        import json

        try:
            details_dict = json.loads(details)
        except json.JSONDecodeError:
            console.print("[red]Invalid JSON for --details[/red]")
            raise typer.Exit(1) from None

    entry = ChangeEntry(
        version=version_obj.version,
        change_type=ct,
        category=cat,
        description=description,
        details=details_dict,
        layer_affected=layer,
        feature_count_delta=delta,
    )

    manager.add_change(entry)
    console.print(f"[green]Added changelog entry:[/green] {entry.description}")


@version_app.command("tag")
def version_tag(
    town_dir: Path = typer.Argument(..., help="Town directory"),
    tag_name: str = typer.Argument(..., help="Tag name (e.g., 'v1.0-release')"),
):
    """Tag current version."""
    manager = VersionManager(town_dir)
    version_obj = manager.load()
    if not version_obj:
        console.print("[red]No version tracking initialized.[/red]")
        raise typer.Exit(1) from None

    manager.tag_version(tag_name)
    console.print(f"[green]Tagged v{version_obj.version} as '{tag_name}'[/green]")


@version_app.command("diff")
def version_diff(
    town_dir: Path = typer.Argument(..., help="Town directory"),
    from_version: str = typer.Argument(..., help="From version"),
    to_version: str | None = typer.Argument(None, help="To version (default: current)"),
):
    """Show differences between versions."""
    manager = VersionManager(town_dir)
    version_obj = manager.load()
    if not version_obj:
        console.print("[red]No version tracking initialized.[/red]")
        raise typer.Exit(1) from None

    to_ver = to_version or version_obj.version

    changes = version_obj.get_changes_since(from_version)
    if to_version:
        from packaging.version import parse as parse_version

        target = parse_version(to_ver)
        changes = [e for e in changes if parse_version(e.version) <= target]

    if not changes:
        console.print(f"No changes between {from_version} and {to_ver}")
        return

    table = Table(title=f"Changes: {from_version} -> {to_ver}")
    table.add_column("Version", style="cyan")
    table.add_column("Type", style="magenta")
    table.add_column("Category", style="yellow")
    table.add_column("Description")
    table.add_column("Layer", style="green")
    table.add_column("Date", style="dim")

    for entry in changes:
        table.add_row(
            entry.version,
            entry.change_type.value,
            entry.category.value,
            entry.description,
            entry.layer_affected or "",
            entry.timestamp[:19],
        )
    console.print(table)


@version_app.command("export")
def version_export(
    town_dir: Path = typer.Argument(..., help="Town directory"),
    output: Path = typer.Option(..., "--output", "-o", help="Output JSON file"),
):
    """Export version data as JSON."""
    manager = VersionManager(town_dir)
    version_obj = manager.load()
    if not version_obj:
        console.print("[red]No version tracking initialized.[/red]")
        raise typer.Exit(1) from None

    output.write_text(json.dumps(version_obj.to_dict(), indent=2))
    console.print(f"[green]Exported version data to {output}[/green]")


@version_app.command("import")
def version_import(
    town_dir: Path = typer.Argument(..., help="Town directory"),
    input: Path = typer.Argument(..., help="Input JSON file"),
):
    """Import version data from JSON."""
    manager = VersionManager(town_dir)
    data = json.loads(input.read_text())
    version_obj = TownVersion.from_dict(data)
    manager.version = version_obj
    manager.save()
    console.print(f"[green]Imported version {version_obj.version}[/green]")
    console.print(f"  Base: {version_obj.base_version or 'none'}")
    console.print(f"  Tags: {version_obj.tags or 'none'}")
    console.print(f"  Changelog entries: {len(version_obj.changelog)}")


# ─── Expansion ────────────────────────────────────────────────────

expand_app = typer.Typer(help="Incremental town expansion")
app.add_typer(expand_app, name="expand")


def _parse_density_gradient(
    _ctx: typer.Context, _param: typer.CallbackParam, value: str | DensityGradient
) -> DensityGradient:
    """Parse density gradient from string: center:edge:decay_type:decay_rate"""
    if isinstance(value, DensityGradient):
        return value
    if not value:
        return DensityGradient()
    parts = value.split(":")
    if len(parts) >= 4:
        return DensityGradient(
            center_density=float(parts[0]),
            edge_density=float(parts[1]),
            decay_type=parts[2],
            decay_rate=float(parts[3]),
        )
    return DensityGradient()


def _parse_triggers(
    _ctx: typer.Context, _param: typer.CallbackParam, value: str | GrowthTriggers
) -> GrowthTriggers:
    """Parse growth triggers from string: pop:density:time:ratio"""
    if isinstance(value, GrowthTriggers):
        return value
    if not value:
        return GrowthTriggers()
    parts = value.split(":")
    kwargs = {}
    if len(parts) >= 1 and parts[0]:
        kwargs["population_threshold"] = int(parts[0])
    if len(parts) >= 2 and parts[1]:
        kwargs["density_threshold"] = float(parts[1])
    if len(parts) >= 3 and parts[2]:
        kwargs["time_interval_years"] = int(parts[2])
    if len(parts) >= 4 and parts[3]:
        kwargs["demand_surplus_ratio"] = float(parts[3])
    return GrowthTriggers(**kwargs)


def _parse_overrides(_ctx: typer.Context, _param: typer.CallbackParam, value: str) -> dict:
    """Parse JSON overrides."""
    if not value:
        return {}
    return json.loads(value)


@expand_app.command("preview")
def expand_preview(
    town_gpkg: Path = typer.Argument(..., help="Input town GeoPackage"),
    mode: ExpansionMode = typer.Option(ExpansionMode.RADIAL, "--mode", "-m", help="Expansion mode"),
    profile: ExpansionProfileEnum = typer.Option(
        ExpansionProfileEnum.SUBURBAN, "--profile", "-p", help="Expansion profile"
    ),
    area: float = typer.Option(50.0, "--area", "-a", help="Expansion area in hectares"),
    direction: float | None = typer.Option(
        None, "--direction", "-d", help="Direction in degrees (corridor/satellite)"
    ),
    distance: float = typer.Option(2000.0, "--distance", help="Satellite distance (meters)"),
    width: float = typer.Option(500.0, "--width", help="Corridor width (meters)"),
    density: str = typer.Option(
        "0.7:0.3:exponential:1.5",
        "--density",
        callback=_parse_density_gradient,
        help="Density gradient: center:edge:decay_type:decay_rate",
    ),
    triggers: str = typer.Option(
        "", "--triggers", callback=_parse_triggers, help="Growth triggers: pop:density:time:ratio"
    ),
    street_overrides: str = typer.Option(
        "", "--street-overrides", callback=_parse_overrides, help="Street hierarchy JSON overrides"
    ),
    zoning_overrides: str = typer.Option(
        "", "--zoning-overrides", callback=_parse_overrides, help="Zoning JSON overrides"
    ),
):
    """Preview expansion without executing."""
    console.print(f"[bold]Previewing expansion for {town_gpkg}[/bold]")

    expander = TownExpander(town_gpkg)
    config = ExpansionConfig(
        mode=mode,
        profile=profile,
        expansion_area_ha=area,
        direction_deg=direction,
        satellite_distance_m=distance,
        corridor_width_m=width,
        density_gradient=density,
        triggers=triggers,
        street_hierarchy_override=street_overrides if street_overrides else None,
        zoning_override=zoning_overrides if zoning_overrides else None,
    )

    preview = expander.preview_expansion(config)

    if "error" in preview:
        console.print(f"[red]Error:[/red] {preview['error']}")
        raise typer.Exit(1) from None

    table = Table(title=f"Expansion Preview: {config.mode.value} ({config.profile.value})")
    table.add_column("Parameter", style="cyan")
    table.add_column("Value", style="green")

    table.add_row("Mode", config.mode.value)
    table.add_row("Profile", config.profile.value)
    table.add_row("Area", f"{config.expansion_area_ha} ha")
    table.add_row(
        "Direction", f"{config.direction_deg}°" if config.direction_deg is not None else "N/A"
    )
    table.add_row(
        "Corridor Width",
        f"{config.corridor_width_m} m" if config.mode == ExpansionMode.CORRIDOR else "N/A",
    )
    table.add_row(
        "Satellite Distance",
        f"{config.satellite_distance_m} m" if config.mode == ExpansionMode.SATELLITE else "N/A",
    )
    table.add_row(
        "Density Gradient",
        f"center={config.density_gradient.center_density}, "
        f"edge={config.density_gradient.edge_density}, "
        f"decay={config.density_gradient.decay_type}:{config.density_gradient.decay_rate}",
    )
    table.add_row("Est. Area", f"{preview['area_ha']:.1f} ha")
    table.add_row("Overlaps Existing", "Yes" if preview["overlaps_existing"] else "No")

    console.print(table)

    est_table = Table(title="Estimated Features")
    est_table.add_column("Feature", style="cyan")
    est_table.add_column("Count", style="green")
    for feat, count in preview["estimated_features"].items():
        est_table.add_row(feat.capitalize(), str(count))
    console.print(est_table)


@expand_app.command("run")
def expand_run(
    town_gpkg: Path = typer.Argument(..., help="Input town GeoPackage"),
    output: Path = typer.Option(..., "--output", "-o", help="Output GeoPackage"),
    mode: ExpansionMode = typer.Option(ExpansionMode.RADIAL, "--mode", "-m", help="Expansion mode"),
    profile: ExpansionProfileEnum = typer.Option(
        ExpansionProfileEnum.SUBURBAN, "--profile", "-p", help="Expansion profile"
    ),
    area: float = typer.Option(50.0, "--area", "-a", help="Expansion area in hectares"),
    direction: float | None = typer.Option(
        None, "--direction", "-d", help="Direction in degrees (corridor/satellite)"
    ),
    distance: float = typer.Option(2000.0, "--distance", help="Satellite distance (meters)"),
    width: float = typer.Option(500.0, "--width", help="Corridor width (meters)"),
    density: str = typer.Option(
        "0.7:0.3:exponential:1.5",
        "--density",
        callback=_parse_density_gradient,
        help="Density gradient: center:edge:decay_type:decay_rate",
    ),
    triggers: str = typer.Option(
        "", "--triggers", callback=_parse_triggers, help="Growth triggers: pop:density:time:ratio"
    ),
    street_overrides: str = typer.Option(
        "", "--street-overrides", callback=_parse_overrides, help="Street hierarchy JSON overrides"
    ),
    zoning_overrides: str = typer.Option(
        "", "--zoning-overrides", callback=_parse_overrides, help="Zoning JSON overrides"
    ),
    version_type: str = typer.Option(
        "minor", "--version-type", help="Version change type: major, minor, patch, metadata"
    ),
    version_desc: str = typer.Option("", "--version-desc", help="Version description"),
    _seed: int | None = typer.Option(None, "--seed", help="Override master seed"),
    no_version: bool = typer.Option(False, "--no-version", help="Don't create new version"),
    no_connect: bool = typer.Option(
        False, "--no-connect", help="Don't connect to existing network"
    ),
):
    """Execute town expansion."""
    console.print("[bold blue]SynthGIS[/bold blue] - Expanding town...")

    expander = TownExpander(town_gpkg)

    config = ExpansionConfig(
        mode=mode,
        profile=profile,
        expansion_area_ha=area,
        direction_deg=direction,
        satellite_distance_m=distance,
        corridor_width_m=width,
        density_gradient=_parse_density_gradient(None, None, density),
        triggers=_parse_triggers(None, None, triggers) if triggers else GrowthTriggers(),
        street_hierarchy_override=json.loads(street_overrides) if street_overrides else None,
        zoning_override=json.loads(zoning_overrides) if zoning_overrides else None,
        connect_to_existing=not no_connect,
        create_new_version=not no_version,
        version_change_type=version_type,
        version_description=version_desc or f"Expansion: {mode.value} ({area} ha)",
    )

    with console.status(f"[bold]Running {mode.value} expansion...[/bold]"):
        result = expander.expand(config)

    if not result.success:
        console.print(f"[red]Expansion failed:[/red] {'; '.join(result.warnings)}")
        raise typer.Exit(1) from None

    console.print("[green]Expansion successful![/green]")
    console.print(f"  Area added: {result.area_added_ha:.1f} ha")
    console.print(f"  Features added: {result.features_added}")
    console.print(f"  Connections: {result.connections_made}")
    if result.version:
        console.print(f"  New version: {result.version}")

    # Export updated town
    console.print(f"[bold]Exporting to {output}...[/bold]")
    expander.export_updated_town(output)
    console.print(f"[green]Updated town exported to {output}[/green]")


# ---------------------------------------------------------------------------
# Regional Assembly & Merging CLI
# ---------------------------------------------------------------------------

region_app = typer.Typer(help="Regional assembly and town merging")
app.add_typer(region_app, name="assemble-region")


@region_app.command("preview")
def assemble_region_preview(
    town_gpkgs: list[Path] = typer.Argument(..., help="Town GeoPackage paths (2+)"),
    region_name: str = typer.Option("SynthRegion", "--name", "-n", help="Region name"),
    crs: str = typer.Option("EPSG:3857", "--crs", help="Regional CRS"),
    _connectors: bool = typer.Option(
        True, "--connectors/--no-connectors", help="Generate connector infrastructure"
    ),
    boundaries: bool = typer.Option(
        True, "--boundaries/--no-boundaries", help="Harmonize service boundaries"
    ),
    routing: bool = typer.Option(
        True, "--routing/--no-routing", help="Build regional routing graph"
    ),
):
    """Preview regional assembly without executing."""
    console.print(f"[bold]Previewing regional assembly: {region_name}[/bold]")

    if len(town_gpkgs) < 2:
        console.print(
            "[red]Error:[/red] At least 2 town GeoPackages required for regional assembly"
        )
        raise typer.Exit(1) from None

    spec = RegionSpec(
        name=region_name,
        crs=crs,
        create_regional_psap=boundaries,
        create_mutual_aid_zones=boundaries,
        build_regional_routing=routing,
    )
    assembler = RegionAssembler(spec)

    for gpkg in town_gpkgs:
        assembler.add_town(gpkg)

    # Quick stats preview
    table = Table(title=f"Region Preview: {region_name}")
    table.add_column("Parameter", style="cyan")
    table.add_column("Value", style="green")

    table.add_row("Region Name", region_name)
    table.add_row("Towns", str(len(town_gpkgs)))
    table.add_row("CRS", crs)
    table.add_row("Connectors", "Yes" if _connectors else "No")
    table.add_row("Service Boundaries", "Yes" if boundaries else "No")
    table.add_row("Regional Routing", "Yes" if routing else "No")

    total_area = 0.0
    total_pop = 0
    for gpkg in town_gpkgs:
        try:
            addrs = gpd.read_file(gpkg, layer="SiteStructureAddressPoint")
            total_pop += len(addrs) * 2.5
        except Exception:
            pass
        try:
            roads = gpd.read_file(gpkg, layer="RoadCenterLine")
            if len(roads) > 0:
                bounds = roads.total_bounds
                total_area += (bounds[2] - bounds[0]) * (bounds[3] - bounds[1]) / 1e6
        except Exception:
            pass

    table.add_row("Est. Area (sq km)", f"{total_area:.1f}")
    table.add_row("Est. Population", f"{int(total_pop)}")

    console.print(table)


@region_app.command("run")
def assemble_region_run(
    town_gpkgs: list[Path] = typer.Argument(..., help="Town GeoPackage paths (2+)"),
    output: Path = typer.Option(..., "--output", "-o", help="Output regional GeoPackage"),
    region_name: str = typer.Option("SynthRegion", "--name", "-n", help="Region name"),
    crs: str = typer.Option("EPSG:3857", "--crs", help="Regional CRS"),
    _connectors: bool = typer.Option(
        True, "--connectors/--no-connectors", help="Generate connector infrastructure"
    ),
    boundaries: bool = typer.Option(
        True, "--boundaries/--no-boundaries", help="Harmonize service boundaries"
    ),
    routing: bool = typer.Option(
        True, "--routing/--no-routing", help="Build regional routing graph"
    ),
    seed: int | None = typer.Option(None, "--seed", help="Master seed for reproducible generation"),
):
    """Execute regional assembly and merge towns into a region."""
    console.print(f"[bold blue]SynthGIS[/bold blue] - Assembling region: {region_name}...")

    if len(town_gpkgs) < 2:
        console.print(
            "[red]Error:[/red] At least 2 town GeoPackages required for regional assembly"
        )
        raise typer.Exit(1) from None

    spec = RegionSpec(
        name=region_name,
        crs=crs,
        create_regional_psap=boundaries,
        create_mutual_aid_zones=boundaries,
        build_regional_routing=routing,
    )
    assembler = RegionAssembler(spec, seed=seed)

    for gpkg in town_gpkgs:
        assembler.add_town(gpkg)

    with console.status("[bold]Assembling region...[/bold]"):
        result = assembler.assemble()

    if not result.success:
        console.print(f"[red]Assembly failed:[/red] {'; '.join(result.warnings)}")
        raise typer.Exit(1) from None

    console.print("[green]Region assembled successfully![/green]")
    console.print(f"  Towns: {len(result.towns)}")
    console.print(f"  Area: {result.area_sq_km:.1f} sq km")
    console.print(f"  Est. Population: {result.total_population}")
    console.print(f"  Connectors: {list(result.connectors.keys())}")
    if result.regional_routing_graph is not None:
        console.print(
            f"  Routing Graph: "
            f"{result.regional_routing_graph.number_of_nodes()} nodes, "
            f"{result.regional_routing_graph.number_of_edges()} edges"
        )

    # Export region
    console.print(f"[bold]Exporting to {output}...[/bold]")
    assembler.export_region(output)
    console.print(f"[green]Regional GeoPackage exported to {output}[/green]")


# ---------------------------------------------------------------------------
# M18 - Advanced Growth Simulation CLI
# ---------------------------------------------------------------------------

sim_app = typer.Typer(help="Advanced growth simulation")
app.add_typer(sim_app, name="simulate")


@sim_app.command("ca")
def simulate_ca(
    town_gpkg: Path = typer.Argument(..., help="Input town GeoPackage"),
    output: Path = typer.Option(..., "--output", "-o", help="Output GeoPackage"),
    steps: int = typer.Option(10, "--steps", "-s", help="Number of simulation steps"),
    cell_size: float = typer.Option(100.0, "--cell-size", help="Cell size in meters"),
    growth_prob: float = typer.Option(0.3, "--growth-prob", help="Base growth probability"),
    min_neighbors: int = typer.Option(1, "--min-neighbors", help="Min developed neighbors"),
    max_neighbors: int = typer.Option(8, "--max-neighbors", help="Max developed neighbors"),
    seed: int | None = typer.Option(None, "--seed", help="Master RNG seed"),
    no_export: bool = typer.Option(False, "--no-export", help="Don't export result GeoPackage"),
):
    """Run cellular automata growth simulation."""
    from .expansion import TownExpander
    from .seeding import SeedState

    console.print("[bold blue]SynthGIS[/bold blue] - Running CA growth simulation...")

    expander = TownExpander(town_gpkg)
    seed_state = SeedState.from_master(seed or expander.spec.seed or 42)

    config = CAConfig(
        grid_size_m=cell_size,
        steps=steps,
        growth_probability=growth_prob,
        min_neighbors=min_neighbors,
        max_neighbors=max_neighbors,
    )

    simulator = GrowthSimulator(
        spec=expander.spec,
        seed_state=seed_state,
        config=config,
    )

    result = simulator.simulate_ca(town_extent=expander.town_extent)

    if not result.success:
        console.print(f"[red]Simulation failed:[/red] {'; '.join(result.warnings)}")
        raise typer.Exit(1) from None

    console.print("[green]CA simulation complete![/green]")
    console.print(f"  Steps: {result.steps_completed}")
    console.print(f"  Developed area: {result.developed_area_ha:.1f} ha")
    console.print(f"  Growth history: {len(result.growth_history)} steps")

    if not no_export:
        # Convert grid to GeoDataFrame and export
        cells_gdf = simulator.grid_to_geodataframe(
            result.final_grid,
            expander.town_extent,
            crs=expander.crs,
        )
        layers = {"GrowthCells": cells_gdf}
        layers.update(expander.layers)

        from .export.geopackage import export_geopackage

        export_geopackage(
            layers=layers,
            spec=expander.spec,
            seed_state=seed_state,
            output_path=output,
        )
        console.print(f"[green]Simulation result exported to {output}[/green]")


@sim_app.command("scenario")
def simulate_scenario(
    town_gpkg: Path = typer.Argument(..., help="Input town GeoPackage"),
    name: str = typer.Option("scenario_1", "--name", "-n", help="Scenario name"),
    description: str = typer.Option("", "--description", "-d", help="Scenario description"),
    base_version: str = typer.Option("1.0.0", "--base-version", help="Base version to branch from"),
    mode: str = typer.Option("radial", "--mode", "-m", help="Expansion mode"),
    area: float = typer.Option(0.0, "--area", "-a", help="Expansion area in hectares (0 = none)"),
    profile: str = typer.Option("suburban", "--profile", "-p", help="Expansion profile"),
    sim_steps: int = typer.Option(0, "--sim-steps", help="CA simulation steps (0 = none)"),
    seed: int | None = typer.Option(None, "--seed", help="Master RNG seed"),
):
    """Run a scenario branch (what-if analysis)."""
    from .expansion import ExpansionMode

    console.print(f"[bold blue]SynthGIS[/bold blue] - Running scenario: {name}...")

    try:
        exp_mode = ExpansionMode(mode)
        exp_profile = ExpansionProfile(profile)
    except ValueError as e:
        console.print(f"[red]Error:[/red] {e}")
        raise typer.Exit(1) from None

    config = ScenarioConfig(
        name=name,
        description=description,
        base_version=base_version,
        expansion_mode=exp_mode if area > 0 else None,
        expansion_area_ha=area,
        expansion_profile=exp_profile,
        simulation_steps=sim_steps,
    )

    manager = ScenarioManager(town_gpkg, seed=seed)
    result = manager.fork(config)

    if not result.success:
        console.print(f"[red]Scenario failed:[/red] {'; '.join(result.warnings)}")
        raise typer.Exit(1) from None

    console.print(f"[green]Scenario '{name}' complete![/green]")
    console.print(f"  Version: {result.version}")
    console.print(f"  Area added: {result.area_added_ha:.1f} ha")
    console.print(f"  Features added: {result.features_added}")
    console.print(f"  Growth steps: {len(result.growth_history)}")
    if result.output_gpkg:
        console.print(f"  Output: {result.output_gpkg}")


@sim_app.command("scenarios")
def list_scenarios(
    town_gpkg: Path = typer.Argument(..., help="Input town GeoPackage"),
):
    """List all scenarios for a town."""
    from .scenarios import ScenarioManager

    manager = ScenarioManager(town_gpkg)
    names = manager.list_scenarios()
    if not names:
        console.print("[yellow]No scenarios found.[/yellow]")
        return

    table = Table(title="Scenarios")
    table.add_column("Name", style="cyan")
    table.add_column("Status", style="green")
    for name in names:
        result = manager.scenarios[name]
        status = "✓" if result.success else "✗"
        table.add_row(name, status)
    console.print(table)


@sim_app.command("compare")
def compare_scenarios(
    town_gpkg: Path = typer.Argument(..., help="Input town GeoPackage"),
    names: str = typer.Option("", "--names", help="Comma-separated scenario names (all if empty)"),
):
    """Compare scenario results."""
    from .scenarios import ScenarioManager

    manager = ScenarioManager(town_gpkg)

    name_list = [n.strip() for n in names.split(",") if n.strip()] if names else None
    comparison = manager.compare_scenarios(name_list)

    if not comparison["scenarios"]:
        console.print("[yellow]No scenarios to compare.[/yellow]")
        return

    table = Table(title="Scenario Comparison")
    table.add_column("Scenario", style="cyan")
    table.add_column("Version", style="green")
    table.add_column("Area Added (ha)", style="yellow")
    table.add_column("Features", style="magenta")
    table.add_column("Growth Steps", style="blue")

    for name, info in comparison["scenarios"].items():
        status = "✓" if info["success"] else "✗"
        table.add_row(
            f"{name} {status}",
            str(info["version"] or "-"),
            f"{info['area_added_ha']:.1f}",
            str(info["total_features"]),
            str(info["growth_steps"]),
        )
    console.print(table)


# ---------------------------------------------------------------------------
# Time-Travel CLI
# ---------------------------------------------------------------------------

tt_app = typer.Typer(help="Time-travel queries")
app.add_typer(tt_app, name="time-travel")


@tt_app.command("at")
def time_travel_at(
    town_gpkg: Path = typer.Argument(..., help="Input town GeoPackage"),
    version: str | None = typer.Option(None, "--version", "-v", help="Version string"),
    tag: str | None = typer.Option(None, "--tag", "-t", help="Tag name"),
    output: Path | None = typer.Option(None, "--output", "-o", help="Output GeoPackage"),
):
    """Load town at a specific version or tag."""
    console.print("[bold blue]SynthGIS[/bold blue] - Time travel query...")

    traveler = TimeTraveler(town_gpkg)
    result = traveler.town_at_version(version=version, tag=tag)

    if not result.success:
        console.print(f"[red]Time travel failed:[/red] {'; '.join(result.warnings)}")
        raise typer.Exit(1) from None

    snap = result.snapshot
    console.print(f"[green]Town at version {result.version}[/green]")
    console.print(f"  Timestamp: {snap.timestamp}")
    console.print(f"  Area: {snap.area_ha:.1f} ha")
    console.print(f"  Feature counts: {snap.feature_counts}")
    if snap.changelog_entry:
        console.print(f"  Change: {snap.changelog_entry['description']}")

    if output:
        traveler.export_version(version=version, tag=tag, output_path=output)
        console.print(f"[green]Exported to {output}[/green]")


@tt_app.command("versions")
def time_travel_versions(
    town_gpkg: Path = typer.Argument(..., help="Input town GeoPackage"),
):
    """List all available versions."""
    traveler = TimeTraveler(town_gpkg)
    versions = traveler.list_versions()

    if not versions:
        console.print("[yellow]No version history found.[/yellow]")
        return

    table = Table(title="Version History")
    table.add_column("Version", style="cyan")
    table.add_column("Timestamp", style="green")
    table.add_column("Change Type", style="yellow")
    table.add_column("Description", style="magenta")

    for v in versions:
        table.add_row(
            v["version"],
            v["timestamp"],
            v["change_type"],
            v["description"],
        )
    console.print(table)


@tt_app.command("tags")
def time_travel_tags(
    town_gpkg: Path = typer.Argument(..., help="Input town GeoPackage"),
):
    """List all version tags."""
    traveler = TimeTraveler(town_gpkg)
    tags = traveler.list_tags()

    if not tags:
        console.print("[yellow]No tags found.[/yellow]")
        return

    table = Table(title="Version Tags")
    table.add_column("Tag", style="cyan")
    table.add_column("Version", style="green")

    for tag_name, version in tags.items():
        table.add_row(tag_name, version)
    console.print(table)


@tt_app.command("compare")
def time_travel_compare(
    town_gpkg: Path = typer.Argument(..., help="Input town GeoPackage"),
    version_a: str = typer.Argument(..., help="First version"),
    version_b: str = typer.Argument(..., help="Second version"),
):
    """Compare two versions of a town."""
    traveler = TimeTraveler(town_gpkg)
    comparison = traveler.compare_versions(version_a, version_b)

    if not comparison["success"]:
        console.print(f"[red]Comparison failed:[/red] {'; '.join(comparison.get('warnings', []))}")
        raise typer.Exit(1) from None

    console.print(f"[bold]Comparison: {version_a} vs {version_b}[/bold]")
    console.print(f"  Area change: {comparison['area_change_ha']:+.1f} ha")
    console.print("  Feature changes:")
    for layer, change in comparison["feature_changes"].items():
        sign = "+" if change > 0 else ""
        console.print(f"    {layer}: {sign}{change}")


# ---------------------------------------------------------------------------
# 3D Tiles / Cesium Export CLI
# ---------------------------------------------------------------------------

tiles_app = typer.Typer(help="3D Tiles / Cesium export")
app.add_typer(tiles_app, name="tiles3d")


@tiles_app.command("export")
def tiles3d_export(
    town_gpkg: Path = typer.Argument(..., help="Input town GeoPackage"),
    output: Path = typer.Option(..., "--output", "-o", help="Output directory"),
    tile_size: float = typer.Option(500.0, "--tile-size", help="Tile size in meters"),
    height_per_floor: float = typer.Option(3.0, "--height-per-floor", help="Meters per floor"),
    max_zoom: int = typer.Option(5, "--max-zoom", help="Maximum tile tree depth"),
    layers: str = typer.Option("BuildingFootprint", "--layers", help="Comma-separated layer names"),
):
    """Export town to 3D Tiles format for Cesium."""
    console.print("[bold blue]SynthGIS[/bold blue] - Exporting to 3D Tiles...")

    layer_list = [part.strip() for part in layers.split(",") if part.strip()]
    gdf_layers = {}
    for layer_name in layer_list:
        try:
            gdf = gpd.read_file(town_gpkg, layer=layer_name)
            if len(gdf) > 0:
                gdf_layers[layer_name] = gdf
        except Exception as e:
            console.print(f"[yellow]Warning:[/yellow] Could not load layer '{layer_name}': {e}")

    if not gdf_layers:
        console.print("[red]Error:[/red] No valid layers to export")
        raise typer.Exit(1) from None

    # Load spec for CRS
    expander = TownExpander(town_gpkg)
    config = Tile3DConfig(
        tile_size_m=tile_size,
        height_per_floor_m=height_per_floor,
        max_zoom=max_zoom,
    )

    exporter = Tiles3DExporter(spec=expander.spec, config=config)
    result = exporter.export(gdf_layers, output)

    if not result.success:
        console.print(f"[red]Export failed:[/red] {'; '.join(result.warnings)}")
        raise typer.Exit(1) from None

    console.print("[green]3D Tiles export complete![/green]")
    console.print(f"  Tiles: {result.num_tiles}")
    console.print(f"  Features: {result.num_features}")
    console.print(f"  Output: {result.output_dir}")
    console.print(f"  Tileset: {result.output_dir / 'tileset.json'}")


# ---------------------------------------------------------------------------
# H3 Spatial Indexing CLI
# ---------------------------------------------------------------------------

h3_app = typer.Typer(help="H3 spatial indexing operations")
app.add_typer(h3_app, name="h3")


@h3_app.command("resolution")
def h3_resolution(
    resolution: int = typer.Argument(9, help="H3 resolution level (0-15)"),
):
    """Show H3 resolution info (edge length, cell area)."""
    indexer = H3Indexer(resolution=resolution)
    edge_m = indexer.resolution_edge_length_m(resolution)
    cell_area_m2 = (3 * np.sqrt(3) / 2) * edge_m**2

    table = Table(title=f"H3 Resolution {resolution}")
    table.add_column("Property", style="cyan")
    table.add_column("Value", style="green")
    table.add_row("Edge length", f"{edge_m:.1f} m")
    table.add_row("Cell area", f"{cell_area_m2:.1f} m² ({cell_area_m2 / 1e6:.4f} km²)")
    table.add_row("Valid", "0 <= resolution <= 15")
    console.print(table)


@h3_app.command("partition")
def h3_partition(
    town_gpkg: Path = typer.Argument(..., help="Input town GeoPackage"),
    resolution: int = typer.Option(9, "--resolution", "-r", help="H3 resolution level"),
    output: Path = typer.Option(..., "--output", "-o", help="Output GeoPackage"),
    layer: str = typer.Option("RoadCenterLine", "--layer", "-l", help="Layer to use for extent"),
):
    """Partition a town extent into H3 cells."""
    console.print(
        f"[bold blue]SynthGIS[/bold blue] - Partitioning town into H3 cells (res={resolution})..."
    )

    # Load extent from a layer
    try:
        gdf = gpd.read_file(town_gpkg, layer=layer)
    except Exception as e:
        console.print(f"[red]Error:[/red] Could not load layer '{layer}': {e}")
        raise typer.Exit(1) from None

    if len(gdf) == 0:
        console.print("[red]Error:[/red] Layer is empty")
        raise typer.Exit(1) from None

    extent = gdf.total_bounds
    crs = str(gdf.crs) if gdf.crs else "EPSG:4326"

    indexer = H3Indexer(resolution=resolution)
    cells = indexer.partition_town(extent, crs=crs)

    # Export
    from .export.geopackage import export_geopackage
    from .seeding import SeedState

    spec = TownSpec.model_validate(
        {
            "extent": {
                "minx": extent[0],
                "miny": extent[1],
                "maxx": extent[2],
                "maxy": extent[3],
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
            "crs": {"projected": crs, "geographic": "EPSG:4326"},
        }
    )

    export_geopackage(
        layers={"H3Cells": cells},
        spec=spec,
        seed_state=SeedState(42),
        output_path=output,
    )

    console.print("[green]H3 partition complete![/green]")
    console.print(f"  Cells: {len(cells)}")
    console.print(f"  Resolution: {resolution}")
    console.print(f"  Output: {output}")


@h3_app.command("zones")
def h3_zones(
    town_gpkg: Path = typer.Argument(..., help="Input town GeoPackage"),
    resolution: int = typer.Option(9, "--resolution", "-r", help="H3 resolution level"),
    output: Path = typer.Option(..., "--output", "-o", help="Output GeoPackage"),
    zone_layer: str = typer.Option(
        "FireZonePolygon", "--layer", "-l", help="Zone layer to convert"
    ),
):
    """Convert response zone polygons to H3 cells."""
    console.print(
        f"[bold blue]SynthGIS[/bold blue] - Converting zones to H3 cells (res={resolution})..."
    )

    try:
        zones = gpd.read_file(town_gpkg, layer=zone_layer)
    except Exception as e:
        console.print(f"[red]Error:[/red] Could not load layer '{zone_layer}': {e}")
        raise typer.Exit(1) from None

    if len(zones) == 0:
        console.print("[red]Error:[/red] Zone layer is empty")
        raise typer.Exit(1) from None

    indexer = H3Indexer(resolution=resolution)
    cells = indexer.zones_to_h3(zones)

    # Export
    from .export.geopackage import export_geopackage
    from .seeding import SeedState

    spec = TownSpec.model_validate(
        {
            "extent": {
                "minx": zones.total_bounds[0],
                "miny": zones.total_bounds[1],
                "maxx": zones.total_bounds[2],
                "maxy": zones.total_bounds[3],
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
            "crs": {
                "projected": str(zones.crs) if zones.crs else "EPSG:4326",
                "geographic": "EPSG:4326",
            },
        }
    )

    export_geopackage(
        layers={zone_layer.replace("Polygon", "H3Polygon"): cells},
        spec=spec,
        seed_state=SeedState(42),
        output_path=output,
    )

    console.print("[green]H3 zones complete![/green]")
    console.print(f"  Cells: {len(cells)}")
    console.print(f"  Zones: {zones['zone_id'].nunique() if 'zone_id' in zones.columns else 'N/A'}")
    console.print(f"  Resolution: {resolution}")
    console.print(f"  Output: {output}")


@h3_app.command("dispatch")
def h3_dispatch(
    town_gpkg: Path = typer.Argument(..., help="Input town GeoPackage"),
    resolution: int = typer.Option(9, "--resolution", "-r", help="H3 resolution level"),
    service: str = typer.Option("fire", "--service", "-s", help="Service type (fire, police, ems)"),
    output: Path = typer.Option(..., "--output", "-o", help="Output GeoPackage"),
):
    """Generate SynthCCD dispatch cells combining stations and zones."""
    console.print(
        f"[bold blue]SynthGIS[/bold blue] - Generating SynthCCD dispatch cells "
        f"(service={service}, res={resolution})..."
    )

    # Load stations
    station_layer = f"{service.capitalize()}StationPoint"
    try:
        stations = gpd.read_file(town_gpkg, layer=station_layer)
    except Exception as e:
        console.print(f"[yellow]Warning:[/yellow] Could not load '{station_layer}': {e}")
        stations = gpd.GeoDataFrame()

    # Load zones
    zone_layer = f"{service.capitalize()}ZonePolygon"
    try:
        zones = gpd.read_file(town_gpkg, layer=zone_layer)
    except Exception as e:
        console.print(f"[red]Error:[/red] Could not load '{zone_layer}': {e}")
        raise typer.Exit(1) from None

    if len(zones) == 0:
        console.print("[red]Error:[/red] Zone layer is empty")
        raise typer.Exit(1) from None

    indexer = H3Indexer(resolution=resolution)
    cells = indexer.synthccd_dispatch_cells(stations, zones, service=service)

    # Export
    from .export.geopackage import export_geopackage
    from .seeding import SeedState

    spec = TownSpec.model_validate(
        {
            "extent": {
                "minx": zones.total_bounds[0],
                "miny": zones.total_bounds[1],
                "maxx": zones.total_bounds[2],
                "maxy": zones.total_bounds[3],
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
            "crs": {
                "projected": str(zones.crs) if zones.crs else "EPSG:4326",
                "geographic": "EPSG:4326",
            },
        }
    )

    export_geopackage(
        layers={f"{service}DispatchH3": cells},
        spec=spec,
        seed_state=SeedState(42),
        output_path=output,
    )

    console.print("[green]SynthCCD dispatch cells complete![/green]")
    console.print(f"  Cells: {len(cells)}")
    console.print(f"  Service: {service}")
    console.print(f"  Resolution: {resolution}")
    console.print(f"  Output: {output}")


# ---------------------------------------------------------------------------
# M21 - ESDA Validation & ML Calibration CLI
# ---------------------------------------------------------------------------

calibrate_app = typer.Typer(help="Parameter calibration for town generation")
app.add_typer(calibrate_app, name="calibrate")


@calibrate_app.command("sample")
def calibrate_sample(
    n_samples: int = typer.Option(30, "--samples", "-n", help="Number of parameter samples"),
    seed: int | None = typer.Option(None, "--seed", help="Master RNG seed"),
    output: Path = typer.Option(..., "--output", "-o", help="Output CSV path"),
):
    """Generate Latin Hypercube parameter samples for calibration."""
    from .calibration import LatinHypercubeSampler

    console.print(f"[bold blue]SynthGIS[/bold blue] - Generating {n_samples} parameter samples...")

    parameter_ranges = {
        "street_density_km_per_km2": (2.0, 15.0),
        "block_size_m2": (500.0, 5000.0),
        "residential_proportion": (0.4, 0.8),
        "commercial_proportion": (0.1, 0.4),
        "building_floor_mean": (1.0, 5.0),
        "setback_mean_m": (3.0, 15.0),
    }

    sampler = LatinHypercubeSampler(parameter_ranges, seed=seed)
    samples = sampler.sample(n_samples)

    df = sampler.to_dataframe()
    df.to_csv(output, index=False)

    console.print(f"[green]Generated {len(samples)} samples![/green]")
    console.print(f"  Output: {output}")
    console.print(f"  Parameters: {list(parameter_ranges.keys())}")


@calibrate_app.command("metrics")
def calibrate_metrics(
    town_gpkg: Path = typer.Argument(..., help="Input town GeoPackage"),
    output: Path = typer.Option(..., "--output", "-o", help="Output CSV path"),
):
    """Compute morphology metrics for a town."""
    from .calibration import MorphologyMetrics

    console.print("[bold blue]SynthGIS[/bold blue] - Computing morphology metrics...")

    import pyogrio

    layers = {}
    for layer_row in pyogrio.list_layers(town_gpkg):
        layer_name = layer_row[0]
        if layer_name in ("RoadCenterLine", "Parcel", "BuildingFootprint"):
            try:
                gdf = gpd.read_file(town_gpkg, layer=layer_name)
                if len(gdf) > 0:
                    layers[layer_name] = gdf
            except Exception:
                pass

    if not layers:
        console.print("[red]Error:[/red] No valid layers found")
        raise typer.Exit(1) from None

    metrics_calc = MorphologyMetrics(layers)
    all_metrics = metrics_calc.compute_all()

    # Save to CSV
    df = pd.DataFrame([all_metrics])
    df.to_csv(output, index=False)

    console.print(f"[green]Computed {len(all_metrics)} metrics![/green]")
    console.print(f"  Output: {output}")
    for k, v in sorted(all_metrics.items()):
        console.print(f"    {k}: {v:.4f}" if isinstance(v, float) else f"    {k}: {v}")


@calibrate_app.command("train")
def calibrate_train(
    samples_csv: Path = typer.Argument(..., help="CSV with parameter samples and metrics"),
    output: Path = typer.Option(..., "--output", "-o", help="Output model path (pickle)"),
    metric_columns: str = typer.Option(
        "m_street_avg_length_m,m_parcel_avg_area_m2,m_building_avg_area_m2",
        "--metrics",
        "-m",
        help="Comma-separated metric column names",
    ),
):
    """Train surrogate calibration model from sample data."""
    from .calibration import CalibrationTrainer

    console.print("[bold blue]SynthGIS[/bold blue] - Training calibration model...")

    df = pd.read_csv(samples_csv)

    # Identify parameter columns (non-metric, non-ID columns)
    metric_cols = [c.strip() for c in metric_columns.split(",") if c.strip()]
    metric_base_names = [c.replace("m_", "") for c in metric_cols]
    exclude = {"point_id", "score"} | set(metric_cols)
    parameter_names = [c for c in df.columns if c not in exclude]

    if not parameter_names:
        console.print("[red]Error:[/red] No parameter columns found")
        raise typer.Exit(1) from None

    # Check metrics exist
    available_metrics = [m for m in metric_base_names if f"m_{m}" in df.columns]
    if not available_metrics:
        console.print("[red]Error:[/red] No metric columns found")
        raise typer.Exit(1) from None

    trainer = CalibrationTrainer(parameter_names, available_metrics, seed=42)
    result = trainer.train(df)

    if not result.success:
        console.print(f"[red]Training failed:[/red] {'; '.join(result.warnings)}")
        raise typer.Exit(1) from None

    # Save model
    import pickle

    output.parent.mkdir(parents=True, exist_ok=True)
    with open(output, "wb") as f:
        pickle.dump(trainer, f)

    console.print("[green]Model trained![/green]")
    console.print(f"  Samples: {result.n_samples}")
    console.print(f"  Output: {output}")
    for k, v in result.model_metrics.items():
        console.print(f"    {k}: {v:.4f}")


@calibrate_app.command("inverse")
def calibrate_inverse(
    model_pickle: Path = typer.Argument(..., help="Trained model pickle path"),
    target_metrics: str = typer.Argument(..., help="Target metrics as JSON string"),
    n_iterations: int = typer.Option(100, "--iterations", "-n", help="Random search iterations"),
    output: Path | None = typer.Option(None, "--output", "-o", help="Output JSON path"),
):
    """Run inverse calibration: target morphology → optimal parameters."""
    import json

    from .calibration import InverseModel

    console.print("[bold blue]SynthGIS[/bold blue] - Running inverse calibration...")

    # Load model
    import pickle

    with open(model_pickle, "rb") as f:
        trainer = pickle.load(f)

    # Parse target metrics
    targets = json.loads(target_metrics)

    inverse = InverseModel(trainer)
    best_params = inverse.calibrate(
        target_metrics=targets,
        n_iterations=n_iterations,
    )

    quality = inverse.calibration_quality()

    console.print("[green]Inverse calibration complete![/green]")
    console.print("  Best parameters:")
    for k, v in best_params.items():
        console.print(f"    {k}: {v:.4f}")
    console.print(f"  Max relative error: {quality.get('max_relative_error', 0):.4f}")
    console.print(f"  Mean absolute error: {quality.get('mean_absolute_error', 0):.4f}")

    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        result = {
            "best_parameters": best_params,
            "quality": quality,
        }
        with open(output, "w") as f:
            json.dump(result, f, indent=2)
        console.print(f"  Output: {output}")


@calibrate_app.command("sensitivity")
def calibrate_sensitivity(
    model_pickle: Path = typer.Argument(..., help="Trained model pickle path"),
    baseline_params: str = typer.Argument(..., help="Baseline parameters as JSON string"),
    metric_name: str = typer.Argument(..., help="Target metric name"),
    n_points: int = typer.Option(20, "--points", "-n", help="Points per parameter sweep"),
    output: Path | None = typer.Option(None, "--output", "-o", help="Output CSV path"),
):
    """Compute parameter sensitivity analysis."""
    import json

    from .calibration import InverseModel

    console.print("[bold blue]SynthGIS[/bold blue] - Computing parameter sensitivity...")

    import pickle

    with open(model_pickle, "rb") as f:
        trainer = pickle.load(f)

    baseline = json.loads(baseline_params)

    inverse = InverseModel(trainer)
    sens_df = inverse.sensitivity(baseline, metric_name, n_points=n_points)

    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        sens_df.to_csv(output, index=False)
        console.print("[green]Sensitivity analysis complete![/green]")
        console.print(f"  Output: {output}")
        console.print(f"  Metric: {metric_name}")
        console.print(f"  Parameters analyzed: {sens_df['parameter'].nunique()}")
    else:
        # Print summary
        for param in sens_df["parameter"].unique():
            sub = sens_df[sens_df["parameter"] == param]
            metric_range = sub["predicted_metric"].max() - sub["predicted_metric"].min()
            console.print(f"  {param}: range {metric_range:.4f}")


# ---------------------------------------------------------------------------
# M22 - Cartographic Visualization & Geocoding CLI
# ---------------------------------------------------------------------------

map_app = typer.Typer(help="Cartographic map export")
app.add_typer(map_app, name="export-map")


@map_app.command("town")
def export_map_town(
    gpkg_path: Path = typer.Argument(..., help="Input town GeoPackage"),
    output: Path = typer.Option(..., "--output", "-o", help="Output PNG path"),
    projection: str | None = typer.Option(
        None,
        "--projection",
        "-p",
        help="Cartopy projection (e.g. EPSG:3857, PlateCarree, Mercator)",
    ),
    layers: str = typer.Option(
        "", "--layers", "-l", help="Comma-separated layer names (all if empty)"
    ),
    figsize: str = typer.Option("12,10", "--figsize", help="Figure size as width,height in inches"),
    dpi: int = typer.Option(300, "--dpi", help="Output resolution"),
):
    """Export a town to a publication-quality cartographic map."""
    import cartopy.crs as ccrs

    console.print("[bold blue]SynthGIS[/bold blue] - Exporting cartographic map...")

    # Parse projection
    crs = None
    if projection:
        try:
            if projection.startswith("EPSG:"):
                epsg_code = int(projection.split(":")[1])
                crs = ccrs.epsg(epsg_code)
            elif projection == "PlateCarree":
                crs = ccrs.PlateCarree()
            elif projection == "Mercator":
                crs = ccrs.Mercator()
            elif projection == "Orthographic":
                crs = ccrs.Orthographic()
            else:
                console.print(
                    f"[yellow]Warning:[/yellow] Unknown projection '{projection}', using default"
                )
        except Exception as e:
            console.print(
                f"[yellow]Warning:[/yellow] Could not parse projection '{projection}': {e}"
            )

    # Parse layers
    layer_list = [part.strip() for part in layers.split(",") if part.strip()] if layers else None

    # Parse figsize
    try:
        w, h = figsize.split(",")
        figsize_tuple = (float(w), float(h))
    except Exception:
        figsize_tuple = (12, 10)

    plot_town(
        gpkg_path=gpkg_path,
        output_png=output,
        projection=crs,
        layers=layer_list,
        figsize=figsize_tuple,
        dpi=dpi,
    )

    console.print(f"[green]Map exported to {output}[/green]")


@map_app.command("multi")
def export_map_multi(
    gpkg_path: Path = typer.Argument(..., help="Input town GeoPackage"),
    output: Path = typer.Option(..., "--output", "-o", help="Output PNG path"),
    figsize: str = typer.Option("16,12", "--figsize", help="Figure size as width,height in inches"),
    dpi: int = typer.Option(300, "--dpi", help="Output resolution"),
):
    """Export a multi-panel cartographic map with separate panels per layer."""
    console.print("[bold blue]SynthGIS[/bold blue] - Exporting multi-panel map...")

    try:
        w, h = figsize.split(",")
        figsize_tuple = (float(w), float(h))
    except Exception:
        figsize_tuple = (16, 12)

    create_multi_panel_map(
        gpkg_path=gpkg_path,
        output_png=output,
        figsize=figsize_tuple,
        dpi=dpi,
    )

    console.print(f"[green]Multi-panel map exported to {output}[/green]")


# ---------------------------------------------------------------------------
# Geocoding / Address Validation CLI
# ---------------------------------------------------------------------------

geo_app = typer.Typer(help="Address geocoding and validation")
app.add_typer(geo_app, name="geocode-validate")


@geo_app.command("nominatim")
def geocode_nominatim(
    addresses_file: Path = typer.Argument(..., help="Text file with one address per line"),
    output: Path = typer.Option(..., "--output", "-o", help="Output GeoPackage path"),
    user_agent: str = typer.Option("synthgis", "--user-agent", help="User agent for Nominatim"),
    min_delay: float = typer.Option(
        1.0, "--min-delay", help="Minimum delay between requests (seconds)"
    ),
):
    """Validate addresses against Nominatim geocoding service."""
    console.print("[bold blue]SynthGIS[/bold blue] - Validating addresses against Nominatim...")

    # Read addresses
    try:
        with open(addresses_file) as f:
            addresses = [line.strip() for line in f if line.strip()]
    except Exception as e:
        console.print(f"[red]Error:[/red] Could not read addresses file: {e}")
        raise typer.Exit(1) from None

    if not addresses:
        console.print("[red]Error:[/red] No addresses found in file")
        raise typer.Exit(1) from None

    console.print(f"  Addresses to validate: {len(addresses)}")

    geocoder = Geocoder(
        provider="nominatim",
        user_agent=user_agent,
        min_delay_seconds=min_delay,
    )

    result = geocoder.geocode_batch(addresses)

    console.print("[green]Validation complete![/green]")
    console.print(f"  Total: {result.total_addresses}")
    console.print(f"  Matched: {result.matched}")
    console.print(f"  Unmatched: {result.unmatched}")
    console.print(f"  Match rate: {result.match_rate:.1%}")
    console.print(f"  Avg confidence: {result.avg_confidence:.2f}")

    # Export results
    gdf = geocoder.results_to_geodataframe(result)
    output.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_file(output, driver="GPKG")
    console.print(f"  Output: {output}")


@geo_app.command("photon")
def geocode_photon(
    addresses_file: Path = typer.Argument(..., help="Text file with one address per line"),
    output: Path = typer.Option(..., "--output", "-o", help="Output GeoPackage path"),
    user_agent: str = typer.Option("synthgis", "--user-agent", help="User agent for Photon"),
    min_delay: float = typer.Option(
        1.0, "--min-delay", help="Minimum delay between requests (seconds)"
    ),
):
    """Validate addresses against Photon geocoding service."""
    console.print("[bold blue]SynthGIS[/bold blue] - Validating addresses against Photon...")

    # Read addresses
    try:
        with open(addresses_file) as f:
            addresses = [line.strip() for line in f if line.strip()]
    except Exception as e:
        console.print(f"[red]Error:[/red] Could not read addresses file: {e}")
        raise typer.Exit(1) from None

    if not addresses:
        console.print("[red]Error:[/red] No addresses found in file")
        raise typer.Exit(1) from None

    console.print(f"  Addresses to validate: {len(addresses)}")

    geocoder = Geocoder(
        provider="photon",
        user_agent=user_agent,
        min_delay_seconds=min_delay,
    )

    result = geocoder.geocode_batch(addresses)

    console.print("[green]Validation complete![/green]")
    console.print(f"  Total: {result.total_addresses}")
    console.print(f"  Matched: {result.matched}")
    console.print(f"  Unmatched: {result.unmatched}")
    console.print(f"  Match rate: {result.match_rate:.1%}")
    console.print(f"  Avg confidence: {result.avg_confidence:.2f}")

    # Export results
    gdf = geocoder.results_to_geodataframe(result)
    output.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_file(output, driver="GPKG")
    console.print(f"  Output: {output}")


if __name__ == "__main__":
    app()
