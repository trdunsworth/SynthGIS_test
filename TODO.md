# SynthGIS — Development TODO

## ✅ Project Status: Code Complete (Core + 3D + Services Scaffolding)

All source code, configuration, documentation, and CLI are implemented.

> **Target Platform:** Linux / macOS (Tahoe) — Windows instructions kept for reference but not needed.

---

## 🎯 Development Milestones

| Milestone | Task | Status |
| --------- | ---- | ------ |
| **M1** | Config + CRS + Seeding + Boundaries | ✅ Done |
| **M2** | Street Network (arterial→collector→local) | ✅ Done |
| **M3** | Address Ranges (CLDXF) + Naming | ✅ Done |
| **M4** | Block Parcelization + Tessellation | ✅ Done |
| **M5** | Building Footprints + SSAP (full CLDXF) | ✅ Done |
| **M6** | Operational Layers (stations, zones, run cards) | ✅ Done |
| **M7** | Routing Graph + Travel-Time + pgRouting | ✅ Done |
| **M8** | PostGIS Validation + QC SQL Suite | ✅ Done |
| **M9** | GeoPackage Export + Metadata + SynthCCD Integration | ✅ Done |
| **M10** | Documentation + Notebooks + CI/CD | 🔄 In Progress |
| **M11** | 3D Buildings (NENA-REQ-003.1) | 🟡 Scaffolding Done |
| **M12** | Routing API (FastAPI) | 🟡 Scaffolding Done |
| **M13** | LoST Protocol (RFC 5222) | 🟡 Scaffolding Done |
| **M14** | SynthCCD Integration | 🟡 Exploration Done |
| **M15** | Core Persistence & Versioning | 🟡 Planned |
| **M16** | Incremental Expansion Engine | 🟡 Planned |
| **M17** | Regional Assembly & Merging | 🟡 Planned |
| **M18** | Advanced Growth Simulation | 🟡 Planned |
| **M19** | Raster & Terrain Integration | 🟡 Planned |
| **M20** | H3 Spatial Indexing | 🟡 Planned |
| **M21** | ESDA Validation & ML Calibration | 🟡 Planned |
| **M22** | Cartographic Visualization & Geocoding | 🟡 Planned |

### Remaining Tasks (M10-M14)

- [ ] Create example notebooks in `notebooks/`
  - [ ] `01_explore_morphology.ipynb` — Analyze real city morphology for parameter calibration
  - [ ] `02_design_town.ipynb` — Interactive town design with config
  - [ ] `03_validate_output.ipynb` — Validation visualization
- [ ] Add GitHub Actions CI workflow (`.github/workflows/ci.yml`)
- [ ] Add pre-commit hooks (`.pre-commit-config.yaml`)
- [ ] Publish to PyPI (optional)
- [ ] Create Dockerfile for reproducible containerized runs
- [ ] **3D Buildings**: Complete gabled/hipped roof geometry, CityJSON export, DEM integration
- [ ] **Routing API**: Add turn restrictions, multimodal (pedestrian/bike), traffic simulation
- [ ] **LoST Service**: Full RFC 5222 compliance, recursive queries, SOAP bindings
- [ ] **SynthCCD Integration**:
  - [ ] Create `SynthGISAddressProvider` in SynthCCD
  - [ ] Add `--synthgis-town` / `--synthgis-graph` CLI flags to SynthCCD
  - [ ] Implement routing-based travel times
  - [ ] Implement service boundary dispatch
  - [ ] Implement population surface weighting
  - [ ] End-to-end integration test
  - [ ] Update both USERSGUIDE.md files

### Reference Data — Realism Checkers

Open access data from real sources (GeoPackage, GeoJSON, shapefile, etc.)
downloaded and parked in `src/synthgis/reference_data/` to use as realism
checkers when validating synthetic output.

- [ ] Identify open access data sources for real city data
  - [ ] OpenStreetMap extracts (GeoFabrik) — streets, buildings, boundaries
  - [ ] US Census TIGER/Line — roads, address ranges, boundaries
  - [ ] OpenAddresses — address points
  - [ ] Natural Earth — populated places, admin boundaries
  - [ ] USGS The National Map / city open-data portals — local parcels, footprints, zones
- [ ] Create `src/synthgis/reference_data/` folder to park downloaded gpkg/geojson data
  - [ ] Add `__init__.py` and `README.md` with source/license conventions
  - [ ] Add per-city `SOURCES.md` (source, license, download URL, date fetched)
  - [ ] Add large binary data files to `.gitignore`
- [ ] Add download scripts to fetch open access gpkg/geojson data for realism checker cities
- [ ] Curate 2–3 sample real-city datasets (small town, suburban, urban core)
  - [ ] Street networks
  - [ ] Building footprints
  - [ ] Address points / address ranges
  - [ ] Boundaries (city limits, neighborhoods, response zones)
