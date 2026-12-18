# SynthGIS — Synthetic City GIS for NG9-1-1

> **Deterministic, NENA-STA-006.3-oriented synthetic city generation for NG9-1-1 testing, training, and SynthCCD incident simulation.**

## Overview

SynthGIS generates a complete, fictional city as a **GeoPackage** (`.gpkg`) or **PostGIS** database containing NENA NG9-1-1 GIS Data Model layers. Generation is **seed-locked** — identical seed + spec produces identical output — making it ideal for reproducible testing, CI/CD pipelines, and offline distribution.

**Key Features:**
- ✅ NENA-STA-006.3-oriented layers (Required, Strongly Recommended, Recommended, plus operational extensions)
- ✅ CLDXF-US (NENA-STA-004.2-2024) address structure and NENA NGUIDs
- ✅ Seed-locked deterministic generation (NumPy PCG64, per-module substreams)
- ✅ Single-file GeoPackage output (offline, portable, QGIS-native) + `metadata` layer (seed, spec facts, counts)
- ✅ PostGIS authoring/validation pipeline with automated NENA QC checks
- ✅ Routing graph with travel-time weights (NetworkX); FastAPI routing + LoST (RFC 5222) services
- ✅ Operational layers for CAD/dispatch (stations, Voronoi response zones, run cards, schools)
- ✅ Interactive terminal UI (`tui.py`) wrapping every CLI command in menus
- ✅ Extensible Python architecture (shapely, geopandas, networkx, momepy, PySGN, rasterio, H3, ESDA)

> **📚 New here?** Start with the **[User Guide](USERS_GUIDE.md)** (installation → first town → CLI/TUI/services → troubleshooting). To make towns look believable, read the **[Realism Guide](REALISM_GUIDE.md)**.

---

## 🚀 Quickstart

### 1. Install

