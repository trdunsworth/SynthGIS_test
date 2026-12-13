"""
SynthGIS Command Line Interface.

Main entry point for generating, validating, and exporting synthetic town data.
"""

from __future__ import annotations

import json
import pickle
from datetime import datetime
from pathlib import Path

import typer
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table
import geopandas as gpd
import pandas as pd

from .config import TownSpec, load_town_spec
from .seeding import SeedState
from .boundaries import generate_all_boundaries, BoundaryLayers
from .streets.generator import StreetNetworkGenerator
from .parcels.tessellation import blocks_from_streets
from .parcels.subdivision import subdivide_blocks
from .parcels.zoning import assign_zoning
from .buildings import generate_building_footprints, generate_buildings_3d
from .address_points import generate_address_points
from .operational import (
    generate_response_zones,
    generate_run_cards,
    generate_stations,
)
from .routing import build_routing_graph, export_pgrouting_sql
from .validation.topology import validate_all_topology
from .validation.schema import validate_schema_compliance
from .validation.qc_sql import run_qc_checks, generate_qc_report
from .export.geopackage import export_geopackage
from .export.postgis import load_to_postgis
from .services import create_routing_app, RoutingService, serve_lost
from .schools import generate_schools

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
    postgis: str | None = typer.Option(None, "--postgis", help="PostGIS connection string (optional)"),
    pgrouting: Path | None = typer.Option(None, "--pgrouting", help="Export pgRouting SQL to file"),
    validate: bool = typer.Option(True, "--validate/--no-validate", help="Run topology/schema validation"),
    qc: bool = typer.Option(False, "--qc", help="Run NENA QC checks (requires PostGIS)"),
    seed: int | None = typer.Option(None, "--seed", help="Override master seed"),
    buildings_3d: bool = typer.Option(False, "--3d/--2d", help="Generate 3D buildings (Z-enabled; config buildings_3d.enabled also works)"),
    export_graph: Path | None = typer.Option(None, "--export-graph", help="Export routing graph as pickle"),
    dem: Path | None = typer.Option(None, "--dem", help="DEM GeoTIFF for terrain-aware generation (overrides terrain.dem_path)"),
    household_size: float = typer.Option(2.5, "--household-size", help="Assumed persons per occupied dwelling unit for the population estimate"),
    vacancy_rate: float = typer.Option(0.08, "--vacancy-rate", help="Assumed fraction of dwelling units unoccupied, 0-1"),
    sqm_per_person: float = typer.Option(40.0, "--sqm-per-person", help="Assumed residential m2 per person for the floor-area cross-check"),
    population_target: int | None = typer.Option(None, "--population-target", help="Approximate resident population to generate for (overrides population.target in spec; scales extent and calibrates buildings)"),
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
    target_population = population_target or getattr(getattr(spec, "population", None), "target", None)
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
            dry_zoned = assign_zoning(dry_blocks, spec, dry_seed, unit_type="blocks", streets=dry_streets)
            dry_parcels = subdivide_blocks(dry_zoned, gpd.GeoDataFrame(), spec, dry_seed)
            dry_buildings = generate_building_footprints(dry_parcels, spec, dry_seed)
            dry_estimate = _est_pop(
                dry_buildings, household_size=household_size,
                vacancy_rate=vacancy_rate, sqm_per_person=sqm_per_person,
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

        # 3. Blocks from streets
        task = progress.add_task("Generating blocks...", total=None)
        blocks = blocks_from_streets(street_network.combined)
        progress.update(task, completed=True)

        # 4. Zoning
        task = progress.add_task("Assigning zoning...", total=None)
        zoned_blocks = assign_zoning(blocks, spec, seed_state, unit_type="blocks", streets=street_network.combined)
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
                console.print(
                    f"[bold]Features placed:[/bold] "
                    + ", ".join(
                        f"{row.feature_name} ({row.feature_type}, "
                        f"{int((feature_buildings.get('feature_name') == row.feature_name).sum()) if 'feature_name' in feature_buildings else 0} buildings)"
                        for _, row in feature_sites.iterrows()
                    )
                )
        progress.update(task, completed=True)

        # 5. Parcel subdivision (remaining blocks only; feature sites are
        # appended as single parcels so they appear in the Parcel layer)
        task = progress.add_task("Subdividing parcels...", total=None)
        if used_block_positions:
            keep = [i for i in range(len(zoned_blocks)) if i not in used_block_positions]
            parcels = subdivide_blocks(zoned_blocks.iloc[keep].reset_index(drop=True),
                                       gpd.GeoDataFrame(), spec, seed_state)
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
                geometry="geometry", crs=parcels.crs,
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
                geometry="geometry", crs=buildings.crs if len(buildings) else feature_buildings.crs,
            )
            if "building_area" not in buildings.columns:
                buildings["building_area"] = buildings.geometry.area
            if "building_perimeter" not in buildings.columns:
                buildings["building_perimeter"] = buildings.geometry.length

        # 6a. Target-population calibration (densify / de-densify ladder;
        # feature buildings are protected inside the calibrator)
        if target_population:
            from .demographics import calibrate_population

            max_res_floors = max(spec.zoning.residential.floors) if spec.zoning.residential.floors else 4
            buildings, calibration_info = calibrate_population(
                buildings,
                int(target_population),
                tolerance=pop_tolerance,
                household_size=household_size,
                vacancy_rate=vacancy_rate,
                sqm_per_person=sqm_per_person,
                max_residential_floors=max_res_floors,
                allow_mixed_conversion=bool(getattr(getattr(spec, "mixed_use", None), "enabled", False)),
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
        # Carry parcel ground elevation onto buildings for extrusion base
        if use_3d and terrain_model is not None and "ground_elevation" in parcels.columns and len(buildings) > 0:
            try:
                elev_by_parcel = dict(zip(parcels.get("parcel_id", []), parcels["ground_elevation"]))
                if elev_by_parcel and "parcel_id" in buildings.columns:
                    buildings = buildings.copy()
                    buildings["ground_elevation"] = buildings["parcel_id"].map(elev_by_parcel)
            except Exception:
                pass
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
        zones = generate_response_zones(spec, boundary_map, stations, street_network.combined, seed_state)
        run_cards = generate_run_cards(spec, zones, stations, seed_state)
        # Run cards are tabular dispatch rules (no geometry); attach each
        # zone's centroid so they export as spatial point layers.
        for service, cards in run_cards.items():
            service_zones = zones.get(service)
            if cards is None or len(cards) == 0 or service_zones is None or len(service_zones) == 0:
                continue
            centroids = dict(zip(service_zones.get("ZoneNum", []), service_zones.geometry.centroid))
            if "geometry" not in cards.columns and centroids:
                cards = cards.copy()
                cards["geometry"] = cards.get("ZoneID", pd.Series([None] * len(cards))).map(
                    lambda z: centroids.get(z)
                )
                if cards["geometry"].notna().any():
                    run_cards[service] = gpd.GeoDataFrame(cards, geometry="geometry", crs=spec.crs.projected)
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
            schools=schools if "SchoolPolygon" in layers or (schools is not None and len(schools) > 0) else None,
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
                metadata_extra["population_target_met"] = str(bool(calibration_info["target_met"])).lower()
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
            console.print(f"[red]Validation FAILED: {topo_report.error_count} topology errors, {schema_report.error_count} schema errors[/red]")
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

    # Export routing graph as pickle for fast service startup
    if export_graph:
        console.print(f"[bold]Exporting routing graph: {export_graph}[/bold]")
        export_graph.parent.mkdir(parents=True, exist_ok=True)
        with open(export_graph, "wb") as f:
            pickle.dump({
                "graph": routing_graph,
                "stations": {
                    "fire": layers.get("FireStationPoint", gpd.GeoDataFrame()),
                    "police": layers.get("PoliceStationPoint", gpd.GeoDataFrame()),
                    "ems": layers.get("EmsStationPoint", gpd.GeoDataFrame()),
                    "hospital": layers.get("HospitalPoint", gpd.GeoDataFrame()),
                },
                "crs": str(layers["RoadCenterLine"].crs) if "RoadCenterLine" in layers else None,
            }, f)
        console.print("[green]Routing graph export complete![/green]")

    # Load to PostGIS
    if postgis:
        console.print(f"[bold]Loading to PostGIS...[/bold]")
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
            f"{est.residential_units:,.0f} residential units × {est.household_size} persons/household, "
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
    esda_variable: str = typer.Option("length", "--esda-variable", help="Numeric variable for Moran's I ('length' = geometry length; or a column name)"),
    raster_check: bool = typer.Option(False, "--raster-check", help="Check DEM/terrain consistency (needs --dem or terrain.dem_path in --config)"),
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

        console.print(f"Topology: {topo_report.error_count} errors, {topo_report.warning_count} warnings")
        console.print(f"Schema: {schema_report.error_count} errors, {schema_report.warning_count} warnings")

    # QC checks
    if postgis:
        qc_results = run_qc_checks(postgis)
        report = generate_qc_report(qc_results)
        console.print(report)

    # ESDA morphology checks (global Moran's I via libpysal/esda)
    if esda:
        console.print(f"[bold]ESDA morphology: global Moran's I on {esda_layer} / {esda_variable}...[/bold]")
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
                console.print(f"[red]Variable '{variable}' not in layer {esda_layer} "
                              f"(columns: {list(gdf.columns)}). Skipping ESDA.[/red]")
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
            console.print("[yellow]No DEM supplied (--dem) and no terrain.dem_path in --config; "
                          "skipping raster check.[/yellow]")
        else:
            from .terrain import TerrainModel

            try:
                terrain = TerrainModel(dem_path, target_crs=spec.crs.projected if spec else None)
                slope_da, _aspect_da = terrain.slope_aspect()
                import numpy as _np

                console.print(
                    f"DEM {dem_path}: CRS {terrain.crs}, bounds {terrain.bounds}, "
                    f"slope mean {_np.nanmean(slope_da.values):.2f}° / "
                    f"max {_np.nanmax(slope_da.values):.2f}°"
                )
                rcl = layers.get("RoadCenterLine")
                if rcl is not None and "exceeds_max_grade" in rcl.columns:
                    n_over = int(rcl["exceeds_max_grade"].sum())
                    console.print(f"RoadCenterLine segments exceeding max grade: {n_over}/{len(rcl)}")
                else:
                    console.print("No exceeds_max_grade column on RoadCenterLine "
                                  "(regenerate with --dem to flag street grades).")
            except Exception as exc:  # noqa: BLE001 - report, don't crash validation
                console.print(f"[red]Raster check failed: {exc}[/red]")


@app.command()
def population(
    input: Path = typer.Argument(..., help="GeoPackage file with BuildingFootprint layer"),
    household_size: float = typer.Option(2.5, "--household-size", help="Assumed persons per occupied dwelling unit"),
    vacancy_rate: float = typer.Option(0.08, "--vacancy-rate", help="Assumed fraction of dwelling units unoccupied, 0-1"),
    sqm_per_person: float = typer.Option(40.0, "--sqm-per-person", help="Assumed residential m2 per person for the floor-area cross-check"),
    layer: str = typer.Option("BuildingFootprint", "--layer", help="Building layer to estimate from (falls back to Building3D)"),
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
                f"No '{layer}' (or Building3D) layer in {input}; "
                f"layers: {layer_names}"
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
    table.add_row("Population range (envelope)", f"{estimate.population_low:,.0f} – {estimate.population_high:,.0f}")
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
        ws_summary.append([
            layer_name,
            layer_def.get("table_name", ""),
            layer_def.get("geometry_type", ""),
            len(fields),
            n_required,
        ])
        ws = wb.create_sheet(title=str(layer_name)[:31])
        ws.append(["Field", "Type", "Length", "Required", "Domain", "Description"])
        for fld in fields:
            domain = fld.get("domain")
            ws.append([
                fld.get("name", ""),
                fld.get("type", ""),
                fld.get("length", ""),
                bool(fld.get("required", False)),
                ", ".join(str(d) for d in domain) if isinstance(domain, list) else (domain or ""),
                fld.get("description", ""),
            ])
    ws_summary.append([])
    ws_summary.append(["Total layers", len(layers_schema)])
    ws_summary.append(["Total fields", total_fields])
    ws_summary.append(["Source schema", str(schema)])

    output.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output)
    console.print(f"[green]NENA schema report written: {output} "
                  f"({len(layers_schema)} layers, {total_fields} fields)[/green]")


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
    graph_pickle: Path | None = typer.Option(None, "--graph-pickle", help="Pre-exported routing graph pickle"),
):
    """Start the FastAPI routing service."""
    import uvicorn
    from .services.routing_api import app as routing_app, routing_service
    
    console.print(f"[bold]Loading routing data from {gpkg}...[/bold]")
    
    if graph_pickle and graph_pickle.exists():
        routing_service.load_from_pickle(graph_pickle)
        console.print(f"[green]Loaded graph from pickle: {len(routing_service.graph)} nodes[/green]")
    else:
        routing_service.load_from_geopackage(gpkg)
        console.print(f"[green]Built graph from GeoPackage: {len(routing_service.graph)} nodes[/green]")
    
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
    console.print(f"[green]Saved graph to {output} ({len(service.graph)} nodes, {service.graph.number_of_edges()} edges)[/green]")


