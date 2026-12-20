# SynthGIS — Development Gameplan & Phased Execution Plan

*Generated from TODO.md task classification and dependency analysis*

---

## 📊 Task Inventory Summary

| Category | Task Count | Phase |
|----------|-----------|-------|
| **M10-M14: Documentation & Scaffolding Completion** | 28 | Phase 1 |
| **Reference Data Infrastructure** | 13 | Phase 1 |
| **Essex County (Rural) Realism Enhancements** | 27 | Phase 2 |
| **Alexandria (Urban) Realism Enhancements** | 48 | Phase 2 |
| **Kansas Statewide NG911 Realism Enhancements** | 53 | Phase 3 |
| **M15-M18: Core Persistence & Regional Engine** | 22 | Phase 3 |
| **M19-M22: Library Integration & Advanced Features** | 35 | Phase 4 |
| **Total** | **226** | |

---

## 🎯 Phase 1: Foundation & Documentation (Weeks 1-4)

**Goal**: Complete M10-M14 scaffolding, establish reference data infrastructure, enable CI/CD

### Sprint 1.1: CI/CD & Developer Experience (Week 1)
| ID | Task | Effort | Dependencies |
|----|------|--------|--------------|
| 1.1.1 | GitHub Actions CI workflow (`.github/workflows/ci.yml`) | M | — |
| 1.1.2 | Pre-commit hooks (`.pre-commit-config.yaml`) | S | — |
| 1.1.3 | Dockerfile for reproducible runs | M | — |
| 1.1.4 | PyPI publish configuration (optional) | S | 1.1.1 |

### Sprint 1.2: Reference Data Infrastructure (Week 1-2)
| ID | Task | Effort | Dependencies |
|----|------|--------|--------------|
| 1.2.1 | `src/synthgis/reference_data/__init__.py` + `README.md` with license conventions | S | — |
| 1.2.2 | Per-city `SOURCES.md` template (source, license, URL, date) | S | 1.2.1 |
| 1.2.3 | Add large binary files to `.gitignore` | S | — |
| 1.2.4 | Download scripts for OSM/GeoFabrik, TIGER/Line, OpenAddresses | M | 1.2.1 |
| 1.2.5 | Curate 3 sample datasets (small town, suburban, urban core) | L | 1.2.4 |
| 1.2.6 | Validation framework: real vs. synthetic morphology comparison | L | 1.2.5 |

### Sprint 1.3: Documentation & Notebooks (Week 2-3)
| ID | Task | Effort | Dependencies |
|----|------|--------|--------------|
| 1.3.1 | `notebooks/01_explore_morphology.ipynb` — real city analysis | M | 1.2.5 |
| 1.3.2 | `notebooks/02_design_town.ipynb` — interactive config | M | — |
| 1.3.3 | `notebooks/03_validate_output.ipynb` — validation viz | M | 1.2.6 |
| 1.3.4 | Update both USERSGUIDE.md files | S | — |

### Sprint 1.4: Scaffolding Completion (Week 3-4)
| ID | Task | Effort | Dependencies |
|----|------|--------|--------------|
| 1.4.1 | **3D Buildings**: Gabled/hipped roofs, CityJSON export, DEM integration | L | — |
| 1.4.2 | **Routing API**: Turn restrictions, multimodal (ped/bike), traffic sim | L | — |
| 1.4.3 | **LoST Service**: RFC 5222 compliance, recursive queries, SOAP | L | — |
| 1.4.4 | **SynthCCD Integration**: AddressProvider, CLI flags, travel times, dispatch, population weighting, E2E test | L | 1.4.2 |

---

## 🎯 Phase 2: Realism Enhancement — Core Schema Extensions (Weeks 5-10)

**Goal**: Implement schema/attribute extensions from all three reference datasets (Essex, Alexandria, Kansas) into the core generation engine

### Sprint 2.1: Unified Street Schema (Week 5-6)
*Consolidates: Essex 5-tier + Alexandria SEG_TYPE + Kansas 13-tier RDCLASS*

