# SynthGIS — Synthetic City GIS for NG9-1-1

> **Deterministic, NENA-STA-006.3-compliant synthetic city generation for NG9-1-1 testing, training, and SynthCCD incident simulation.**

## Overview

SynthGIS generates a complete, fictional city as a **GeoPackage** (`.gpkg`) or **PostGIS** database containing all NENA NG9-1-1 GIS Data Model layers. The generation is **seed-locked** — identical seed produces identical output — making it ideal for reproducible testing, CI/CD pipelines, and offline distribution.

**Key Features:**
- ✅ NENA-STA-006.3-2026 compliant (all Required, Strongly Recommended, Recommended layers)
- ✅ CLDXF-US (NENA-STA-004.2-2024) address format
- ✅ Seed-locked deterministic generation (NumPy PCG64)
- ✅ Single-file GeoPackage output (offline, portable, QGIS-native)
- ✅ PostGIS authoring/validation pipeline with automated QC
- ✅ Routing graph with travel-time weights (NetworkX/pgRouting)
- ✅ Operational layers for CAD/Dispatch (stations, zones, run cards)
- ✅ Extensible Python architecture (shapely, geopandas, networkx, momepy, PySGN)

---

## 📖 Tutorial: Getting Started

This tutorial walks you through generating your first synthetic town, customizing it, validating it, and exporting it for use in QGIS, PostGIS, or SynthCCD.

### Step 1: Installation

```bash
# Using uv (recommended)
uv pip install -e ".[dev,services]"

# With all optional extras (raster, calibration, viz)
uv pip install -e ".[dev,services,calibration,raster,viz]"
```

Or using conda/mamba:
```bash
conda create -n synthgis python=3.11
conda activate synthgis
conda install -c conda-forge geopandas shapely networkx momepy pyproj pyogrio numpy pysgn pydantic pydantic-yaml typer rich sqlalchemy geoalchemy2
pip install -e ".[services]"
```

Verify the installation:
```bash
uv run python -c "from synthgis import TownSpec, SeedState; print('✅ SynthGIS installed correctly')"
uv run synthgis --help
```

### Step 2: Generate Your First Synthetic Town

```bash
# Generate a small synthetic town (2D) with default configuration
synthgis generate --config config/town_spec.yaml --output output/synthetic_town.gpkg

# Add 3D buildings (NENA-REQ-003.1 compliant)
synthgis generate --config config/town_spec.yaml --output output/synthetic_town.gpkg --3d

# Use DEM terrain constraints for realistic street grades
synthgis generate --config config/town_spec.yaml --output output/synthetic_town.gpkg --dem data/dem.tif

# Export routing graph for FastAPI service startup
synthgis generate --config config/town_spec.yaml --output output/synthetic_town.gpkg \
    --export-graph output/routing_graph.pkl

# Full generation: 3D buildings + DEM terrain + routing graph export
synthgis generate --config config/town_spec.yaml --output output/synthetic_town.gpkg \
    --3d --dem data/dem.tif --export-graph output/routing_graph.pkl
```

View the output in QGIS:
```bash
qgis output/synthetic_town.gpkg
```

### Step 3: Validate Your Output

Validate topology and schema compliance offline (no PostGIS required):

```bash
synthgis validate output/synthetic_town.gpkg --config config/town_spec.yaml
```