@app.command()
def buildings_3d(
    input: Path = typer.Argument(..., help="Input GeoPackage with 2D buildings"),
    output: Path = typer.Option(..., "--output", "-o", help="Output GeoPackage with 3D buildings"),
    dem: Path | None = typer.Option(None, "--dem", help="DEM raster for ground elevation"),
    config: Path | None = typer.Option(None, "--config", "-c", help="Town spec YAML (default: config/town_spec.yaml if present, else built from the GeoPackage metadata)"),
    seed: int | None = typer.Option(None, "--seed", help="Override master seed (default: master_seed from the metadata layer, else spec seed)"),
):
    """Convert 2D buildings to 3D (Z-enabled) in a GeoPackage.

    Reads ``BuildingFootprint`` (+ ``Parcel`` when present) from the input
    GeoPackage — both are exported by ``generate``. Zone/roof/floor-height
    choices come from the spec (``--config``, or the repo default spec).
    """
    from .buildings import generate_buildings_3d, add_ground_elevation_to_parcels

    if not input.exists():
        raise typer.BadParameter(f"GeoPackage not found: {input}")

    console.print(f"[bold]Loading buildings from {input}...[/bold]")
    buildings = gpd.read_file(input, layer="BuildingFootprint")
    try:
        parcels = gpd.read_file(input, layer="Parcel")
    except Exception:  # noqa: BLE001 - Parcel layer is optional for 3D extrusion
        parcels = gpd.GeoDataFrame()

    # Spec: --config > repo default > minimal spec from metadata layer
    from .config import load_town_spec, TownSpec
    from .seeding import SeedState

    metadata: dict[str, str] = {}
    try:
        meta_gdf = gpd.read_file(input, layer="metadata")
        if {"key", "value"}.issubset(meta_gdf.columns):
            metadata = {str(k): str(v) for k, v in zip(meta_gdf["key"], meta_gdf["value"])}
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
            try:
                extent = _json.loads(metadata["extent"])
            except Exception:  # noqa: BLE001
                pass
        _lvl = {"road_class": "LO", "speed_mph": 25}
        spec = TownSpec.model_validate({
            "extent": extent,
            "street_hierarchy": {"arterial": _lvl, "collector": _lvl,
                                 "local": _lvl, "cul_de_sac": _lvl},
            "zoning": {
                z: {"proportion": p, "min_parcel_sqm": 400, "max_parcel_sqm": 2000,
                    "setback_m": 6, "building_coverage": 0.35, "floors": [1, 2]}
                for z, p in (("residential", 0.65), ("commercial", 0.20),
                             ("industrial", 0.10), ("civic", 0.05))
            },
            "crs": {"projected": metadata.get("crs_projected", "EPSG:3857"),
                    "geographic": metadata.get("crs_geographic", "EPSG:4326")},
            "metadata": {"name": metadata.get("town_name", "Synthetic Town")},
        })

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
        console.print(f"[bold]Adding ground elevation from DEM...[/bold]")
        if len(parcels) > 0:
            parcels = add_ground_elevation_to_parcels(parcels, dem)
            # Carry parcel elevation onto buildings (generate_buildings_3d
            # reads ground_elevation per building)
            if "ground_elevation" in parcels.columns and "parcel_id" in buildings.columns and "parcel_id" in parcels.columns:
                elev = dict(zip(parcels["parcel_id"], parcels["ground_elevation"]))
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


if __name__ == "__main__":
    app()