| ID | Task | Effort | Source | Dependencies |
|----|------|--------|--------|--------------|
| 2.1.1 | Design unified road classification hierarchy (13 levels) | M | KS/ALX/ESS | — |
| 2.1.2 | Implement surface type by class (PAVED/GRAVEL/SOIL/MINIMUM/PROPOSED + ASPHALT/DIRT) | M | KS/ESS | 2.1.1 |
| 2.1.3 | Implement segment type: standard, bridge/overpass, interstate, ramp, HOV, alley, trail, walkway, parking lot | M | ALX/KS | 2.1.1 |
| 2.1.4 | One-way directionality: B/FT/TF + Y/N + FROM_TO/TO_FROM unification | M | KS/ALX/ESS | 2.1.1 |
| 2.1.5 | Speed limit by class (0-75 mph spectrum + urban defaults) | M | KS/ALX | 2.1.1 |
| 2.1.6 | Divided highways + reversible lanes + median geometry | M | ALX | 2.1.3 |
| 2.1.7 | Elevation profile (ELEV_F/T in meters/feet) | M | KS/ESS | — |

### Sprint 2.2: NENA-Compliant Addressing & Naming (Week 6-7)
*Consolidates: Essex CLDXF + Alexandria NENA + Kansas 6-part NENA*

| ID | Task | Effort | Source | Dependencies |
|----|------|--------|--------|--------------|
| 2.2.1 | Unified street name components: PRD, STP, RD, STS, POD, POM (6-part NENA) | M | KS/ALX/ESS | — |
| 2.2.2 | 58+ suffix types (STS) with per-context distributions (rural/urban/statewide) | M | KS/ALX/ESS | 2.2.1 |
| 2.2.3 | Route numbering: FEDROUTE, STROUTE, CTYROUTE + STATE_L/R, COUNTY_L/R | M | ESS/KS | 2.2.1 |
| 2.2.4 | Address ranges per segment: L/R FROM/TO + PARITY_L/R (E/O/B/Z) | M | KS/ESS/ALX | 2.2.1 |
| 2.2.5 | Block numbers (BLK_NUM) for urban grids | S | ALX | 2.2.4 |
| 2.2.6 | Left/right ZIP, POSTCO, MUNI, UNINC jurisdiction fields | M | KS/ESS | 2.2.3 |

### Sprint 2.3: 9-1-1 / Emergency Routing Fields (Week 7)
*Consolidates: Essex MSAG/ESN + Kansas ESN_L/R/MSAGCO_L/R/GEOMSAGL/R*

| ID | Task | Effort | Source | Dependencies |
|----|------|--------|--------|--------------|
| 2.3.1 | Per-side ESN (ESN_L, ESN_R) + county-wide vs. per-segment | M | ESS/KS | 2.2.4 |
| 2.3.2 | Per-side MSAG Community (MSAGCO_L, MSAGCO_R) | M | KS/ESS | 2.3.1 |
| 2.3.3 | PSAP (Public Safety Answering Point) per address/segment | M | ESS | 2.3.1 |
| 2.3.4 | GEOMSAG flag (geometric vs. tabular MSAG) | S | KS | 2.3.2 |

### Sprint 2.4: Parcel & Land Use Schema (Week 8)
*Consolidates: Alexandria LANDCODE/LANDDESC + Zoning + Neighborhood*

| ID | Task | Effort | Source | Dependencies |
|----|------|--------|--------|--------------|
| 2.4.1 | Land use taxonomy: 30+ types (condo garden/hi-rise/townhouse, detached, row, semi-detached, commercial, vacant, civic, etc.) | L | ALX | — |
| 2.4.2 | Zoning taxonomy: 30+ urban zones (RC/RB/R8/RA/RM/R2-5, CDD, CRMU, OCM, CL, W-1, OCH, CSL, etc.) | L | ALX | — |
| 2.4.3 | Neighborhood/district codes (40+ numeric) | M | ALX | — |
| 2.4.4 | Parcel geometry: LAND_SF, SHAPE_Area, SHAPE_Length | M | ALX | — |
| 2.4.5 | Ownership/legal: PID_RE (map-block-lot), ACCOUNTNO, PLAT, LEGAL_LOT, STATUS, PRP_NAME, OWN_NAME, OWN_ADD, INSTRUMENT | M | ALX | — |
| 2.4.6 | Parcel-address join: ADDRESS_GIS, ST_NUM, ST_ALPHA, ST_DIR, ST_NAME, ST_TYPE, UNIT | M | ALX | 2.2.1 |