Add ESDA morphology validation (Moran's I, LISA, Getis-Ord G*):

```bash
synthgis validate output/synthetic_town.gpkg --config config/town_spec.yaml --esda
```

Add raster consistency checks:

```bash
synthgis validate output/synthetic_town.gpkg --config config/town_spec.yaml --raster-check
```

Run NENA QC checks (requires PostGIS):

```bash
synthgis generate --config config/town_spec.yaml --output out.gpkg \
    --postgis postgresql://user:pass@db/synthgis --qc
```

### Step 4: Start Services

Start the FastAPI routing API:

```bash
synthgis serve-routing output/synthetic_town.gpkg --graph-pickle output/routing_graph.pkl
```

Test routing:
```bash
curl -X POST http://localhost:8000/route \
  -H "Content-Type: application/json" \
  -d '{"origin": {"x": 950000, "y": 200000}, "destination": {"x": 1000000, "y": 250000}}'
```

Start the LoST (RFC 5222) service:

```bash
synthgis serve-lost output/synthetic_town.gpkg
```

Test LoST:
```bash
curl -X POST http://localhost:8001/lost/findService \
  -H "Content-Type: application/xml" \
  -d '<findService xmlns="urn:ietf:params:xml:ns:lost1"><serviceBoundary>urn:emergency:service:sos.psap</serviceBoundary><location><gml:Point xmlns:gml="http://www.opengis.net/gml"><gml:pos>40.7128 -74.0060</gml:pos></gml:Point></location></findService>'
```

---

## ⚙️ Configuration Reference

Edit `config/town_spec.yaml` to customize your synthetic town. Below is a reference for all configuration sections:

### Metadata

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `name` | string | `"Synthville"` | Fictional town name |
| `state` | string | `"SY"` | Fictional USPS state code |
| `county` | string | `"Synthetic County"` | County name |
| `municipality` | string | `"Synthville"` | Municipality name |
| `nguid_domain` | string | `"synthgis.local"` | NENA NGUID domain (must be fictional) |
| `disclaimer` | string | `"SYNTHETIC DATA..."` | Disclaimer text |
| `license` | string | `"CC-BY-4.0"` | Data license |

### CRS (Coordinate Reference System)

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `projected` | string | `"EPSG:2263"` | Projected CRS for generation (e.g., State Plane) |
| `geographic` | string | `"EPSG:4326"` | Geographic CRS for export (WGS84) |

### Extent

Define the bounding box for your synthetic town in projected CRS coordinates:

```yaml
extent:
  minx: 900000   # West edge
  maxx: 1050000  # East edge
  miny: 180000   # South edge
  maxy: 300000   # North edge
```

### Seed

```yaml
seed: 42  # Set for reproducibility; null = random
```

### Street Hierarchy

Configure up to four street levels: arterial, collector, local, cul_de_sac.

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `target_length_km` | float | varies | Target total length in km |
| `spacing_m` | float | varies | Typical spacing between parallel streets |
| `road_class` | string | required | NENA RoadClass: I, US, SH, CO, LO, PV, RA |
| `speed_mph` | int | required | Speed limit in mph (5-80) |
| `lanes` | int | 2 | Number of lanes (1-6) |
| `divided` | bool | false | Divided highway |

Example:
```yaml
street_hierarchy:
  arterial:
    target_length_km: 15
    spacing_m: 800
    road_class: "SH"
    speed_mph: 45
    lanes: 2
    divided: false
  collector:
    target_length_km: 30
    spacing_m: 300
    road_class: "CO"
    speed_mph: 35
  local:
    target_length_km: 80
    spacing_m: 100
    road_class: "LO"
    speed_mph: 25
  cul_de_sac:
    target_length_km: 5
    spacing_m: 50
    road_class: "LO"
    speed_mph: 15
```

### Zoning

Configure land use proportions and parcel constraints:

| Zone | Proportion | Min Area (sqm) | Max Area (sqm) | Setback (m) | Coverage | Floors |
|------|-----------|----------------|----------------|-------------|----------|--------|
| residential | 0.65 | 400 | 2000 | 6 | 0.35 | [1, 2] |
| commercial | 0.20 | 1000 | 10000 | 10 | 0.50 | [1, 3] |
| industrial | 0.10 | 5000 | 50000 | 15 | 0.60 | [1, 2] |
| civic | 0.05 | 2000 | 20000 | 10 | 0.40 | [1, 3] |

Proportions must sum to 1.0.

### Addressing

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `scheme` | string | `"grid_quadrant"` | `grid_quadrant`, `mile_marker`, or `sequential` |
| `quadrant_origin` | string | `"center"` | `center`, `sw`, `nw`, `se`, `ne` |
| `base_interval` | int | 100 | Addresses per block face |
| `parity` | string | `"even_odd"` | `even_odd`, `all_even`, `all_odd` |

### Operational

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `psap_count` | int | 1 | Number of PSAPs |
| `fire_stations` | int | 2 | Number of fire stations |
| `police_stations` | int | 1 | Number of police stations |
| `ems_stations` | int | 2 | Number of EMS stations |
| `hospitals` | int | 1 | Number of hospitals |
| `response_zones_per_service` | int | 4 | Response zones per service |

### 3D Buildings (NENA-REQ-003.1)

```yaml
buildings_3d:
  enabled: false
  floor_height_m: 3.0
  roof_type_by_zone:
    residential: "gabled"
    commercial: "flat"
    industrial: "flat"
    civic: "hipped"
  roof_pitch_deg: 30.0
  eaves_overhang_m: 0.5
  include_interior: false
```

### Terrain & DEM

```yaml
terrain:
  dem_path: null                    # Path to input DEM (GeoTIFF); null = flat terrain
  max_grade_pct: 8.0                # Maximum street grade (%)
  derive_hydrology_from_dem: false  # Derive streams from DEM flow accumulation
  flow_accum_threshold: 1000
  slope_threshold_deg: 15.0
```

### H3 Spatial Indexing

```yaml
h3:
  enabled: false
  resolution: 9                     # H3 resolution (9 = ~174m edge)
  zones_as_h3: false                # Export response zones as H3 cells
  isochrones_as_h3: false           # Export isochrones as H3 aggregation
```

---

## 🗺️ Generated Layers Reference

### Required Layers (NENA-STA-006.3)

| Layer | Description |
|-------|-------------|
| `RoadCenterLine` | Street centerlines with CLDXF address ranges |
| `SiteStructureAddressPoint` | Address points with full sub-address |
| `PsapPolygon` | PSAP service boundaries |
| `FirePolygon` | Fire service boundaries |
| `PolicePolygon` | Law enforcement boundaries |
| `EmsPolygon` | EMS boundaries |
| `ProvisioningPolygon` | Data authority extent |

### Strongly Recommended Layers

| Layer | Description |
|-------|-------------|
| `*ZonePolygon` | Response zones per service |
| `*StationPoint` | Fire/Police/EMS/Hospital stations |
| `*RunCard` | Zone→apparatus dispatch rules |

### Recommended Layers

| Layer | Description |
|-------|-------------|
| `RailroadCenterLine` | Rail infrastructure |
| `HydrologyLine/Polygon` | Water features |
| `LocationMarkerPoint` | Mile markers, call boxes |

### 3D Layers (NENA-REQ-003.1)

| Layer | Description |
|-------|-------------|
| `Building3D` | Z-enabled building footprints with elevation |

### Operational Extensions

| Layer | Description |
|-------|-------------|
| `FireStationPoint` | Fire station locations |
| `PoliceStationPoint` | Police station locations |
| `EmsStationPoint` | EMS station locations |
| `HospitalPoint` | Hospital locations |
| `FireZonePolygon` | Fire response zones |
| `PoliceZonePolygon` | Police response zones |
| `EmsZonePolygon` | EMS response zones |

---

## 🗺️ Using SynthGIS Data in QGIS

1. Open QGIS
2. Add Layer → Add Vector Layer
3. Select your `.gpkg` file
4. Choose the layers you want to display
5. Style by fields like `RoadClass`, `zone_type`, or `PlaceType`

---

## 🔌 Using SynthGIS Data in SynthCCD

```python
# In SynthCCD
import geopandas as gpd

class SynthGISLoader:
    def __init__(self, gpkg_path: str):
        self.gpkg = gpkg_path

    def road_network(self) -> gpd.GeoDataFrame:
        return gpd.read_file(self.gpkg, layer="RoadCenterLine")

    def address_points(self) -> gpd.GeoDataFrame:
        return gpd.read_file(self.gpkg, layer="SiteStructureAddressPoint")

    def service_boundaries(self, service: str) -> gpd.GeoDataFrame:
        layer_map = {
            "psap": "PsapPolygon",
            "fire": "FirePolygon",
            "police": "PolicePolygon",
            "ems": "EmsPolygon",
        }
        return gpd.read_file(self.gpkg, layer=layer_map[service])

    def geocode(self, address: str) -> gpd.Point:
        # Local interpolation using RCL address ranges
        pass

    def route(self, from_pt: gpd.Point, to_pt: gpd.GeoDataFrame) -> gpd.LineString:
        # NetworkX routing on RoadCenterLine graph
        pass
```

---

## 📊 Validation Checks

### Topology & Schema (offline)
- Geometry validity
- Zero-length segments
- Address range direction & parity
- Duplicate NGUIDs
- Boundary gaps/overlaps
- Centerlines split at boundaries
- Required field completeness

### NENA QC Checks (requires PostGIS)
- `rcl_geometry_valid` — Road centerline geometry validity
- `ssap_geometry_valid` — Address point geometry validity
- `rcl_duplicate_nguid` — Duplicate NGUID detection
- `ssap_near_street` — Address points within 100m of streets
- `boundary_service_within_provisioning` — Service boundaries within provisioning
- `rcl_split_at_boundaries` — Centerlines split at provisioning boundary

### ESDA Morphology Checks
- Global Moran's I — Spatial autocorrelation
- Local LISA — Local spatial clusters
- Getis-Ord G* — Hot/cold spot analysis

---

## 📚 Documentation

- [`docs/NENA_NG911_GIS_Standards_Reference.md`](docs/NENA_NG911_GIS_Standards_Reference.md) — NENA schema reference
- [`docs/Synthetic_Geodata_Research_Summary.md`](docs/Synthetic_Geodata_Research_Summary.md) — Research survey
- [`docs/SynthGIS_Architecture_Design.md`](docs/SynthGIS_Architecture_Design.md) — Architecture & module specs
- [`docs/Persistence_and_Expansion.md`](docs/Persistence_and_Expansion.md) — Town persistence & expansion
- [`docs/QGIS_Training_Guide.md`](docs/QGIS_Training_Guide.md) — QGIS workflow
- [`EXTENDING.md`](EXTENDING.md) — Developer extension guide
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