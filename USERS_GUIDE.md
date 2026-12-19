# SynthGIS User Guide

> **Deterministic, NENA-STA-006.3-oriented synthetic city generation for
> NG9-1-1 testing, training, and SynthCCD incident simulation.**

This guide is the hands-on companion to the [README](README.md). It walks
you from installation to a validated town in QGIS/PostGIS, covers every
CLI command, the terminal UI, the Python library, and the services — and
is honest about what the current version does and does not do yet.

For tuning towns to look realistic, read the
[Realism Guide](REALISM_GUIDE.md) alongside this one.

**Contents**

1. [What SynthGIS is (and is not)](#1-what-synthgis-is-and-is-not)
2. [Installation](#2-installation)
3. [Quickstart tutorial](#3-quickstart-tutorial)
4. [The terminal UI (`tui.py`)](#4-the-terminal-ui-tuipy)
5. [CLI reference](#5-cli-reference)
6. [Services: routing & LoST](#6-services-routing--lost)
7. [Configuration reference](#7-configuration-reference)
8. [How generation works](#8-how-generation-works)
9. [Working with the output](#9-working-with-the-output)
10. [Validation](#10-validation)
11. [Python library API](#11-python-library-api)
12. [Notebooks](#12-notebooks)
13. [Troubleshooting](#13-troubleshooting)
14. [Known limitations](#14-known-limitations)

---

## 1. What SynthGIS is (and is not)

SynthGIS generates a complete, **fictional** city as a single GeoPackage
(`.gpkg`) — or into PostGIS — containing NENA NG9-1-1 GIS Data Model
layers: road centerlines, address points, PSAP/fire/police/EMS service
boundaries, provisioning boundary, stations, response zones, run cards,
schools, and more, plus a `metadata` table recording the seed and spec.

- **Seed-locked:** the same config + same seed produces the same town,
  every time (NumPy PCG64 with per-module substreams). Ideal for
  reproducible tests, CI, training sets, and shared fixtures.
- **Synthetic by design:** every feature carries
  `DataSource=SYNTHETIC` and a `NOT FOR OPERATIONAL USE` disclaimer, uses
  a fictional jurisdiction and NGUID domain. **Never use generated data
  for operational 9-1-1.**
- **Three front doors:** the `synthgis` CLI, an interactive terminal UI
  (`tui.py`), and the importable Python library — all wrap the same
  generation pipeline.

---

## 2. Installation

Python ≥ 3.11 is required. With [uv](https://docs.astral.sh/uv/)
(recommended):

```bash
# Core install (includes geospatial, raster, H3, ESDA and service deps)
uv pip install -e .

# Add the test/dev tools and the PostGIS driver
uv pip install -e ".[dev,postgis]"

# Everything optional (calibration, raster, viz extras)
uv pip install -e ".[dev,postgis,calibration,raster,viz]"
```

Or with conda/mamba:

```bash
conda create -n synthgis python=3.11
conda activate synthgis
conda install -c conda-forge geopandas shapely networkx momepy pyproj \
    pyogrio numpy pysgn pydantic pydantic-yaml typer rich sqlalchemy \
    geoalchemy2 rasterio rioxarray xarray h3 libpysal esda fastapi uvicorn lxml
pip install -e ".[postgis]"
```

Verify:

```bash
synthgis --help
synthgis version                  # → SynthGIS v0.1.0
python -c "from synthgis import TownSpec, SeedState; print('OK')"
python tui.py --check             # → ✅ SynthGIS TUI OK …
```

> **PostGIS note:** loading to a database (`--postgis`) needs the
> `psycopg2-binary` driver from the `[postgis]` extra. GeoPackage-only
> workflows (the default) do not.

---

## 3. Quickstart tutorial

### 3.1 Copy the example spec and shrink it

The shipped `config/town_spec.yaml` describes a large town in EPSG:2263
(State Plane, **feet**). For a first run, use a small town in a
**metre-based CRS** so `spacing_m` values mean metres (see the
[Realism Guide](REALISM_GUIDE.md) §2 for why this matters):

```bash
cp config/town_spec.yaml /tmp/my_town.yaml   # or anywhere writable
```

Edit it (full reference in §7):

```yaml
crs:
  projected: "EPSG:3857"        # metres — spacing_m now means metres
  geographic: "EPSG:4326"
extent:                         # 2 km × 2 km test town
  minx: 0
  maxx: 2000
  miny: 0
  maxy: 2000
seed: 7
street_hierarchy:
  arterial:  {spacing_m: 1000, road_class: "SH", speed_mph: 45, lanes: 2}
  collector: {spacing_m: 500,  road_class: "CO", speed_mph: 35, lanes: 2}
  local:     {spacing_m: 250,  road_class: "LO", speed_mph: 25, lanes: 2}
  cul_de_sac:{target_length_km: 1, spacing_m: 100, road_class: "LO", speed_mph: 15}
operational:
  psap_count: 1
  fire_stations: 1
  police_stations: 1
  ems_stations: 1
  hospitals: 1
  response_zones_per_service: 2
```

(Zoning proportions must sum to 1.0 — the defaults already do.)

### 3.2 Generate

```bash
synthgis generate --config /tmp/my_town.yaml --output output/my_town.gpkg
```

You will see per-stage progress (boundaries → streets → blocks → zoning
→ parcels → buildings → address points → operational layers → routing
graph → schools), a validation verdict, the GeoPackage export, and a
**Generation Summary** table of feature counts per layer, ending with
the master seed actually used. Generation still exports the GeoPackage
even if validation reports errors — read the verdict, don't panic.

Useful variants:

```bash
# Z-enabled 3D buildings + routing pickle for fast service startup
synthgis generate -c /tmp/my_town.yaml -o output/my_town.gpkg \
    --3d --export-graph output/routing_graph.pkl

# Different town, same spec (seed override beats the YAML seed)
synthgis generate -c /tmp/my_town.yaml -o output/my_town_s8.gpkg --seed 8

# Skip validation (faster smoke runs)
synthgis generate -c /tmp/my_town.yaml -o output/my_town.gpkg --no-validate
```

### Quick config customization

For a fast first customization, edit only the fields that matter most in your copy of the spec:

```yaml
metadata:
  name: "MyTown"
  state: "XX"                   # Fictional state code — must stay fictional
  nguid_domain: "myorg.example" # Your fictional domain

crs:
  projected: "EPSG:3857"        # metres — spacing_m now means metres
  geographic: "EPSG:4326"

extent:
  minx: 0
  maxx: 2000
  miny: 0
  maxy: 2000

seed: 12345                     # Set for reproducibility

street_hierarchy:
  arterial:
    spacing_m: 1000
    road_class: "SH"
    speed_mph: 45
  # ... collector, local, cul_de_sac

zoning:
  residential:
    proportion: 0.7
    min_parcel_sqm: 500
    # ... commercial, industrial, civic (proportions must sum to 1.0)

addressing:
  scheme: "grid_quadrant"
  quadrant_origin: "center"
  base_interval: 100
  parity: "even_odd"

operational:
  psap_count: 1
  fire_stations: 2
  police_stations: 1
  ems_stations: 2
  hospitals: 1
  response_zones_per_service: 4
```

Full reference for every field: §7 Configuration reference. Tuning advice for
believable towns: [Realism Guide](REALISM_GUIDE.md).

### 3.3 Validate and inspect

```bash
synthgis validate output/my_town.gpkg --config /tmp/my_town.yaml
# → Topology: N errors, N warnings / Schema: N errors, N warnings
```

Tiny test towns (like the 2 km example) commonly report topology/schema
errors from degenerate geometry — that is expected; larger, realistic
extents validate cleaner. To see what you got:

```bash
python tui.py            # menu → 3  Inspect a GeoPackage
# or, in Python:
python - <<'PY'
import pyogrio
print(pyogrio.list_layers("output/my_town.gpkg"))
PY
```

### 3.4 Look at it in QGIS

```bash
qgis output/my_town.gpkg
```

In QGIS: **Layer → Add Layer → Add Vector Layer**, pick the `.gpkg`,
add `RoadCenterLine`, `SiteStructureAddressPoint`, `PsapPolygon`,
`*StationPoint` etc., and style by `RoadClass` / `zone_type`. See
[`docs/QGIS_Training_Guide.md`](docs/QGIS_Training_Guide.md) for a full
walkthrough (loading all layers at once from the Python console,
styling, plugins).

### 3.5 (Optional) Serve it

```bash
synthgis serve-routing output/my_town.gpkg --graph-pickle output/routing_graph.pkl
curl http://localhost:8000/health
curl http://localhost:8000/stats
```

See §6 for endpoints and the LoST service.

---

## 4. The terminal UI (`tui.py`)

For users who would rather drive the CLI from menus than memorize flags,
SynthGIS ships an interactive terminal UI built on Rich (already a core
dependency — nothing extra to install):

```bash
python tui.py              # from the repo root, no install needed
python -m synthgis.tui     # module form
synthgis-tui               # console script, after `pip install -e .`
```

Non-interactive entry points: `python tui.py --version`,
`python tui.py --check` (verifies the TUI + CLI import cleanly — useful
in scripts/CI).

| Key | Action | Wraps |
|-----|--------|-------|
| 1 | Generate a synthetic town | `synthgis generate` (wizard: config, output, seed, 3D, validation, graph/pgRouting/PostGIS/QC options) |
| 2 | Validate a GeoPackage | `synthgis validate` |
| 3 | Inspect a GeoPackage | reads layers/counts directly with pyogrio |
| 4 | Export routing graph pickle | `synthgis export-graph` |
| 5 | Convert buildings to 3D | `synthgis buildings-3d` |
| 6 | Start routing service | `synthgis serve-routing` (blocking; Ctrl+C stops) |
| 7 | Start LoST service | `synthgis serve-lost` (blocking; Ctrl+C stops) |
| 8 | Show CLI help | `synthgis --help` |
| 0 | Quit | — |

Design notes:

- Every action prints the exact command line (`python -m synthgis.cli …`)
  and asks for confirmation before running it; file outputs prompt before
  overwriting.
- Commands run in a **subprocess** — services block that child, not the
  menu, and Ctrl+C returns you to the menu.
- The wizard's defaults match `config/town_spec.yaml` →
  `output/synthetic_town.gpkg`, so `1 → Enter × several → y` is the
  fastest first town.
- The builders behind the menu (`build_generate_argv`, …) are pure
  functions covered by `tests/test_tui.py`.

---

## 5. CLI reference

Verify any time with `synthgis <command> --help`. Summary:

### `synthgis generate`

```
synthgis generate --config/-c PATH --output/-o PATH
    [--seed INT] [--3d | --2d] [--validate | --no-validate]
    [--export-graph PATH] [--pgrouting PATH]
    [--postgis URL [--qc]]
```

| Flag | Effect |
|---|---|
| `--config, -c` | Town spec YAML (**required**) |
| `--output, -o` | Output GeoPackage (**required**) |
| `--seed` | Override the master seed from the YAML |
| `--3d / --2d` | Generate Z-enabled 3D buildings (default 2D) |
| `--validate / --no-validate` | Run topology + schema validation (default on) |
| `--export-graph PATH` | Also write the routing graph pickle (fast `serve-routing` startup + station layers) |
| `--pgrouting PATH` | Also export an SQL script creating `routing_vertices` / `routing_edges` (pgRouting schema; geometries stamped with the town CRS SRID) |
| `--dem PATH` | Terrain-aware generation: flag streets exceeding `terrain.max_grade_pct` and sample per-parcel ground elevation (feeds `--3d` buildings); overrides `terrain.dem_path` |
| `--household-size N` / `--vacancy-rate R` / `--sqm-per-person N` | Assumptions for the population estimate written to the `metadata` layer (`population_estimate`, `population_low/high`, `population_assumptions` JSON) and printed in the summary. Defaults: 2.5 persons/household, 8% vacancy, 40 m²/person |
| `--population-target N` | Generate ≈N residents: dry-run-scales the extent, then calibrates building types/floors to the units-method estimate (within `population.tolerance`); target/achieved/met recorded in `metadata`. Overrides `population.target` in the spec |
| `--postgis URL` | Also load all layers into PostGIS |
| `--qc` | With `--postgis`, run the NENA QC checks afterwards and print the report |

### `synthgis validate`

```
synthgis validate INPUT.gpkg [--config PATH] [--postgis URL]
    [--esda [--esda-layer LAYER] [--esda-variable VAR]]
    [--raster-check [--dem PATH]]
```

Offline topology + schema checks against the GeoPackage; `--config`
adds spec-aware checks and `--postgis` runs the NENA QC SQL checks
against a loaded database. `--esda` adds a global Moran's I morphology
check (default: `RoadCenterLine` geometry length; `--esda-variable`
takes a numeric column). `--raster-check` loads a DEM (`--dem`, or
`terrain.dem_path` from `--config`), reports slope stats, and counts
`RoadCenterLine` segments flagged `exceeds_max_grade`.

### `synthgis population INPUT.gpkg [--household-size N] [--vacancy-rate R] [--sqm-per-person N] [--layer LAYER] [--json]`

Estimates population for an existing town from its buildings — SynthGIS
generates buildings, not people, so this is a documented estimate, not
a generated field. Units method: nominal dwelling units from
`building_type`/`floors` (house/townhouse 1, duplex 2, apartment 4 per
floor) × (1 − vacancy) × household size. Cross-checked against
residential gross floor area ÷ m²-per-person; the reported range is
the envelope of both methods' sensitivity bands. Daytime population
(non-residential floor area ÷ employee density, plus `SchoolPolygon`
`Students` when present) is reported separately. Estimate any town
with e.g. `synthgis population output/my_town.gpkg` (or `--json` for
machine-readable output). `generate` runs the same estimator on every
town and records the result + assumptions in the `metadata` layer.

### `synthgis export-graph INPUT.gpkg --output/-o PATH`

Builds the NetworkX routing graph from an existing GeoPackage's
`RoadCenterLine` and pickles it (plus station layers) for fast service
startup. Equivalent to generating with `--export-graph`, minus generation.

### `synthgis buildings-3d INPUT.gpkg --output/-o PATH [--dem PATH] [--config/-c PATH] [--seed N]`

Converts an existing town's 2D `BuildingFootprint` layer (exported by
`generate`, along with `Parcel`) to a Z-enabled `Building3D` layer.
`--dem` samples a GeoTIFF for ground elevation. Spec resolution:
`--config` if given, else `config/town_spec.yaml` (repo root), else a
minimal spec built from the GeoPackage `metadata` layer. Seed
resolution: `--seed`, else the `master_seed` recorded in `metadata`.
Roof/floor-height choices honor the spec's `buildings_3d:` block.

### `synthgis serve-routing GPKG [--host] [--port/-p 8000] [--graph-pickle PATH]`
### `synthgis serve-lost GPKG [--host] [--port/-p 8001]`

See §6.

### `synthgis version` / `synthgis nena-report`

`version` prints the package version. `nena-report --schema YAML
--output XLSX` reads a NENA flatfile schema YAML (e.g.
`config/nena_schema_v3.yaml`) and writes an Excel workbook: a Summary
sheet (layer/field counts) plus one sheet per layer with
field/type/length/required/domain/description.

---

## 6. Services: routing & LoST

Both services are FastAPI apps. Install the service deps via the core
install or the `[services]` extra (`fastapi`, `uvicorn`, `lxml`).

### Routing service

```bash
# Fastest: reuse the pickle written at generation time
synthgis serve-routing output/my_town.gpkg \
    --graph-pickle output/routing_graph.pkl --port 8000

# Or build the graph from the GeoPackage at startup
synthgis serve-routing output/my_town.gpkg
```

| Endpoint | Method | Purpose |
|---|---|---|
| `/health` | GET | Liveness + graph node/edge counts + loaded stations |
| `/stats` | GET | Nodes, edges, total km, connected components, `is_connected` |
| `/route` | POST | Shortest path; body `{"origin":{"x":…,"y":…},"destination":{…},"weight":"travel_time"\|"length"}` → GeoJSON path, distance, time |
| `/isochrone` | POST | Nodes reachable within `max_time_seconds` (+ convex-hull polygon) |
| `/nearest` | POST | Nearest fire/police/ems/hospital facilities to a point |
| `/graph/load`, `/graph/save`, `/graph/load_pickle` | POST | Hot-swap / persist the in-memory graph |

Coordinates are in the **projected CRS of the town** (e.g. EPSG:3857
metres, or EPSG:2263 feet for the shipped example). Example against the
default-feet town:

```bash
curl -X POST http://localhost:8000/route \
  -H "Content-Type: application/json" \
  -d '{"origin": {"x": 950000, "y": 200000},
       "destination": {"x": 1000000, "y": 250000}}'
```

Expect `{"detail":"No path found between points"}` if your test town's
graph is disconnected (check `/stats` → `connected_components`) —
tiny extents often are.

### LoST service (RFC 5222)

```bash
synthgis serve-lost output/my_town.gpkg --port 8001
curl http://localhost:8001/lost/health
```

`POST /lost/findService` accepts a LoST `findService` XML document
(service boundary + location) and returns the matching service URN /
boundary as XML, using the town's `PsapPolygon` / `FirePolygon` /
`PolicePolygon` / `EmsPolygon` layers.

---

## 7. Configuration reference

One YAML file (`TownSpec`, validated by Pydantic at load — invalid
values fail fast with a clear error). Copy `config/town_spec.yaml` and
edit. Fields below match `src/synthgis/config.py` exactly.

### `metadata`

| Field | Default | Notes |
|---|---|---|
| `name` | `"Synthville"` | Town name (metadata layer) |
| `state` | `"SY"` | Fictional USPS code stamped on features |
| `county` | `"Synthetic County"` | |
| `municipality` | `"Synthville"` | Station names/addresses derive from this |
| `nguid_domain` | `"synthgis.local"` | **Must stay fictional** (`.local`, `.test`, …) |
| `disclaimer` | `"SYNTHETIC DATA - NOT FOR OPERATIONAL USE"` | Stamped on every feature |
| `license` | `"CC-BY-4.0"` | |

### `crs` — `projected` (generation, default `EPSG:2263`) and
`geographic` (export reference, default `EPSG:4326`). Both must be
`EPSG:…` codes. **Units of the projected CRS should match your
`spacing_m` intent** — see the Realism Guide §2.

### `extent` — `minx/maxx/miny/maxy` in projected-CRS units (required,
no defaults). Together with `crs` this defines town size.

### `seed` — integer master seed; `null` = draw a fresh random seed per
run (the seed actually used is printed and stored in the `metadata`
layer, so any run stays reproducible after the fact).

### `street_hierarchy` — four levels, each with:

| Field | Rules | Notes |
|---|---|---|
| `target_length_km` | ≥ 0 | **Advisory only today** — the generator lays out streets by `spacing_m`, not by target length. Keep it as documentation of intent. |
| `spacing_m` | > 0 (CRS units!) | The real density lever: typical spacing of parallel streets at this level |
| `road_class` | `I, US, SH, CO, LO, PV, RA` | NENA RoadClass domain |
| `speed_mph` | 5–80 | Stamped on segments; drives routing travel times |
| `lanes` | 1–6 (default 2) | Recorded attribute |
| `divided` | bool | Recorded attribute |

Levels: `arterial`, `collector`, `local`, `cul_de_sac`. Cul-de-sac
placement inside blocks is currently simplified (see Realism Guide §5).

### `zoning` — `residential`, `commercial`, `industrial`, `civic`, each:

| Field | Rules |
|---|---|
| `proportion` | 0–1; **all four must sum to 1.0** (validated) |
| `min_parcel_sqm` / `max_parcel_sqm` | > 0, max > min |
| `setback_m` | ≥ 0 |
| `building_coverage` | 0–1, footprint share of parcel |
| `floors` | non-empty list, e.g. `[1, 2]` = random 1–2 floors |
| `building_type_weights` | optional map type→relative weight, e.g. residential `{house: 6, townhouse: 2, duplex: 1, apartment: 1}` (single-family suburb) or `{apartment: 8, house: 1, duplex: 1, townhouse: 1}` (dense core). Null/absent = uniform over the zone's default pool (`house/duplex/apartment/townhouse`, `retail/office/restaurant/strip_mall`, …) |

### `hydrology` — `enabled` (default true), `stream_count` (0–5),
`min_width_m`, `max_width_m`.

### `addressing`

| Field | Values |
|---|---|
| `scheme` | `grid_quadrant` (default), `mile_marker`, `sequential` |
| `quadrant_origin` | `center`, `sw`, `nw`, `se`, `ne` |
| `base_interval` | 10–1000 (default 100 addresses per block face) |
| `parity` | `even_odd` (default), `all_even`, `all_odd` |

> Wired into generation: ranges are assigned sequentially per street
> name honoring `parity`/`base_interval`/`quadrant_origin`, and SSAP
> house numbers are drawn from the ranges of the nearest centerline.

### `operational`

`psap_count` (1–5), `fire_stations`, `police_stations`, `ems_stations`
(1–10 each), `hospitals` (1–5), `response_zones_per_service` (1–20),
and `schools` (`enabled`, `count_per_zone` 0–10, `min_students`,
`max_students`).

### `output` — `geopackage` and `postgis_dump` default paths,
`include_metadata_layer` (default true).

### `mixed_use` — retail base + apartments above

`mixed_use: {enabled, share, commercial_floors, residential_floors}`.
With `enabled: true`, a fraction `share` of commercial-zone buildings
becomes `building_type="mixed_use"`: `commercial_floors` retail floors
at grade plus a random choice from `residential_floors` above. The
building keeps `zone_type="commercial"`; `mixed_use`,
`residential_floors` and `commercial_floors` columns record the split.
Population counting uses only the residential part; daytime employment
only the retail part; 3D extrusion gives the retail base a taller
floor height. SSAP sub-addresses mint ground-floor suites plus
upper-floor apartment units.

### `features` — university / industrial park / corporate campus …

`features:` is a list of `{type, name, enabled, count, area_sqm,
building_count, floors, students, employees}`. Types: `university`,
`industrial_park`, `corporate_campus`, `business_park`,
`research_park`, `hospital_campus`, `shopping_center`, `county_seat`,
`civic_center` (defaults per
type in `synthgis.features.FEATURE_PROFILES`). Each instance claims a
contiguous cluster of whole street blocks (≈`area_sqm`, or derived
from `building_count` × per-type default), places its buildings on a
jittered grid inside, and stamps them with `feature_type`,
`feature_name`, `SiteName`. The site appears as one `Parcel` row;
consumed blocks get no normal subdivided parcels/buildings.
`students`/`employees` spread daytime occupancy over the feature's
buildings (dormitories house students; their beds count toward
resident population at 20 beds/floor).

```yaml
features:
  - type: university
    name: "Featureville University"
    area_sqm: 300000
    building_count: 18
    students: 12000
  - type: industrial_park
    area_sqm: 500000
  - type: corporate_campus
    employees: 5000
```

### `population` — generate to an approximate population

`population: {target, tolerance, auto_scale_extent}` (or
`--population-target N`). With `auto_scale_extent`, `generate` first
dry-runs streets→blocks→parcels→buildings from a fresh seed copy,
estimates population, and scales the extent (aspect preserved, linear
factor capped 0.2–5×); the real pipeline then replays from the same
master seed and finally calibrates buildings (trim/add floors,
upgrade/downgrade types, drop surplus houses — feature buildings are
protected) until the units-method estimate is within `tolerance`
(default 15%) of the target. Metadata records `population_target`,
`population_target_met`, `extent_scale_factor` and the calibration
actions. If even the fully-densified stock cannot reach the target,
`population_target_met=false` — widen the extent or raise floors.

### `terrain`, `h3`, `buildings_3d`, `services`

These blocks are in the schema (`TerrainConfig`, `H3Config`,
`Buildings3DConfig`, `ServicesConfig`):

- `terrain: {dem_path, max_grade_pct}` — wired: `generate` (or `--dem`)
  flags over-grade streets and samples parcel elevation. Reserved
  (parsed, not yet wired): `derive_hydrology_from_dem`,
  `flow_accum_threshold`, `slope_threshold_deg`.
- `h3: {enabled, resolution, zones_as_h3}` — wired: exports
  `Fire/Police/EmsZoneH3Polygon` layers. Reserved: `isochrones_as_h3`.
- `buildings_3d: {enabled, floor_height_m, roof_type_by_zone,
  roof_pitch_deg, eaves_overhang_m, include_interior}` — wired:
  `enabled` turns on 3D like `--3d`; the rest shape extrusion.
- `services: {routing/lost: {enabled, host, port}}` — parsed/validated;
  the `serve-*` CLI flags remain authoritative today.

---

## 8. How generation works

Pipeline (`synthgis generate`, also the TUI's action 1):

1. **Boundaries** — provisioning extent + PSAP/fire/police/EMS service
   polygons (Voronoi-style partitions)
2. **Street network** — arterial backbone (perturbed grid + organic
   PySGN connections) → collectors → local streets subdivided per block
   → topology cleanup (split/snap/validate)
3. **Blocks & zoning** — polygonized blocks; commercial favoured along
   arterial corridors, then proportion-based assignment
4. **Parcels** — recursive block subdivision per zone parcel-size rules
5. **Buildings** — footprints inset by setback/coverage; optional `--3d`
   extrusion (flat/gabled/hipped roofs by zone, Z-enabled)
6. **Address points** — site/structure points from buildings
7. **Operational** — stations near arterials, Voronoi response zones,
   run cards (exported as points at zone centroids)
8. **Routing graph** — directed NetworkX graph, travel-time weights
   from speed limits (+ simple turn penalties); optional pickle/SQL dump
9. **Schools** — polygons placed in fire zones context
10. **Export** — GeoPackage (+ optional PostGIS load), validation report,
    feature-count summary

**Reproducibility.** Each stage draws from its own RNG substream derived
from the master seed (`SeedState`, e.g. `streets.local`,
`parcels.zoning`). Same spec + same seed ⇒ identical output; the master
seed and substreams are stored in the GeoPackage `metadata` layer.
Change the seed to get a sibling town; change one spec knob to town
that knob (other stages' randomness is unaffected by *code* changes in
a sibling stage — see `src/synthgis/seeding.py`).

**NGUIDs** follow NENA form
`urn:emergency:uid:gid:{nguid_domain}:{layer}-{id:06d}`
(e.g. `urn:emergency:uid:gid:synthgis.local:rcl-000042`).

### Output layers

Written in NENA order (see `src/synthgis/export/geopackage.py`):

| Group | Layers |
|---|---|
| Required | `RoadCenterLine`, `SiteStructureAddressPoint`, `PsapPolygon`, `FirePolygon`, `PolicePolygon`, `EmsPolygon`, `ProvisioningPolygon` |
| Strongly recommended / operational | `Fire/Police/EmsStationPoint`, `HospitalPoint`, `Fire/Police/EmsZonePolygon`, `Fire/Police/EmsRunCard`, `SchoolPolygon` |
| Recommended (when generated) | `RailroadCenterLine`, `HydrologyLine/Polygon`, `LocationMarkerPoint`, `DistanceMarkerPoint`, `SiteStructureAddressPolygon`, `CoastGuardPolygon`, `PoisonControlPolygon`, `A1–A5Polygon` |
| 3D (with `--3d`) | `Building3D` (Z-enabled) |
| Always | `metadata` (key/value: standard, generator version, master seed + substreams, town/extent facts, feature counts) |

Empty layers are skipped at export, so a small town may legitimately
have fewer layers than this table.

---

## 9. Working with the output

### QGIS

**Layer → Add Layer → Add Vector Layer** → select the `.gpkg` → add
layers. Style `RoadCenterLine` by `RoadClass`/`SpeedLimit`, zones by
`ZoneNum`, and use the attribute table (`NGUID`, `St_Name`, `St_PosTyp`,
…) to sanity-check records. Full tutorial:
[`docs/QGIS_Training_Guide.md`](docs/QGIS_Training_Guide.md).

### GeoPandas (quick inspection)

```python
import geopandas as gpd, pyogrio

layers = pyogrio.list_layers("output/my_town.gpkg")
roads = gpd.read_file("output/my_town.gpkg", layer="RoadCenterLine")
print(roads.groupby("RoadClass")["geometry"].apply(lambda s: s.length.sum() / 1000))
stations = gpd.read_file("output/my_town.gpkg", layer="FireStationPoint")
```

### SynthCCD / custom loaders

SynthGIS GeoPackage output is designed to be consumed directly by
SynthCCD for incident simulation, dispatch modeling, and CAD testing.
A minimal loader:

```python
import geopandas as gpd
from shapely.geometry import Point, LineString
import networkx as nx
import pickle


class SynthGISLoader:
    """Loader for SynthGIS synthetic town data in SynthCCD."""

    def __init__(self, gpkg_path: str, graph_pickle_path: str = None):
        self.gpkg = gpkg_path
        self.graph_pickle_path = graph_pickle_path
        self._graph = None

    def road_network(self) -> gpd.GeoDataFrame:
        return gpd.read_file(self.gpkg, layer="RoadCenterLine")

    def address_points(self) -> gpd.GeoDataFrame:
        return gpd.read_file(self.gpkg, layer="SiteStructureAddressPoint")

    def service_boundaries(self, service: str) -> gpd.GeoDataFrame:
        layer = {
            "psap": "PsapPolygon",
            "fire": "FirePolygon",
            "police": "PolicePolygon",
            "ems": "EmsPolygon",
            "provisioning": "ProvisioningPolygon",
        }[service]
        return gpd.read_file(self.gpkg, layer=layer)

    def stations(self, service: str = None) -> gpd.GeoDataFrame:
        layer = {
            "fire": "FireStationPoint",
            "police": "PoliceStationPoint",
            "ems": "EmsStationPoint",
            "hospital": "HospitalPoint",
        }[service]
        return gpd.read_file(self.gpkg, layer=layer)

    def zones(self, service: str) -> gpd.GeoDataFrame:
        layer = {
            "fire": "FireZonePolygon",
            "police": "PoliceZonePolygon",
            "ems": "EmsZonePolygon",
        }[service]
        return gpd.read_file(self.gpkg, layer=layer)

    def run_cards(self, service: str) -> gpd.GeoDataFrame:
        layer = {
            "fire": "FireRunCard",
            "police": "PoliceRunCard",
            "ems": "EmsRunCard",
        }[service]
        return gpd.read_file(self.gpkg, layer=layer)

    def route(self, from_pt: Point, to_pt: Point, weight: str = "travel_time") -> LineString:
        if self._graph is None:
            with open(self.graph_pickle_path, "rb") as f:
                self._graph = pickle.load(f)["graph"]
        origin_node = self._nearest_node(from_pt)
        dest_node = self._nearest_node(to_pt)
        try:
            path = nx.shortest_path(self._graph, origin_node, dest_node, weight=weight)
            return LineString(path)
        except nx.NetworkXNoPath:
            raise ValueError(f"No path found between {from_pt} and {to_pt}")

    def _nearest_node(self, point: Point):
        min_dist, nearest = float("inf"), None
        for node in self._graph.nodes():
            dist = (node[0] - point.x) ** 2 + (node[1] - point.y) ** 2
            if dist < min_dist:
                min_dist, nearest = dist, node
        return nearest
```

#### Data exchange format (GeoPackage layers)

| Layer | Geometry | Key fields | Use in SynthCCD |
|---|---|---|---|
| `RoadCenterLine` | LineString | NGUID, St_Name, FromAddr_L/R, ToAddr_L/R, Parity_L/R, SpeedLimit, RoadClass | Routing graph, address geocoding |
| `SiteStructureAddressPoint` | Point | NGUID, AddNum, St_Name, PlaceType, Placement, Building, Floor, Unit | Incident location generation, address validation |
| `PsapPolygon` | Polygon | NGUID, Name, ServiceURN, ServiceNum | PSAP dispatch boundary |
| `FirePolygon` | Polygon | NGUID, Name, ServiceURN, ServiceNum | Fire response boundary |
| `PolicePolygon` | Polygon | NGUID, Name, ServiceURN, ServiceNum | Police response boundary |
| `EmsPolygon` | Polygon | NGUID, Name, ServiceURN, ServiceNum | EMS response boundary |
| `FireStationPoint` | Point | NGUID, StationName, StationNum, ServiceType, Apparatus | Fire station locations, dispatch |
| `PoliceStationPoint` | Point | NGUID, StationName, StationNum, ServiceType, Apparatus | Police station locations |
| `EmsStationPoint` | Point | NGUID, StationName, StationNum, ServiceType, Apparatus | EMS station locations |
| `HospitalPoint` | Point | NGUID, HospitalName, HospitalType, TraumaLevel, ED, Helipad | Hospital destinations |
| `FireZonePolygon` | Polygon | NGUID, ZoneName, ZoneNum, StationID, ServiceType | Fire response zones |
| `PoliceZonePolygon` | Polygon | NGUID, ZoneName, ZoneNum, StationID, ServiceType | Police response zones |
| `EmsZonePolygon` | Polygon | NGUID, ZoneName, ZoneNum, StationID, ServiceType | EMS response zones |
| `FireRunCard` | Polygonless | NGUID, ZoneID, AlarmLevel, Apparatus, StationID, Order | Fire dispatch rules |
| `PoliceRunCard` | Polygonless | NGUID, ZoneID, AlarmLevel, Apparatus, StationID, Order | Police dispatch rules |
| `EmsRunCard` | Polygonless | NGUID, ZoneID, AlarmLevel, Apparatus, StationID, Order | EMS dispatch rules |

Empty layers are skipped at export, so a small town may have fewer layers.

#### Example usage (incident generation)

```python
from synthccd.synthgis_loader import SynthGISLoader

loader = SynthGISLoader("output/synthetic_town.gpkg", "output/routing_graph.pkl")

# Pick a random address for the incident
address_points = loader.address_points()
incident = address_points.sample(n=1).iloc[0]
location = incident.geometry

# Dispatch: nearest fire station, its zone, route
stations = loader.stations("fire")
station = stations.iloc[(stations.geometry.distance(location)).argmin()]
zone = loader.zones("fire")
zone = zone[zone.geometry.contains(location)].iloc[0]
route = loader.route(station.geometry, location, weight="travel_time")

incident_record = {
    "address_number": incident["AddNum"],
    "street_name": incident["St_Name"],
    "location": location,
    "nearest_station": station["StationName"],
    "response_zone": zone["ZoneName"],
    "route_geometry": route,
}
```

For routing in-process, prefer the exported pickle or the routing
service (§6) over rebuilding graphs from centerlines yourself.

### PostGIS & pgRouting

```bash
synthgis generate -c spec.yaml -o town.gpkg \
    --postgis postgresql://user:pass@host:5432/dbname --qc
```

`--pgrouting routing.sql` writes `CREATE TABLE`/`INSERT` statements
for `routing_vertices`/`routing_edges`, stamped with your town's
projected-CRS SRID (parsed from `crs.projected`, defaulting to 3857).

---

## 10. Validation

Three levels, cheapest first:

1. **Built-in (every `generate` by default, `--validate`):** offline
   topology (geometry validity, zero-length segments, duplicate NGUIDs,
   boundary gaps/overlaps, split-at-boundary checks, …) and schema
   compliance (required fields, domain values, ranges). Reports error/
   warning counts; generation exports regardless — treat failures as a
   to-do list, not a crash.
2. **Standalone re-check:** `synthgis validate town.gpkg [--config …]`
   (§5) — ideal in CI after loading a fixture `.gpkg`.
3. **NENA QC (PostGIS):** `generate --postgis … --qc` or
   `validate … --postgis …` runs the SQL QC suite
   (`rcl_geometry_valid`, `ssap_geometry_valid`, `rcl_duplicate_nguid`,
   `ssap_near_street`, `boundary_service_within_provisioning`,
   `rcl_split_at_boundaries`, …) defined in
   `src/synthgis/validation/qc_sql.py`.

**Morphology / ESDA (`validate --esda`, or the Python API for local
statistics):**

```python
import geopandas as gpd
from synthgis.validation.morphology import validate_morphology

parcels = gpd.read_file("output/my_town.gpkg", layer="Parcel")
result = validate_morphology(parcels, variable="area_sqm", benchmark_I=0.35)
print(result)  # global Moran's I (+ LISA / Getis-Ord via MorphologyValidator)
```

Use this in the realism loop (Realism Guide §10): compare Moran's I /
cluster patterns against a real city's benchmark before trusting a spec.

---

## 11. Python library API

```python
from synthgis import TownSpec, SeedState
from synthgis.config import load_town_spec

spec = load_town_spec("config/town_spec.yaml")
print(spec.seed, spec.extent.area_sqkm)

seeds = SeedState.from_master(spec.seed)          # deterministic substreams
rng = seeds.rng("streets.local")                  # per-module Generator
```

**Tweaking a spec programmatically** (e.g. seed sweeps): mutate a
`TownSpec` and write it with `spec.to_yaml(path)` (JSON-mode dump, so
enums round-trip through `load_town_spec`):

```python
from synthgis.config import load_town_spec

spec = load_town_spec("config/town_spec.yaml")
spec.seed = 1234
spec.street_hierarchy.local.spacing_m = 180
spec.to_yaml("spec_1234.yaml")   # round-trips through load_town_spec
```

Building blocks are importable stage by stage
(`synthgis.boundaries`, `synthgis.streets.generator`,
`synthgis.parcels.*`, `synthgis.buildings`,
`synthgis.address_points`, `synthgis.operational`,
`synthgis.routing`, `synthgis.validation.*`,
`synthgis.terrain.TerrainModel`, `synthgis.h3_index.H3Indexer`) — see
[`EXTENDING.md`](EXTENDING.md) for the developer tour.

---

## 12. Notebooks

Exploratory companions in `notebooks/` (run with the `dev` extra for
Jupyter):

| Notebook | Covers |
|---|---|
| `01_town_generation.ipynb` | End-to-end generation from a spec |
| `02_morphology_analysis.ipynb` | ESDA / spatial-structure analysis |
| `02_validation_and_qc.ipynb` | Validation + QC workflows |
| `04_synthccd_integration.ipynb` | Consuming a `.gpkg` from SynthCCD |
| `05_3d_buildings.ipynb` | 3D building generation |

---

## 13. Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `Zoning proportions must sum to 1.0` | Your four `proportion` values don't add up (tolerance 0.001). Adjust residential/commercial/industrial/civic. |
| `CRS must be EPSG code` | `crs.projected`/`geographic` must look like `EPSG:3857`, not a bare number or proj string. |
| Town looks like a dense waffle / streets far too close | CRS-units mismatch: `spacing_m` is in **CRS units**. Feet CRS ⇒ convert (800 m ≈ 2625 ft) or switch to a metre CRS. Realism Guide §2. |
| `Validation FAILED: N topology errors…` on a small test town | Expected for tiny/degenerate extents. Grow the extent, or inspect the report — generation still exports the GeoPackage. |
| Routing service: `"No path found between points"`, `/stats` shows many components | Graph disconnected (common in tiny towns). Check `/stats` `connected_components`/`is_connected`; enlarge/regularize spacing. |
| `synthgis-tui: command not found` after editing `pyproject.toml` | Reinstall so the new entry point registers: `uv pip install -e . --no-deps` (or just use `python tui.py`). |
| PostGIS load fails on connect | Install the driver extra: `uv pip install -e ".[postgis]"`; check URL (`postgresql://user:pass@host:5432/db`). |
| Services won't start (address in use) | Pick another `--port` (routing default 8000, LoST 8001). |
| Same seed, slightly different town after code edits | Expected if you edited generator code — substreams isolate *stages*, not versions. Pin the package version with the fixture. |
| Reproducing someone else's town returns different counts | Compare the `metadata` layer (master seed, substreams, spec facts) and your spec diff first; then check package version. |

---

## 14. Known limitations

Documented so you don't build on sand:

- **Terrain doesn't re-route streets.** With `--dem` (or
  `terrain.dem_path`), `generate` flags segments exceeding
  `terrain.max_grade_pct` (`exceeds_max_grade` on `RoadCenterLine`) and
  samples parcel ground elevation for 3D buildings — it does not bend
  the street layout around slopes. `terrain.derive_hydrology_from_dem`
  and `slope_threshold_deg` are parsed but not yet wired.
- **`services:` block is parsed but not authoritative** — use the
  `serve-*` CLI flags for host/port today. `h3.isochrones_as_h3` is
  likewise reserved.
- **Address numbering is sequential, not geodetic.** Ranges are real
  now (assigned per street name honoring parity/base interval), and
  SSAP numbers are drawn from the nearest centerline's ranges — but
  numbering does not follow true distance-from-origin geocoding.
- **`target_length_km`** and cul-de-sac placement are advisory/
  simplified; `spacing_m` drives street layout (Realism Guide §3, §5).
- **Exported authoring layers.** `generate` also writes `Parcel` and
  `BuildingFootprint` (plus `Building3D` with `--3d`) so
  `buildings-3d`, DEM and ESDA workflows can consume them; NENA
  consumers can ignore those extra layers.
- **Run cards are points** at zone centroids (their dispatch logic is
  tabular in the Python API).

---

## Appendix A: Layer & Field Reference (GeoPackage)

Every `generate` run writes a single `.gpkg` with the layers below.
**Required NENA layers** (`RoadCenterLine`, `SiteStructureAddressPoint`,
`PsapPolygon`, `FirePolygon`, `PolicePolygon`, `EmsPolygon`,
`ProvisioningPolygon`, `SchoolPolygon`, station/zone/run-card layers)
use **full NENA/CLDXF field names** (e.g. `St_Name`, `FromAddr_L`,
`AddNum`, `PlaceType`, `NGUID`).

**Authoring / SynthGIS-extension layers** (`Parcel`, `BuildingFootprint`,
`Building3D`, H3 layers, `metadata`) use **lowercase snake_case** field
names (e.g. `parcel_id`, `building_type`, `residential_floors`). This
is a deliberate choice — the authoring layers feed downstream tools
(`buildings-3d`, DEM/ESDA workflows) and lowercase is more ergonomic in
Python/GeoPandas.

All layers carry the common metadata fields `State`, `County`,
`Inc_Muni`, `DateUpdate`, `DataSource=SYNTHETIC`,
`Disclaimer=NOT FOR OPERATIONAL USE` plus a NENA-format `NGUID`
(`urn:emergency:uid:gid:{domain}:{id}`) on the NENA layers.

---

### Opening the GeoPackage in QGIS

1. **Layer → Add Layer → Add Vector Layer…** (or press `Ctrl+Shift+V`)
2. **Source Type**: `File` (default)
3. **Vector Dataset(s)**: click `…` → browse to your `output/*.gpkg`
4. Click **Add** → QGIS opens a **Select Vector Layers to Add** dialog listing all 24 layers
5. Select the layers you want (hold `Ctrl`/`Shift` for multi-select) → **OK**

**Tip:** Drag-and-drop the `.gpkg` file from your file manager directly onto the QGIS map canvas — it opens the same layer-selection dialog.

**Alternative (DB Manager):**
- **Database → DB Manager → GeoPackage** → connect to the `.gpkg` → right-click any layer → **Add to Canvas**
- Lets you run SQL queries (see recipes in §A.5) before loading.

---

### A.1 NENA Layers Written by SynthGIS

SynthGIS generates a subset of NENA-STA-006.3 layers. The following are **always written**:

#### `RoadCenterLine` — LineString
Street centerlines with address ranges and routing attributes.

| Field | Type | Domain / Notes |
|-------|------|----------------|
| `NGUID` | String | Primary key |
| `St_PreMod` | String | Street name prefix modifier (e.g. "Old") |
| `St_PreDir` | String | Prefix direction (N, S, E, W, NE, NW, SE, SW) |
| `St_PreTyp` | String | Prefix type (e.g. "Old" in "Old County Rd") |
| `St_PreTypSep` | String | Separator (e.g. " " in "Old County") |
| `St_Name` | String | **Base street name** (e.g. "Main", "Elm") |
| `St_PosTyp` | String | Suffix type (St, Ave, Blvd, Rd, Dr, Ln, Ct, Pl, Way, Pkwy, Cir, Trl, etc.) |
| `St_PosDir` | String | Suffix direction |
| `St_PosMod` | String | Suffix modifier (e.g. "Extended") |
| `RoadClass` | String | `I`=Interstate, `US`=US Hwy, `SH`=State Hwy, `CO`=County, `LO`=Local, `PV`=Private, `RA`=Ramp |
| `SpeedLimit` | Integer | mph |
| `Lanes` | Integer | Total through lanes |
| `Divided` | Boolean | Median-divided |
| `OneWay` | String | `B`=both, `FT`=from-to, `TF`=to-from |
| `FromAddr_L` | Integer | Left-side **from** address number (low) |
| `ToAddr_L` | Integer | Left-side **to** address number (high) |
| `FromAddr_R` | Integer | Right-side **from** address number (low) |
| `ToAddr_R` | Integer | Right-side **to** address number (high) |
| `Parity_L` | String | Left parity: `E`=even, `O`=odd, `B`=both, `Z`=zero |
| `Parity_R` | String | Right parity |
| `exceeds_max_grade` | Boolean | True if segment grade > `terrain.max_grade_pct` (only with `--dem`) |

**QGIS styling tips:**
- Categorized → `RoadClass`: `I/US/SH`=red (2.0), `CO`=orange (1.5), `LO`=gray (0.8), `PV`=light gray (0.5), dashed for cul-de-sac (`St_PosTyp`=`Ct`/`Pl`/`Cir`)
- Labels → `St_Name` || ' ' || `St_PosTyp`, curved placement
- Show ranges: label expression `'L: ' || "FromAddr_L" || '-' || "ToAddr_L" || '\nR: ' || "FromAddr_R" || '-' || "ToAddr_R"`

---

#### `SiteStructureAddressPoint` — Point
CLDXF Site/Structure Address Points (SSAP). One row per addressable
location (structure entrance, unit, suite, building centroid).

| Field | Type | Domain / Notes |
|-------|------|----------------|
| `NGUID` | String | Primary key |
| `AddNum` | Integer | Address number (house number) |
| `AddNumSuf` | String | Suffix (e.g. "A", "B", "1/2") |
| `St_PreDir` | String | Prefix direction |
| `St_PreTyp` | String | Prefix type |
| `St_Name` | String | **Base street name** (matches `RoadCenterLine.St_Name`) |
| `St_PosTyp` | String | Suffix type |
| `St_PosDir` | String | Suffix direction |
| `SiteName` | String | Site/building name (e.g. "Featureville University", "Acme Corporate Campus") |
| `Building` | String | Building identifier (e.g. "Bldg A", "1") |
| `Floor` | String | Floor/level (e.g. "1", "2", "B", "M") |
| `Unit` | String | Unit/suite number (e.g. "101", "Suite 200") |
| `Room` | String | Room number (government/office) |
| `Seat` | String | Seat/workstation (rare) |
| `PlaceType` | String | `S`=Site, `ST`=Structure, `B`=Building, `U`=Unit |
| `Placement` | String | `CEN`=centroid, `ENT`=entrance, `STR`=structure, `PAR`=parcel |
| `Parity` | String | `E`=even, `O`=odd, `B`=both, `Z`=zero |
| `BuildingNGUID` | String | FK → `BuildingFootprint.NGUID` (when address falls on a building) |
| `ESN` | String | Emergency Service Number |
| `PostCode` | String | ZIP / postcode (synthetic) |
| `Uninc_Comm` | String | Unincorporated community name |

**QGIS styling tips:**
- Categorized → `PlaceType`: `U` (unit) = small square, `ST`/`B` (structure) = larger circle, `S` (site) = triangle
- Labels → `"AddNum" || coalesce(' ' || "AddNumSuf", '') || ' ' || "St_Name" || ' ' || "St_PosTyp" || coalesce(' ' || "Unit", '')`
- Filter one street: `"St_Name" = 'Main' AND "St_PosTyp" = 'St'`
- Join to buildings: Layer Properties → Joins → `BuildingNGUID` = `BuildingFootprint.NGUID`

---

#### `PsapPolygon` — Polygon
Public Safety Answering Point boundaries (9-1-1 call routing).

| Field | Type | Notes |
|-------|------|-------|
| `NGUID` | String | PK |
| `Name` | String | PSAP name |
| `ServiceURN` | String | `urn:service:sos` |
| `ServiceNum` | String | 911 |
| `State`, `County`, `Inc_Muni` | String | Jurisdiction |

---

#### `FirePolygon`, `PolicePolygon`, `EmsPolygon` — Polygon
Service-area polygons for fire, police, EMS dispatch.

| Field | Type | Notes |
|-------|------|-------|
| `NGUID` | String | PK |
| `Name` | String | Service area name |
| `ServiceURN` | String | `urn:service:sos.fire` / `police` / `ems` |
| `ServiceNum` | String | Dispatch phone |
| `State`, `County`, `Inc_Muni` | String | Jurisdiction |

---

#### `ProvisioningPolygon` — Polygon
GIS data provisioning boundary (exchange area).

| Field | Type | Notes |
|-------|------|-------|
| `NGUID` | String | PK |
| `Name` | String | Provisioning area name |
| `ServiceURN` | String | `urn:service:sos.provisioning` |
| `State`, `County` | String | Jurisdiction |

---

### A.1.9 NENA Layers NOT Generated by SynthGIS (reserved in layer order)

The following layers are defined in NENA-STA-006.3 and appear in the
exporter's `NENA_LAYER_ORDER` but are **not currently generated** by
SynthGIS (they remain empty/absent in the GeoPackage):

- `CoastGuardPolygon`, `PoisonControlPolygon`
- `A1Polygon`–`A5Polygon` (additional service boundaries)
- `RailroadCenterLine`, `HydrologyLine`, `HydrologyPolygon`
- `LocationMarkerPoint`, `DistanceMarkerPoint`, `SiteStructureAddressPolygon`

These are reserved for future implementation or for users to populate
post-generation.

---

### A.2 Authoring Layers (always written)

#### `Parcel` — MultiPolygon
Subdivided lots (one per parcel). Feature-site parcels (university,
industrial park, etc.) have `feature_type` / `feature_name` set.

| Field | Type | Notes |
|-------|------|-------|
| `parcel_id` | Integer | Sequential parcel ID (PK within layer) |
| `source_block_area` | Real | Parent block area m² |
| `setback_m` | Real | Zone setback used |
| `zone_type` | String | `residential`, `commercial`, `industrial`, `civic` |
| `block_id` | Integer | Source block index |
| `parcel_area` | Real | Parcel area m² |
| `parcel_perimeter` | Real | Parcel perimeter m |
| `feature_type` | String | `university`, `industrial_park`, … (NULL for normal) |
| `feature_name` | String | e.g. "Featureville University" |
| `dem_mean` | Real | Mean DEM elevation (if `--dem`) |
| `ground_elevation` | Real | Ground elevation at parcel centroid |

---

#### `BuildingFootprint` — Polygon
2D building footprints. One per building (feature-site buildings included).

| Field | Type | Notes |
|-------|------|-------|
| `building_id` | Integer | Sequential building ID within parcel (not globally unique) |
| `parcel_id` | Integer | FK → `Parcel.parcel_id` |
| `zone_type` | String | `residential`, `commercial`, `industrial`, `civic` |
| `floors` | Integer | Total floors above grade |
| `building_type` | String | `house`, `duplex`, `townhouse`, `apartment`, `mixed_use`, `retail`, `office`, `warehouse`, `courthouse`, `city_hall`, `university_classroom`, `university_dormitory`, … |
| `mixed_use` | Boolean | True if retail base + residential above |
| `residential_floors` | Integer | Floors used for housing (0 for pure commercial) |
| `commercial_floors` | Integer | Floors used for retail/office (0 for pure residential) |
| `feature_type` | String | `university`, `industrial_park`, … (NULL for normal) |
| `feature_name` | String | Site name (e.g. "Featureville University") |
| `SiteName` | String | Same as `feature_name` |
| `building_area` | Real | Footprint area m² |
| `building_perimeter` | Real | m |
| `feature_daytime` | Real | Daytime occupancy (students/employees) for feature buildings |

---

#### `Building3D` — MultiPolygon Z (only with `--3d` / `--2d` not given)
Extruded 3D buildings with roof forms. Includes all `BuildingFootprint` fields plus:

| Field | Type | Notes |
|-------|------|-------|
| `ground_elevation` | Real | Base elevation (same as `ground_elevation_m`) |
| `height_m` | Real | Total building height |
| `volume_m3` | Real | Building volume |
| `roof_area_m2` | Real | Roof plan area |
| `wall_area_m2` | Real | Wall surface area |
| `floor_area_m2` | Real | Total floor area (footprint × floors) |
| `centroid_z` | Real | Centroid Z coordinate |
| `roof_type` | String | `flat`, `gable`, `hip`, `mansard`, `gambrel`, `shed`, `dome` |
| `floor_height_m` | Real | Average floor-to-floor height |
| `ground_elevation_m` | Real | Base elevation (duplicate for clarity) |
| `geometry` | MultiPolygon Z | Extruded 3D geometry with Z coordinates |

---

### A.3 Operational Layers

| Layer | Geometry | Key fields |
|-------|----------|------------|
| `SchoolPolygon` | Polygon | `NGUID`, `Name`, `SchoolType` (`E`=Elementary, `M`=Middle, `H`=High, `P`=Private, `C`=College), `GradeRange`, `Capacity`, `Students`, `State`, `County`, `Inc_Muni` |
| `FireStationPoint`, `PoliceStationPoint`, `EmsStationPoint` | Point | `NGUID`, `StationName`, `StationNum`, `ServiceType`, `Address`, `City`, `State`, `Zip`, `Phone`, `Staffing`, `Apparatus` |
| `HospitalPoint` | Point | `NGUID`, `HospitalName`, `HospitalType`, `TraumaLevel`, `ED`, `Helipad`, `Address`, `City`, `State`, `Zip`, `Phone` |
| `FireZonePolygon`, `PoliceZonePolygon`, `EmsZonePolygon` | Polygon | `NGUID`, `ZoneName`, `ZoneNum`, `StationID` (FK → station `StationNum`), `ServiceType` |
| `FireRunCard`, `PoliceRunCard`, `EmsRunCard` | Point (no geometry) | `NGUID`, `ZoneID` (FK → zone `ZoneNum`), `AlarmLevel`, `Apparatus`, `StationID` (FK → station `StationNum`), `ServiceType`, `Order` |

---

### A.4 Optional / Derived Layers

| Layer | When written | Notes |
|-------|--------------|-------|
| `FireZoneH3Polygon`, `PoliceZoneH3Polygon`, `EmsZoneH3Polygon` | `h3.enabled: true` + `zones_as_h3: true` | H3 hex response zones. Fields: `h3_index` (string), `zone_id` (int FK to zone), `geometry` (Polygon) |
| `RoutingGraph_Nodes`, `RoutingGraph_Edges` | `export-graph` or `serve-routing` startup | pgRouting-compatible topology (SRID from town CRS) |
| `metadata` | Always | Key/value table (non-spatial). Keys include: `population_estimate`, `population_low`, `population_high`, `population_assumptions` (JSON), `population_target`, `population_target_met`, `extent_scale_factor`, `population_calibration_actions` (JSON), `population_dry_run_estimate`, `master_seed`, `generation_timestamp`, `town_name`, `state`, `county`, `municipality`, `nguid_domain`, `crs_projected`, `crs_geographic`, `feature_counts` (JSON), `spec_yaml` (full spec) |

---

### A.5 Quick QGIS Recipes

**Full address label (single line):**
```sql
"AddNum" || coalesce(' ' || "AddNumSuf", '') || ' ' ||
"St_PreDir" || ' ' || "St_Name" || ' ' || "St_PosTyp" || ' ' || "St_PosDir" ||
coalesce(' ' || "Building", '') ||
coalesce(' Fl ' || "Floor", '') ||
coalesce(' Unit ' || "Unit", '') ||
coalesce(' Room ' || "Room", '')
```

**Join addresses → buildings → parcels (uses actual field names):**
1. `SiteStructureAddressPoint` → Join → `BuildingFootprint` on `BuildingNGUID` = `NGUID` (if `BuildingNGUID` column exists; otherwise spatially join nearest building)
2. `BuildingFootprint` → Join → `Parcel` on `parcel_id` = `parcel_id`

**Find all addresses on a street:**
```sql
SELECT * FROM "SiteStructureAddressPoint"
WHERE "St_Name" = 'Main' AND "St_PosTyp" = 'St'
ORDER BY "AddNum";
```

**Population estimate from metadata:**
```sql
SELECT * FROM "metadata" WHERE "key" LIKE 'population%';
```

---

## Further reading

- [README.md](README.md) — overview, layer tables, references
- [REALISM_GUIDE.md](REALISM_GUIDE.md) — making towns look believable
- [`docs/QGIS_Training_Guide.md`](docs/QGIS_Training_Guide.md) —
  QGIS workflow in depth
- [`docs/Persistence_and_Expansion.md`](docs/Persistence_and_Expansion.md)
- [`EXTENDING.md`](EXTENDING.md) — developer / extension guide
- [`NENA_NG911_GIS_Standards_Reference.md`](NENA_NG911_GIS_Standards_Reference.md)
  — schema reference
- [`synthetic_town_nena_ng9_1_1_blueprint.md`](synthetic_town_nena_ng9_1_1_blueprint.md)
  — PostGIS schema & QC SQL reference

**Synthetic Data Disclaimer:** All generated data is explicitly marked
synthetic (`DataSource=SYNTHETIC`, `Disclaimer=NOT FOR OPERATIONAL USE`)
and uses fictional jurisdictions/NGUID domains. Not for operational
9-1-1 use. MIT License — see [LICENSE](LICENSE).