- [ ] Use real data as realism checkers in validation (compare synthetic street, building, address, and boundary morphology against real targets)
- [ ] Document data sources, licenses, and download URLs in `reference_data/README.md`

### Remaining Tasks (M15-M18)

- [ ] **M15 - Core Persistence & Versioning**
  - [ ] Metadata layer with semantic versioning in GeoPackage
  - [ ] PostGIS versioning table + migration scripts
  - [ ] `synthgis version` CLI (list, show, diff, tag)
  - [ ] Changelog schema in metadata
  - [ ] QGIS diff layer generation
- [ ] **M16 - Incremental Expansion Engine**
  - [ ] `TownExpander` class (radial, corridor, infill, satellite)
  - [ ] Topology-preserving layer merge logic
  - [ ] `synthgis expand` CLI with all modes
  - [ ] Expansion profiles config (suburban, urban, rural, corridor)
  - [ ] Density gradient and growth trigger configs
- [ ] **M17 - Regional Assembly & Merging**
  - [ ] `RegionAssembler` class
  - [ ] Connector infrastructure (highway, rail, arterial)
  - [ ] Service boundary harmonization (regional PSAP, mutual aid)
  - [ ] `synthgis assemble-region` CLI
  - [ ] Regional routing graph generation
- [ ] **M18 - Advanced Growth Simulation**
  - [ ] Time-travel queries (town at version X)
  - [ ] Scenario branching (what-if analysis)
  - [ ] Cellular automata / agent-based growth simulation
  - [ ] Automated calibration from OSM (inverse problem)
  - [ ] Export to CityJSON / 3D Tiles / Cesium
  - [ ] SynthCCD integration at specific versions

### Remaining Tasks (M19-M22: Library Integration)

- [ ] **M19 - Raster & Terrain Integration**
  - [ ] Add `terrain.py` module (DEM loading, slope/aspect, flow accumulation)
  - [ ] Integrate `rasterio`, `rasterstats`, `rioxarray`, `xarray`, `h5netcdf`
  - [ ] DEM-constrained street generation (grade limits, ridge/valley alignment)
  - [ ] DEM-derived hydrology (replace procedural streams)
  - [ ] Terrain-informed zoning (slope/aspect suitability via rasterstats)
  - [ ] 3D building base elevation from DEM
  - [ ] Raster bands in GeoPackage export (DEM, slope, aspect, pop density, travel time)
  - [ ] `--dem` CLI flag for `generate` command
  - [ ] `--raster-check` CLI flag for `validate` command
- [ ] **M20 - H3 Spatial Indexing**
  - [ ] Add `h3_index.py` module (polyfill, k-ring, parent/child, isochrone aggregation)
  - [ ] Integrate `h3` library
  - [ ] Town partitioning into H3 grid for spatial operations
  - [ ] Response zones as H3 cells (SynthCCD dispatch integration)
  - [ ] Isochrone computation → H3 aggregation
  - [ ] Multi-resolution H3 for regional assembly (M17+)
  - [ ] H3 index tables in GeoPackage export
  - [ ] `h3-export` CLI command
- [ ] **M21 - ESDA Validation & ML Calibration**
  - [ ] Add `validation/morphology.py` (Moran's I, LISA, Getis-Ord G*)
  - [ ] Integrate `esda`, `spreg`, explicit `libpysal`
  - [ ] Add `calibration/` package (sampler, metrics, trainer, inverse)
  - [ ] Integrate `xgboost`, `statsmodels`, `scikit-learn`
  - [ ] Latin Hypercube parameter sampling for calibration
  - [ ] Morphology metrics computation (momepy) for training data
  - [ ] XGBoost inverse model: target morphology → generation parameters
  - [ ] Spatial regression for parameter sensitivity analysis
  - [ ] `calibrate` CLI command with OSM target city
  - [ ] Notebook: `04_calibrate_from_osm.ipynb`
- [ ] **M22 - Cartographic Visualization & Geocoding**
  - [ ] Add `viz/mapping.py` (Cartopy publication maps)
  - [ ] Integrate `cartopy`, `geopy`
  - [ ] Cartographic map export: projections, scale bar, north arrow, graticules
  - [ ] Synthetic address validation against Nominatim/Photon
  - [ ] `export-map` CLI command
  - [ ] Batch geocoding validation for QA

---

## ⚠️ Known Issues / Notes

1. **Windows pip SSL timeouts** — Use `uv` or `conda` instead of raw `pip`
2. **Executable permissions** — Windows may fail on script installs; `uv` handles this better
3. **PostGIS QC** — Requires running PostgreSQL/PostGIS instance (optional)
4. **Large dependencies** — `scipy`, `scikit-learn`, `momepy` take time to compile; conda binaries are faster

---

*SynthGIS v0.1.0 — NENA-STA-006.3-2026 compliant synthetic city generator*