### Sprint 2.5: Address Point Enhancements (Week 8-9)
*Consolidates: Essex SITECLASS + Alexandria ADD_TYPE + Kansas LOCTYPE/PLC + NENA sub-address*

| ID | Task | Effort | Source | Dependencies |
|----|------|--------|--------|--------------|
| 2.5.1 | Location type: PRIMARY (98%), ACCESS (1.6%), OTHER (0.4%), BLD/ENT/NST | M | KS/ALX/ESS | — |
| 2.5.2 | Place type (PLC): RESIDENCE, SCHOOL, RESTAURANT, OFFICE, STORE, OUTDOORS, GOVERNMENT, UNKNOWN | M | KS/ALX | 2.5.1 |
| 2.5.3 | Site classification (SITECLASS 700-850 series) with SiteType descriptions | L | ESS | — |
| 2.5.4 | Sub-address hierarchy: BLD, FLR, UNIT, ROOM, SEAT | M | KS/ESS | 2.2.1 |
| 2.5.5 | Landmark/locational: LMK, LOC, PLC | M | KS | — |
| 2.5.6 | Address metadata: STATUS, CAPTUREMETH, dates, GUID, FacilityID (SAP@county-state.org) | M | ESS | — |
| 2.5.7 | Coordinates + elevation: LONG/LAT (deg), ELEV (m), X/Y/Z (ftUS) | M | KS/ESS/ALX | — |
| 2.5.8 | Grid references: USNGRID (15-char), KSPID (19-char), Census_Block | M | KS/ESS | — |
| 2.5.9 | Highway referencing: MILEPOST, RCLMATCH (NGSEGID), RCLSIDE | M | KS | 2.2.4 |

### Sprint 2.6: Topography & Engineering Layers (Week 9)
*From Alexandria: contours, hydrants, signals, driveways*

| ID | Task | Effort | Source | Dependencies |
|----|------|--------|--------|--------------|
| 2.6.1 | Topographic contours: 10ft/2ft intervals, ELEVATION 0-280ft, DEM generation | L | ALX | M19 prep |
| 2.6.2 | Fire hydrants: HYDRANT vs STANDPIPE, spacing rules (300-500ft), pressure zones | M | ALX | — |
| 2.6.3 | Traffic signals: TRAFFIC SIGNAL, TRAFFIC POLE, PEDESTRIAN SIGNAL, LOCATION (cross street) | M | ALX | — |
| 2.6.4 | Driveways: polygons, SURFACE (Paved/Unpaved), NAMED, PARKING (On/Off/N/A) | M | ALX | — |

### Sprint 2.7: Public Safety & Admin Boundaries (Week 9-10)
*From Alexandria + Essex: beats, districts, schools, municipalities*

| ID | Task | Effort | Source | Dependencies |
|----|------|--------|--------|--------------|
| 2.7.1 | Police beats (16 polygons) + reporting districts (165 hierarchical codes) | M | ALX | — |
| 2.7.2 | School attendance zones (18 polygons with NAME/ADDRESS) | M | ALX | — |
| 2.7.3 | Municipality/place names: 15+ (Essex) + 500+ (KS) + unincorporated support | M | ESS/KS | 2.2.6 |
| 2.7.4 | City/county boundary polygons for clipping/extent | S | ALX/KS | — |
| 2.7.5 | Cross-county/state routes: STATE_L≠STATE_R, COUNTY_L≠COUNTY_R | M | KS | 2.2.6 |

---

## 🎯 Phase 3: Validation, Calibration & Regional Engine (Weeks 11-18)

**Goal**: Build validation framework with empirical targets, implement M15-M18 persistence/regional features

### Sprint 3.1: Validation Framework & Calibration Targets (Week 11-12)
*All empirical distributions from three reference datasets*