First install [uv](https://docs.astral.sh/uv/) if you don't have it:

```bash
# Linux / macOS
curl -LsSf https://astral.sh/uv/install.sh | sh

# Or via pipx (if available)
pipx install uv
```

Then install SynthGIS:

```bash
# Core install (geospatial + raster + H3 + ESDA + services deps)
uv pip install -e .

# Add dev tools and the PostGIS driver
uv pip install -e ".[dev,postgis]"

# Verify
synthgis --help
synthgis version
python tui.py --check   # TUI + CLI import check
```

Or with conda/mamba:

```bash
conda create -n synthgis python=3.11
conda activate synthgis

# Install GIS stack from conda-forge (pre-compiled binaries)
conda install -c conda-forge \
    geopandas shapely networkx momepy pyproj pyogrio \
    numpy pandas pydantic pydantic-yaml typer rich \
    sqlalchemy geoalchemy2 pyyaml \
    libpysal scipy rasterio rioxarray xarray h3 \
    fastapi uvicorn lxml

# Install PySGN (pure Python) and SynthGIS
pip install pysgn
pip install -e ".[postgis]"
```

### 2. Generate your first town

```bash
# Copy and customise the example spec first (see Configuration below).
# TIP: use a metre-based CRS (e.g. EPSG:3857/UTM) so spacing_m means metres —
# the shipped EPSG:2263 example is in feet. Details: REALISM_GUIDE.md §2.
cp config/town_spec.yaml my_town.yaml

synthgis generate --config my_town.yaml --output output/my_town.gpkg

# Variants
synthgis generate -c my_town.yaml -o output/my_town.gpkg --3d \
    --export-graph output/routing_graph.pkl          # 3D buildings + routing pickle
synthgis generate -c my_town.yaml -o output/my_town_s8.gpkg --seed 8   # sibling town
synthgis generate -c my_town.yaml -o output/my_town.gpkg --no-validate # skip checks
```

Generation runs boundaries → streets → blocks → zoning → parcels →
buildings → address points → operational layers → routing graph →
schools, prints validation results, exports the GeoPackage, and ends
with a per-layer feature-count summary and the master seed used.
(Terrain/DEM: `generate` has no `--dem` flag — use
`synthgis buildings-3d … --dem dem.tif` afterwards or the Python
`TerrainModel` API; see the User Guide §14.)

### 3. Prefer menus? Use the TUI

```bash
python tui.py            # repo-root launcher (no install needed)
synthgis-tui             # after `pip install -e .`
python -m synthgis.tui   # module form
```

Interactive menu: **1** Generate (wizard) · **2** Validate ·
**3** Inspect GeoPackage layers/counts · **4** Export routing graph ·
**5** Buildings → 3D · **6/7** Start routing/LoST services ·
**8** CLI help · **0** Quit. Every command is previewed before it runs.
Full tour: [User Guide §4](USERS_GUIDE.md#4-the-terminal-ui-tuipy).

### 4. Validate

```bash
synthgis validate output/my_town.gpkg --config my_town.yaml
# → Topology: N errors, N warnings / Schema: N errors, N warnings

# NENA QC checks against PostGIS (after loading with --postgis, §5)
synthgis validate output/my_town.gpkg --postgis postgresql://user:pass@host/db
```

Morphology/ESDA: global Moran's I via `validate --esda`; local
statistics (LISA, Getis-Ord) via the Python API
`synthgis.validation.morphology`. DEM consistency via
`validate --raster-check --dem dem.tif`. See User Guide §10.

### 5. PostGIS + pgRouting (optional)

```bash
synthgis generate -c my_town.yaml -o output/my_town.gpkg \
    --postgis postgresql://user:pass@host/db --qc \
    --pgrouting output/routing.sql
```

### 6. Services

```bash
synthgis serve-routing output/my_town.gpkg --graph-pickle output/routing_graph.pkl  # :8000
synthgis serve-lost output/my_town.gpkg                                              # :8001
```

```bash
curl http://localhost:8000/health
curl http://localhost:8000/stats
# Coordinates must be in the town's projected CRS (feet for EPSG:2263 example):
curl -X POST http://localhost:8000/route -H "Content-Type: application/json" \
  -d '{"origin": {"x": 950000, "y": 200000}, "destination": {"x": 1000000, "y": 250000}}'

# Test isochrone
curl -X POST http://localhost:8000/isochrone -H "Content-Type: application/json" \
  -d '{"origin": {"x": 950000, "y": 200000}, "max_time_seconds": 300}'

# Test LoST (XML)
curl -X POST http://localhost:8001/lost/findService -H "Content-Type: application/xml" \
  -d '<findService xmlns="urn:ietf:params:xml:ns:lost1"><serviceBoundary>urn:emergency:service:sos.psap</serviceBoundary><location><gml:Point xmlns:gml="http://www.opengis.net/gml"><gml:pos>40.7128 -74.0060</gml:pos></gml:Point></location></findService>'
```

Endpoints: `/health`, `/stats`, `/route`, `/isochrone`, `/nearest`,
`/graph/load|save|load_pickle`; LoST: `POST /lost/findService`,
`GET /lost/health`. Details: [User Guide §6](USERS_GUIDE.md#6-services-routing--lost).

Open the result in QGIS anytime: `qgis output/my_town.gpkg`.

---

## ⌨️ CLI reference (summary)

Full reference with every flag: [User Guide §5](USERS_GUIDE.md#5-cli-reference). Verify live anytime with `synthgis <command> --help`.

| Command | Purpose |
|---|---|
| `synthgis generate -c SPEC -o OUT.gpkg` | Generate a town (`--seed`, `--3d/--2d`, `--dem`, `--population-target N`, `--validate/--no-validate`, `--export-graph`, `--pgrouting`, `--postgis [--qc]`) |
| `synthgis validate IN.gpkg` | Offline topology/schema checks (`--config`, `--postgis` QC, `--esda`, `--raster-check --dem`) |
| `synthgis population IN.gpkg` | Population estimate from buildings (`--household-size`, `--vacancy-rate`, `--sqm-per-person`, `--json`; `generate` also writes it to `metadata`) |
| `synthgis export-graph IN.gpkg -o graph.pkl` | Routing-graph pickle from an existing GeoPackage |
| `synthgis buildings-3d IN.gpkg -o OUT.gpkg [--dem] [-c SPEC] [--seed]` | 2D footprints → Z-enabled `Building3D` |
| `synthgis serve-routing GPKG` | FastAPI routing service (`--host`, `--port/-p`, `--graph-pickle`) |
| `synthgis serve-lost GPKG` | LoST (RFC 5222) service (`--host`, `--port/-p`) |
| `synthgis version` | Print version |
| `synthgis nena-report --schema YAML -o XLSX` | NENA schema → Excel workbook (Summary + per-layer sheets) |

Also available as `python -m synthgis.cli …` (what the TUI runs).

---

## ⚙️ Configuration (summary)

Edit a copy of `config/town_spec.yaml` (`TownSpec` in
`src/synthgis/config.py`, Pydantic-validated at load). Full tables with
ranges/defaults: [User Guide §7](USERS_GUIDE.md#7-configuration-reference);
tuning advice: [Realism Guide](REALISM_GUIDE.md).

```yaml
metadata: {name: "Synthville", state: "SY", county: "Synthetic County",
           municipality: "Synthville", nguid_domain: "synthgis.local",
           disclaimer: "SYNTHETIC DATA - NOT FOR OPERATIONAL USE", license: "CC-BY-4.0"}
crs:      {projected: "EPSG:2263", geographic: "EPSG:4326"}   # ⚠️ feet CRS — see Realism Guide §2
extent:   {minx: 900000, maxx: 1050000, miny: 180000, maxy: 300000}
seed: 42                                                   # null = random per run

street_hierarchy:                # spacing_m (in CRS units!) drives layout;
  arterial:  {spacing_m: 800, road_class: "SH", speed_mph: 45, lanes: 2, divided: false}
  collector: {spacing_m: 300, road_class: "CO", speed_mph: 35, lanes: 2, divided: false}
  local:     {spacing_m: 100, road_class: "LO", speed_mph: 25, lanes: 2, divided: false}
  cul_de_sac:{target_length_km: 5, spacing_m: 50, road_class: "LO", speed_mph: 15, lanes: 2, divided: false}

zoning:                          # proportions MUST sum to 1.0
  residential: {proportion: 0.65, min_parcel_sqm: 400,  max_parcel_sqm: 2000,  setback_m: 6,  building_coverage: 0.35, floors: [1, 2]}
  commercial:  {proportion: 0.20, min_parcel_sqm: 1000, max_parcel_sqm: 10000, setback_m: 10, building_coverage: 0.50, floors: [1, 3]}
  industrial:  {proportion: 0.10, min_parcel_sqm: 5000, max_parcel_sqm: 50000, setback_m: 15, building_coverage: 0.60, floors: [1, 2]}
  civic:       {proportion: 0.05, min_parcel_sqm: 2000, max_parcel_sqm: 20000, setback_m: 10, building_coverage: 0.40, floors: [1, 3]}

addressing:   {scheme: "grid_quadrant", quadrant_origin: "center", base_interval: 100, parity: "even_odd"}
operational:  {psap_count: 1, fire_stations: 2, police_stations: 1, ems_stations: 2,
               hospitals: 1, response_zones_per_service: 4,
               schools: {enabled: true, count_per_zone: 1, min_students: 100, max_students: 2000}}
hydrology:    {enabled: true, stream_count: 1, min_width_m: 10, max_width_m: 50}
```

Notes:
- `road_class` ∈ `{I, US, SH, CO, LO, PV, RA}`; `speed_mph` 5–80; `lanes` 1–6.
- `terrain:` (`dem_path`, `max_grade_pct`), `h3:` (zone layers),
  `buildings_3d:` (roofs/floors/`enabled`) and `services:` are in the
  schema; the `services:` block is parsed but the `serve-*` CLI flags
  remain authoritative. Address ranges are assigned per street name
  honoring `addressing:` parity/interval. See User Guide §14 /
  Realism Guide §12 for the remaining honest limits.

---

## 🗺️ Generated layers

| Group | Layers |
|---|---|
| Required (NENA-STA-006.3) | `RoadCenterLine`, `SiteStructureAddressPoint`, `PsapPolygon`, `FirePolygon`, `PolicePolygon`, `EmsPolygon`, `ProvisioningPolygon` |
| Strongly recommended / operational | `Fire/Police/EmsStationPoint`, `HospitalPoint`, `Fire/Police/EmsZonePolygon`, `Fire/Police/EmsRunCard`, `SchoolPolygon` |
| Recommended (when generated) | `RailroadCenterLine`, `HydrologyLine`, `HydrologyPolygon`, `LocationMarkerPoint`, `DistanceMarkerPoint`, `SiteStructureAddressPolygon`, `CoastGuardPolygon`, `PoisonControlPolygon`, `A1–A5Polygon` |
| Authoring (always written) | `Parcel`, `BuildingFootprint` (feed `buildings-3d`/DEM/ESDA workflows) |
| 3D (`--3d`) | `Building3D` (Z-enabled, with `height_m`, `roof_type`, …) |
| Always | `metadata` — standard/version, master seed + substreams, town/extent facts, feature counts |

Run cards are exported as points at their zone centroids. Empty layers
are skipped, so small towns may have fewer layers. Field-level detail:
User Guide §8.

---

## 🗺️ Using SynthGIS data

- **QGIS:** *Layer → Add Layer → Add Vector Layer* → pick the `.gpkg`;
  style by `RoadClass` / `zone_type` / `PlaceType`. Walkthrough:
  [`docs/QGIS_Training_Guide.md`](docs/QGIS_Training_Guide.md).
- **Python / SynthCCD:**

```python
import geopandas as gpd

roads   = gpd.read_file("output/my_town.gpkg", layer="RoadCenterLine")
addrs   = gpd.read_file("output/my_town.gpkg", layer="SiteStructureAddressPoint")
psaps   = gpd.read_file("output/my_town.gpkg", layer="PsapPolygon")
stations = gpd.read_file("output/my_town.gpkg", layer="FireStationPoint")
# For routing, prefer the exported graph pickle or the routing service
# (User Guide §6/§9) over rebuilding a graph from centerlines.
```

- **Notebooks:** `notebooks/01_town_generation.ipynb`,
  `02_morphology_analysis.ipynb`, `02_validation_and_qc.ipynb`,
  `04_synthccd_integration.ipynb`, `05_3d_buildings.ipynb`.

---

## 📊 Validation

- **Offline (default in `generate`, or `synthgis validate`):** geometry
  validity, zero-length segments, duplicate NGUIDs, address-range
  direction/parity, boundary gaps/overlaps, centerlines split at
  boundaries, required-field/domain completeness. Generation exports
  even when validation reports errors — read the counts.
- **PostGIS QC (`--postgis … --qc`):** `rcl_geometry_valid`,
  `ssap_geometry_valid`, `rcl_duplicate_nguid`, `ssap_near_street`,
  `boundary_service_within_provisioning`, `rcl_split_at_boundaries`.
- **Morphology (Python):** global Moran's I, LISA, Getis-Ord G* via
  `synthgis.validation.morphology` — use it in the realism loop
  (Realism Guide §10).

---

## 📚 Documentation

- **[User Guide](USERS_GUIDE.md)** — installation, tutorials, TUI, CLI/services reference, config reference, troubleshooting, known limitations
- **[Realism Guide](REALISM_GUIDE.md)** — tuning spacings, zoning, seeds, stations, terrain/3D; archetype recipes (village → suburb → dense city → industrial corridor)
- [`docs/QGIS_Training_Guide.md`](docs/QGIS_Training_Guide.md) — QGIS workflow
- [`docs/Persistence_and_Expansion.md`](docs/Persistence_and_Expansion.md) — town persistence & expansion
- [`EXTENDING.md`](EXTENDING.md) — developer extension guide
- [`NENA_NG911_GIS_Standards_Reference.md`](NENA_NG911_GIS_Standards_Reference.md) — NENA schema reference
- [`Synthetic_Geodata_Research_Summary.md`](Synthetic_Geodata_Research_Summary.md) — research survey
- [`SynthGIS_Architecture_Design.md`](SynthGIS_Architecture_Design.md) — architecture & module specs
- [`synthetic_town_nena_ng9_1_1_blueprint.md`](synthetic_town_nena_ng9_1_1_blueprint.md) — PostGIS schema & QC SQL reference

---

## License

MIT License — see [LICENSE](LICENSE)

**Synthetic Data Disclaimer:** All generated data is explicitly marked as synthetic (`DataSource=SYNTHETIC`, `Disclaimer=NOT FOR OPERATIONAL USE`) and uses fictional jurisdictions/NGUID domains. Not for operational 9-1-1 use.

## References

- NENA-STA-006.3-2026: NG9-1-1 GIS Data Model
- NENA-STA-004.2-2024: CLDXF-US Civic Location Data Exchange Format
- NENA Templates: https://github.com/NENA911/NG911GISDataModel
- momepy: Fleischmann (2019), JOSS
- PySGN: Wang et al. (2026), JOSS
- OSMnx: Boeing (2025)