| ID | Task | Effort | Source | Dependencies |
|----|------|--------|--------|--------------|
| 3.1.1 | Validation metrics engine: compare synthetic vs. real morphology | L | All | 1.2.6 |
| 3.1.2 | Street suffix distribution validators (rural: RD 52% / urban: ST 32% / statewide: ST 35%) | M | All | 2.2.2 |
| 3.1.3 | Road class distribution validators (5-tier, 13-tier, urban) | M | All | 2.1.1 |
| 3.1.4 | Surface-by-class validators (PAVED/GRAVEL/SOIL by RDCLASS) | M | KS/ESS | 2.1.2 |
| 3.1.5 | Speed-by-class validators (70-75/55-65/25-35/35-50) | M | KS/ALX | 2.1.5 |
| 3.1.6 | One-way ratio validators (27% urban, 56% null statewide, Y/N rural) | M | All | 2.1.4 |
| 3.1.7 | Address density validators (2.6 rural, 6.1 urban, 2.6 statewide, 5-8 urban counties) | M | All | 2.2.4 |
| 3.1.8 | Land use mix validators (condos 44%, detached 19%, etc.) | M | ALX | 2.4.1 |
| 3.1.9 | Zoning mix validators (res 57%, mixed 15%, com 6%, special 3%) | M | ALX | 2.4.2 |
| 3.1.10 | LOCTYPE/PLC/SITECLASS mix validators | M | KS/ALX/ESS | 2.5.1-2.5.3 |
| 3.1.11 | Hydrant spacing / signal density / contour interval validators | M | ALX | 2.6.1-2.6.3 |
| 3.1.12 | Coordinate system validators (EPSG:2284, 4326, 3857, state plane) | M | All | — |

### Sprint 3.2: Notebook 4 — Calibration from OSM (Week 12-13)
| ID | Task | Effort | Dependencies |
|----|------|--------|--------------|
| 3.2.1 | `notebooks/04_calibrate_from_osm.ipynb` — inverse problem, parameter sampling | L | 3.1.1 |
| 3.2.2 | Latin Hypercube sampler for generation parameters | M | 3.2.1 |
| 3.2.3 | Morphology metrics computation (momepy) for training data | M | 3.2.1 |
| 3.2.4 | XGBoost inverse model: target morphology → generation parameters | L | 3.2.2-3.2.3 |
| 3.2.5 | Spatial regression for parameter sensitivity | M | 3.2.3 |

### Sprint 3.3: M15 — Core Persistence & Versioning (Week 13-14)
| ID | Task | Effort | Dependencies |
|----|------|--------|--------------|
| 3.3.1 | Metadata layer with semantic versioning in GeoPackage | M | — |
| 3.3.2 | PostGIS versioning table + migration scripts | M | — |
| 3.3.3 | `synthgis version` CLI (list, show, diff, tag) | M | 3.3.1 |
| 3.3.4 | Changelog schema in metadata | S | 3.3.1 |
| 3.3.5 | QGIS diff layer generation | M | 3.3.1 |

### Sprint 3.4: M16 — Incremental Expansion Engine (Week 14-15)
| ID | Task | Effort | Dependencies |
|----|------|--------|--------------|
| 3.4.1 | `TownExpander` class (radial, corridor, infill, satellite) | L | 3.3.1 |
| 3.4.2 | Topology-preserving layer merge logic | L | 3.4.1 |
| 3.4.3 | `synthgis expand` CLI with all modes | M | 3.4.1 |
| 3.4.4 | Expansion profiles config (suburban, urban, rural, corridor) | M | 3.4.1 |
| 3.4.5 | Density gradient and growth trigger configs | M | 3.4.1 |

### Sprint 3.5: M17 — Regional Assembly & Merging (Week 15-17)
| ID | Task | Effort | Dependencies |
|----|------|--------|--------------|
| 3.5.1 | `RegionAssembler` class | L | 3.4.2 |
| 3.5.2 | Connector infrastructure (highway, rail, arterial) | L | 3.5.1 |
| 3.5.3 | Service boundary harmonization (regional PSAP, mutual aid) | M | 3.5.1 |
| 3.5.4 | `synthgis assemble-region` CLI | M | 3.5.1 |
| 3.5.5 | Regional routing graph generation | L | 3.5.2 |
| 3.5.6 | Kansas 105-county / 500-muni scope integration | M | 3.5.1 |

### Sprint 3.6: M18 — Advanced Growth Simulation (Week 17-18)
| ID | Task | Effort | Dependencies |
|----|------|--------|--------------|
| 3.6.1 | Time-travel queries (town at version X) | M | 3.3.1 |
| 3.6.2 | Scenario branching (what-if analysis) | M | 3.6.1 |
| 3.6.3 | Cellular automata / agent-based growth simulation | L | 3.4.1 |
| 3.6.4 | Automated calibration from OSM (inverse problem) | L | 3.2.4 |
| 3.6.5 | Export to CityJSON / 3D Tiles / Cesium | M | 1.4.1 |
| 3.6.6 | SynthCCD integration at specific versions | M | 1.4.4 |

---

## 🎯 Phase 4: Library Integration & Advanced Features (Weeks 19-28)

**Goal**: M19-M22 — Raster/terrain, H3 indexing, ESDA/ML, cartography/geocoding

### Sprint 4.1: M19 — Raster & Terrain Integration (Week 19-21)
| ID | Task | Effort | Dependencies |
|----|------|--------|--------------|
| 4.1.1 | `terrain.py` module (DEM loading, slope/aspect, flow accumulation) | L | 2.6.1 |
| 4.1.2 | Integrate `rasterio`, `rasterstats`, `rioxarray`, `xarray`, `h5netcdf` | M | 4.1.1 |
| 4.1.3 | DEM-constrained street generation (grade limits, ridge/valley alignment) | L | 4.1.1 |
| 4.1.4 | DEM-derived hydrology (replace procedural streams) | M | 4.1.1 |
| 4.1.5 | Terrain-informed zoning (slope/aspect suitability via rasterstats) | M | 4.1.1, 2.4.2 |
| 4.1.6 | 3D building base elevation from DEM | M | 4.1.1, 1.4.1 |
| 4.1.7 | Raster bands in GeoPackage export (DEM, slope, aspect, pop density, travel time) | M | 4.1.1 |
| 4.1.8 | `--dem` CLI flag for `generate` | S | 4.1.1 |
| 4.1.9 | `--raster-check` CLI flag for `validate` | S | 3.1.1 |

### Sprint 4.2: M20 — H3 Spatial Indexing (Week 21-22)
| ID | Task | Effort | Dependencies |
|----|------|--------|--------------|
| 4.2.1 | `h3_index.py` module (polyfill, k-ring, parent/child, isochrone aggregation) | M | — |
| 4.2.2 | Integrate `h3` library | S | 4.2.1 |
| 4.2.3 | Town partitioning into H3 grid for spatial ops | M | 4.2.1 |
| 4.2.4 | Response zones as H3 cells (SynthCCD dispatch) | M | 4.2.1, 1.4.4 |
| 4.2.5 | Isochrone computation → H3 aggregation | M | 4.2.1, 1.4.2 |
| 4.2.6 | Multi-resolution H3 for regional assembly (M17+) | M | 4.2.1, 3.5.1 |
| 4.2.7 | H3 index tables in GeoPackage export | M | 4.2.1 |
| 4.2.8 | `h3-export` CLI command | S | 4.2.1 |

### Sprint 4.3: M21 — ESDA Validation & ML Calibration (Week 22-24)
| ID | Task | Effort | Dependencies |
|----|------|--------|--------------|
| 4.3.1 | `validation/morphology.py` (Moran's I, LISA, Getis-Ord G*) | M | 3.1.1 |
| 4.3.2 | Integrate `esda`, `spreg`, `libpysal` | M | 4.3.1 |
| 4.3.3 | `calibration/` package (sampler, metrics, trainer, inverse) | L | 3.2.1 |
| 4.3.4 | Integrate `xgboost`, `statsmodels`, `scikit-learn` | M | 4.3.3 |
| 4.3.5 | Morphology metrics (momepy) for training data | M | 3.2.3 |
| 4.3.6 | XGBoost inverse model: target morphology → generation params | L | 4.3.3, 4.3.5 |
| 4.3.7 | Spatial regression for parameter sensitivity | M | 4.3.2 |
| 4.3.8 | `calibrate` CLI command with OSM target city | M | 4.3.6 |

### Sprint 4.4: M22 — Cartographic Visualization & Geocoding (Week 24-25)
| ID | Task | Effort | Dependencies |
|----|------|--------|--------------|
| 4.4.1 | `viz/mapping.py` (Cartopy publication maps) | M | — |
| 4.4.2 | Integrate `cartopy`, `geopy` | S | 4.4.1 |
| 4.4.3 | Cartographic map export: projections, scale bar, north arrow, graticules | M | 4.4.1 |
| 4.4.4 | Synthetic address validation against Nominatim/Photon | M | 2.5.7 |
| 4.4.5 | `export-map` CLI command | M | 4.4.3 |
| 4.4.6 | Batch geocoding validation for QA | M | 4.4.4 |

---

## 📦 Dependency Graph (Critical Path)

```
Phase 1 (CI/CD, RefData, Docs, Scaffolding)
    │
    ├─→ Phase 2.1-2.3 (Street Schema + Addressing + 911) ───┐
    │                                                       │
    ├─→ Phase 2.4-2.5 (Parcel + Address Points) ────────────┼──→ Phase 3.1 (Validation Targets)
    │                                                       │        │
    ├─→ Phase 2.6-2.7 (Topography + Admin Boundaries) ──────┘        │
    │                                                                │
    └─→ Phase 3.2 (Calibration Notebook) ←──────────────────────────┘
                │
                ▼
    Phase 3.3-3.6 (M15-M18: Persistence, Expansion, Regional, Growth)
                │
                ▼
    Phase 4.1-4.4 (M19-M22: Terrain, H3, ESDA/ML, Cartography)
```

**Critical Path Length**: ~28 weeks (7 months) with single developer
**Parallelizable**: Phase 2 sprints can run in parallel with 2-3 developers

---

## 🎯 Recommended Team Allocation

| Role | Phase 1 | Phase 2 | Phase 3 | Phase 4 |
|------|---------|---------|---------|---------|
| **Core Engine Dev** | CI/CD, Scaffolding | Schema design (2.1-2.3) | M15-M18 engine | M19-M20 |
| **Data/Validation Dev** | RefData infra, Notebooks | Schema impl (2.4-2.7) | Validation (3.1), Calibration (3.2) | M21 (ESDA/ML) |
| **Geo/3D Dev** | 3D Buildings, Routing API | Topography (2.6), Boundaries (2.7) | Regional (3.5), Growth (3.6) | M22 (Carto), M19 (Terrain) |

---

## ✅ Definition of Done per Phase

| Phase | Criteria |
|-------|----------|
| **Phase 1** | CI passes, notebooks render, Docker builds, 3 reference datasets curated, scaffolding features demo-able |
| **Phase 2** | All schema extensions implemented, synthetic output matches reference attribute structures, unit tests for each field |
| **Phase 3** | Validation suite runs against all 3 reference datasets, calibration notebook produces parameter sets, M15-M18 CLIs functional |
| **Phase 4** | Terrain-constrained generation works, H3 indexing operational, ML calibration converges, publication maps export |

---

## 📝 Notes & Risk Mitigation

1. **Schema unification risk**: Kansas (13-tier), Essex (5-tier), Alexandria (SEG_TYPE) have different classifications → design unified enum with mapping tables in Sprint 2.1.1
2. **Coordinate system multiplicity**: EPSG:2284 (ftUS), 4326 (WGS84), 3857 (WebMercator), state planes → implement CRS abstraction layer early
3. **NENA compliance**: Kansas is full NG911 compliant; Essex/Alexandria are partial → use Kansas as gold standard for 9-1-1 fields
4. **Scale difference**: Kansas = 392K segments, 1M addresses; Essex = 2.8K/7.4K; Alexandria = 5.6K/34K → validation must be scale-aware
5. **POI sparsity**: Kansas PLC 97% null, Alexandria has rich parcels → plan external POI enrichment (OSM, etc.) in M21
6. **Large dependencies**: `momepy`, `esda`, `xgboost`, `cartopy` — use conda/micromamba for faster installs in CI

---

*Generated: $(date) | SynthGIS v0.1.0 | NENA-STA-006.3-2026 compliant*