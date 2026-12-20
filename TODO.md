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
| **M10** | Documentation + Notebooks + CI/CD | ✅ Done |
| **M11** | 3D Buildings (NENA-REQ-003.1) | ✅ Done |
| **M12** | Routing API (FastAPI) | ✅ Done |
| **M13** | LoST Protocol (RFC 5222) | ✅ Done |
| **M14** | SynthCCD Integration | ⏸️ Deferred |
| **M15** | Core Persistence & Versioning | ✅ Done |
| **M16** | Incremental Expansion Engine | ✅ Done |
| **M17** | Regional Assembly & Merging | ✅ Done |
| **M18** | Advanced Growth Simulation | ✅ Done |
| **M19** | Raster & Terrain Integration | ✅ Done |
| **M20** | H3 Spatial Indexing | ✅ Done |
| **M21** | ESDA Validation & ML Calibration | ✅ Done |
| **M22** | Cartographic Visualization & Geocoding | ✅ Done |

### Remaining Tasks (M10-M14)

- [X] Create example notebooks in `notebooks/`
  - [X] `01_explore_morphology.ipynb` — Analyze real city morphology for parameter calibration
  - [X] `02_design_town.ipynb` — Interactive town design with config
  - [X] `03_validate_output.ipynb` — Validation visualization
- [x] Add GitHub Actions CI workflow (`.github/workflows/ci.yml`)
- [x] Add pre-commit hooks (`.pre-commit-config.yaml`)
- [x] Publish to PyPI (optional)
- [x] Create Dockerfile for reproducible containerized runs
- [x] **3D Buildings**: Complete gabled/hipped roof geometry, CityJSON export, DEM integration
- [x] **Routing API**: Add turn restrictions, multimodal (pedestrian/bike), traffic simulation
- [x] **LoST Service**: Full RFC 5222 compliance, recursive queries, SOAP bindings
- [ ] **SynthCCD Integration** (deferred to post-M22):
  - [ ] Create `SynthGISAddressProvider` in SynthCCD
  - [ ] Add `--synthgis-town` / `--synthgis-graph` CLI flags to SynthCCD
  - [ ] Implement routing-based travel times
  - [ ] Implement service boundary dispatch
  - [ ] Implement population surface weighting
  - [ ] End-to-end integration test
  - [ ] Update both USERSGUIDE.md files

### Reference Data — Realism Checkers ✅ COMPLETE

Open access data from real sources (GeoPackage, GeoJSON, shapefile, etc.)
downloaded and parked in `src/synthgis/reference_data/` to use as realism
checkers when validating synthetic output.

- [x] Identify open access data sources for real city data
  - [x] OpenStreetMap extracts (GeoFabrik) — streets, buildings, boundaries
  - [x] US Census TIGER/Line — roads, address ranges, boundaries
  - [x] OpenAddresses — address points
  - [x] Natural Earth — populated places, admin boundaries
  - [x] USGS The National Map / city open-data portals — local parcels, footprints, zones
- [x] Create `src/synthgis/reference_data/` folder to park downloaded gpkg/geojson data
  - [x] Add `__init__.py` and `README.md` with source/license conventions
  - [x] Add per-city `SOURCES.md` (source, license, download URL, date fetched)
  - [x] Add large binary data files to `.gitignore` (via `.dockerignore`)
- [x] Add download scripts to fetch open access gpkg/geojson data for realism checker cities
- [x] Curate 2–3 sample real-city datasets (small town, suburban, urban core)
  - [x] Street networks (Essex, Alexandria, Kansas)
  - [x] Building footprints (Alexandria parcels)
  - [x] Address points / address ranges (all three)
  - [x] Boundaries (city limits, neighborhoods, response zones — Alexandria + Kansas)
- [x] Use real data as realism checkers in validation (compare synthetic street, building, address, and boundary morphology against real targets)
- [x] Document data sources, licenses, and download URLs in `reference_data/README.md`

**Curated datasets (as of 2026-12-18):**

| City/Region | Type | CRS | Streets | Addresses | Parcels | Other layers | SOURCES.md |
| ----------- | ---- | --- | ------- | --------- | ------- | ------------ | ---------- |
| **Essex County, VA** | Rural county | EPSG:2284 (ftUS) | 2,853 | 7,439 | — | — | ✅ |
| **Alexandria, VA** | Urban city | EPSG:4326 | 5,677 | 34,490 | 47,414 | Hydrants, signals, driveways, contours, police, schools | ✅ |
| **Kansas Statewide** | Statewide | EPSG:3857 | 392,663 | 1,035,861 | — | — | ✅ |
| **Coffeyville, KS** | Small town | EPSG:4326 | TIGER/Line + OSM | — | — | — | ✅ |
| **Lawrence, KS** | Small town | EPSG:4326 | TIGER/Line + OSM | — | — | — | ✅ |

### Essex County, VA — Realism Enhancement Tasks (from reference data analysis)

Reference datasets loaded: `RoadCenterlines20230524_-2025782709715331295.gpkg` (2,853 segments) and `Addresses20230726_-4207991543446664081.gpkg` (7,439 points) — both in NAD83 Virginia South ftUS (EPSG:2284).

#### Road Network Enhancements
- [x] **Road classification hierarchy**: Implement 5-tier classification (Highway → Major Arterial → Minor Arterial → Local → Service) matching NENA functional classes; add `ROADCLASS` and `Classification` (Primary/Secondary/Tertiary/Unimproved) attributes to synthetic streets
- [x] **Surface type modeling**: Add surface attribute (ASPHALT, GRAVEL, DIRT) with probabilities by road class; rural locals = higher gravel/dirt %
- [x] **One-way streets**: Support `ONEWAYDIR` (Y/N) with directionality; arterials/divided highways more likely one-way
- [x] **Route numbering systems**: Generate Federal (US Routes), State, and County route numbers (`FEDROUTE`, `STROUTE`, `CTYROUTE`) with proper signage conventions
- [x] **Address ranges per segment**: Implement left/right address ranges (`FROMLEFT`, `TOLEFT`, `FROMRIGHT`, `TORIGHT`) with parity (`Parity_L`, `Parity_R`) for CLDXF compliance
- [x] **Street name components**: Full parsing/generation of `ST_PREDIR`, `STREETNAME`, `ST_POSTYP`, `ST_POSTDIR` with 24 suffix types (RD, DR, LN, ST, TRL, BLVD, HWY, CIR, CT, PL, AVE, LNDG, WAY, ROW, TER, GDNS, EST, PARK, LOOP, GDN, RL, PK)
- [x] **Municipality left/right**: Support different municipalities on each side of street (`MUNILEFT`, `MUNIRIGHT`) for boundary-straddling roads
- [x] **MSAG/ESN per segment**: Add `MSAGLEFT`, `MSAGRIGHT`, `ESNLEFT`, `ESNRIGHT` for 9-1-1 routing accuracy
- [x] **Road ownership/maintenance**: `OWNEDBY`, `MAINTBY` fields for jurisdictional realism
- [x] **Length & geometry**: Compute and store segment length; support MultiLineString geometry

#### Address Point Enhancements
- [x] **Full address componentization**: Generate `ADDRNUM`, `ADDRNUMSUF`, `PREADDRNUM`, `ST_PREDIR`, `STREETNAME` (as `FULLNAME`), `ST_POSTYP`, `ST_POSDIR`, `ST_POSTYP_FULL`, `ST_PREDIR_FULL` matching NENA CLDXF
- [x] **Unit/subaddress support**: `UNITTYPE` (APT, STE, LOT, BLDG, etc.), `UNITID`, `Floor` for multi-unit structures
- [x] **Site classification taxonomy**: Implement SITECLASS codes (700-series: residential/commercial; 710: industrial; 720: commercial; 730: education; 740: public safety; 750: utility; 760: financial; 780: postal; 790: general building; 800: medical; 810: aviation; 820: recreation; 830: government; 840: other; 850: water) with descriptive `SiteType`
- [x] **Emergency service zones**: Per-address `ESN` (Emergency Service Number), `PSAP` (Public Safety Answering Point), `MSAG` (Master Street Address Guide community) — multiple ESNs per county, multiple PSAPs, multiple MSAG communities
- [x] **Municipality/place names**: 15+ distinct municipalities/places (Supply, Champlain, Hustle, Tappahannock, Dunnsville, Center Cross, Loretto, Caret, Bowling Green, Saint Stephens Church, Millers Tavern, Bruington, Laneview, Outside County) — support unincorporated communities
- [ ] **Census block linkage**: `Census_Block` for demographic join capability
- [x] **Elevation/Z**: Store `Elev` and `Z` (US survey feet) for 3D-ready address points
- [x] **Address status & metadata**: `STATUS` (Current/Retired), `CAPTUREMETH`, `LocalityCreatedDate`, `LocalityModifiedDate`, `GUID` for lifecycle tracking
- [x] **Facility ID format**: `FacilityID` as `SAP{N}@county-state.org` pattern for NENA compliance

#### Validation & Calibration Targets (from Essex data)
- [ ] **Street type distribution**: RD (52%), DR (14%), LN (11%), ST (7%), TRL (6%), BLVD (2%), HWY (1.5%), CIR/CT/PL/AVE/LNDG/WAY/ROW/TER/GDNS/EST/PARK/LOOP/GDN (<1% each) — calibrate suffix generator
- [ ] **Road class distribution**: Highway/Major Arterial/Minor Arterial/Local/Service ratios from 2,853 segments
- [ ] **Surface by class**: Primary=100% asphalt; Secondary=mostly asphalt; Tertiary/Unimproved=significant gravel/dirt
- [ ] **Address density**: ~2.6 addresses per road segment (7,439 / 2,853); rural = lower density
- [ ] **Site class mix**: 790 (Building General) dominant; 720 (Commercial), 800 (Medical), 820 (Recreation), 830 (Government), 710 (Industrial), 730 (Education), 740 (Public Safety) — calibrate parcel use-type generator
- [ ] **ESN/PSAP/MSAG cardinality**: Single ESN (243) county-wide; 3 PSAPs; ~10 MSAG communities — model regional 9-1-1 structure
- [ ] **Coordinate precision**: US survey feet (EPSG:2284) — ensure synthetic output supports state plane ftUS

### Alexandria, VA — Urban Realism Enhancement Tasks (from reference data analysis)

Reference datasets loaded (10 GeoJSON files, all WGS84 EPSG:4326): `ALX_Transport_Streets.geojson` (5,677 segments), `ALX_Address_Points.geojson` (34,490 points), `RealEstate_Parcels.geojson` (47,414 parcels), `ALX_Hydrants.geojson` (3,323), `ALX_Traffic_Signals.geojson` (4,905), `Driveways.geojson` (14,042), `ALX_Topographic_Contours.geojson` (4,394 contours), `ALX_Police_Beats.geojson` (16 beats), `ALX_Police_Reporting_Districts.geojson` (165 districts), `ALX_School_Boundary.geojson` (18 zones), `ALX_Boundary.geojson` (city limits).

#### Urban Street Network Enhancements
- [ ] **Urban street suffix taxonomy**: 22 suffix types with urban distribution — ST (32%), AVE (18%), RD (9%), DR (8%), LN (6%), PL (4%), CT (3%), RAMP (3%), HWY (2%), PKWY (2%), BLVD (2%), TER (1%), WAY (1%), CIR (1%), ALY (<1%), WALK (<1%), SQ (<1%), MEWS (<1%), PLZ (<1%), QUAY (<1%), PSGE (<1%) — distinct from rural Essex distribution
- [ ] **Segment type classification**: `SEG_TYPE` — OTHER CENTERLINE (standard), BRIDGE/OVERPASS, INTERSTATE, DRIVEWAY, HOV — model grade-separated and managed-lane segments
- [ ] **One-way directionality**: `ONEWAY` = BOTH (73%), FROM_TO (16%), TO_FROM (11%) — urban grid has more one-way pairs
- [ ] **Divided highways**: `DIVIDED` = YES (15%) for arterials/interstates; support median geometry
- [ ] **Reversible lanes**: `REVERSIBLE` = YES (rare) for peak-direction managed lanes
- [ ] **Speed limit distribution**: 25 mph (53%), 20 mph (28%), 35 mph (6%), 55 mph (1%), 15/30/40/50 mph (<1% each) — urban default 25, neighborhood 20, arterial 35, freeway 55
- [ ] **Address ranges per segment**: `L_FROM_ADD`, `L_TO_ADD`, `R_FROM_ADD`, `R_TO_ADD`, `BLK_NUM` (block number) for CLDXF urban addressing
- [ ] **Street name components**: `STREET_PREFIX`, `STREET_NAME`, `STREET_TYPE`, `FULL_NAME`, `L_ZIPCODE` (left-side ZIP) — full NENA parsing

#### Parcel & Land Use Enhancements (from 47,414 parcels)
- [ ] **Land use taxonomy (LANDCODE/LANDDESC)**: 30+ types with urban mix — CONDO (GARDEN) 23%, DETACHED HOUSE 19%, CONDO (HI-RISE) 17%, ROW/TOWNHOUSE 14%, SEMI-DETACHED 13%, CONDO (TOWNHOUSE) 3.5%, GENERAL COMMERCIAL 0.9%, OFFICE 0.7%, RETAIL/RESTAURANT 0.5%, VACANT RESIDENTIAL/COMMERCIAL 1%, PARKS/PLAYGROUNDS 0.5%, CHURCHES 0.3%, SCHOOLS 0.2%, CHARITABLE 0.1%, CONDO MASTER CARDS 0.6% — calibrate parcel use generator
- [ ] **Zoning taxonomy**: 30+ urban zones — RC (17%), RB (15%), R8 (9%), RA (9%), RM (6%), R2-5 (6%), CDD#9/10/1/5/16 (special districts 8%), CRMU/H/L/M/X (mixed-use corridors 7%), OCM/OCM50/OCMH (office/commercial 3%), CL (commercial local 2%), W-1 (waterfront 1%), OCH (office commercial high 1%), CSL/RT/KR/CG (special) — model form-based + use-based hybrid zoning
- [ ] **Neighborhood districts**: 40+ numeric neighborhood codes (NEIGHBORHO) for sub-city demographic/statistical areas
- [ ] **Parcel geometry attributes**: `LAND_SF` (lot size sq ft), `SHAPE__Area`, `SHAPE__Length` — lot size distribution by zone
- [ ] **Ownership & legal**: `PID_RE` (map-block-lot), `ACCOUNTNO`, `PLAT`, `LEGAL_LOT`, `STATUS`, `PRP_NAME`, `OWN_NAME`, `OWN_ADD`, `INSTRUMENT` — full cadastre linkage
- [ ] **Address on parcel**: `ADDRESS_GIS`, `ST_NUM`, `ST_ALPHA`, `ST_DIR`, `ST_NAME`, `ST_TYPE`, `UNIT` — parcel-address join key

#### Address Point Enhancements (Urban)
- [ ] **Address type classification**: `ADD_TYPE` = BLD (building, 99%), ENT (entrance, 0.5%), NST (non-standard, 0.5%) — distinguish primary structures vs. entrances vs. other
- [ ] **High density**: ~6.1 addresses per street segment (34,490 / 5,677) vs. rural 2.6 — urban density calibration
- [ ] **Multi-unit support**: Unit/apartment numbers via `UNIT` field on parcels

#### Topography & Engineering Layers
- [x] **Topographic contours**: 10-ft & 2-ft interval contours (ELEVATION 0-280 ft) — 4,394 lines for DEM generation, slope analysis, street grade constraints
- [x] **Fire hydrants**: 3,323 points — `HydrtType` = HYDRANT (standard), STANDPIPE (high-rise) — spacing rules (300-500 ft urban), flow/pressure zones
- [x] **Traffic signals**: 4,905 points — `FEATURE` = TRAFFIC SIGNAL, TRAFFIC POLE, PEDESTRIAN SIGNAL; `LOCATION` (cross street) — intersection control, signal timing phases
- [x] **Driveways**: 14,042 polygons — `SURFACE` = Paved (96%) / Unpaved (4%), `NAMED` (named vs. unnamed), `PARKING` (On Street / Off Street / N/A) — curb cut density, access management

#### Public Safety & Administrative Boundaries
- [ ] **Police beats**: 16 beats (polygon) — patrol areas, beat-level dispatch
- [ ] **Police reporting districts**: 165 districts (hierarchical codes: 011A, 011B, 011C… 202D) — granular crime reporting, CAD alignment
- [ ] **School attendance zones**: 18 polygons with `NAME` and `ADDRESS` — elementary/middle/high boundaries, walk zones
- [ ] **City boundary**: Single polygon for clipping/extent

#### Validation & Calibration Targets (from Alexandria data)
- [ ] **Urban street suffix dist.**: ST 32%, AVE 18%, RD 9%, DR 8%, LN 6%, PL 4%, CT 3%, RAMP 3%, HWY 2%, PKWY 2%, BLVD 2%, others <1% each
- [ ] **One-way ratio**: 27% one-way (FROM_TO/TO_FROM), 73% two-way (BOTH)
- [ ] **Divided highway ratio**: 15% of segments
- [ ] **Speed limit profile**: 25 mph (53%), 20 mph (28%), 35 mph (6%), 55 mph (1%)
- [ ] **Parcel land use mix**: Condos 44%, Detached 19%, Row/TH 14%, Semi-detached 13%, Commercial 3%, Vacant 1%, Civic 1%
- [ ] **Zoning mix**: Residential (RC/RB/R8/RA/RM/R2-5) 57%, Mixed-use (CRMU/CDD) 15%, Commercial/Office (OCM/CL/CG) 6%, Special (W-1/OCH/CSL) 3%
- [ ] **Address density**: 6.1 addr/segment (urban) vs. 2.6 (rural Essex)
- [ ] **Hydrant spacing**: ~300-500 ft urban grid
- [ ] **Signalized intersection density**: ~1 per 1.2 street segments
- [ ] **Contour interval**: 10 ft major, 2 ft minor — elevation range 0-280 ft
- [ ] **Coordinate system**: WGS84 geographic (EPSG:4326) — ensure lat/lon output option

### Kansas Statewide NG911 — Comprehensive Realism Enhancement Tasks (from reference data analysis)

Reference datasets loaded (2 GeoPackage files, Pseudo-Mercator EPSG:3857): `RoadCenterline_NG911_GCS.gpkg` (392,663 segments, all 105 counties, 500+ municipalities) and `AddressPoints_NG911_ALL_GCS.gpkg` (1,035,861 points) — full state NENA NG911 compliant dataset.

#### Statewide Road Network Enhancements (NENA NG911 Compliant)
- [ ] **13-tier road classification (RDCLASS)**: PRIMARY (interstate/freeway), SECONDARY (arterial), LOCAL (residential), PRIVATE, RAMP, TRAIL, ALLEY, SERVICE, WALKWAY, PARKING LOT, VEHICULAR TRAIL, OTHER, (empty/null) — hierarchical routing weights
- [ ] **58 street suffix types (STS)**: ST (35%), RD (24%), AVE (12%), DR (5%), LN (2%), HWY (2%), TER (2%), CT (1.6%), BLVD (0.7%), CIR (0.7%), RAMP (0.5%), PL (0.5%), PKWY (0.4%), WAY/TRL/LOOP/CV/TRFY/PARK/TPKE/PT/EXPY/VIA/RDG/BYP/VLG/RUN/PLZ/SQ/ALY/DL/PT/PATH/BND/CURV/HL/PASS/PRT/ROW/EXT/XING/GRV/MDWS/CTR/SPUR/ARC/MALL/VW/WALK/VIS/GLN/MNR/CRST/LNDG/HOLW/HTS — statewide diversity far exceeding city-level
- [ ] **Surface type by class**: PAVED (45%), GRAVEL (19%), SOIL (2%), MINIMUM (0.3%), PROPOSED (0.9%), null (33%) — model unpaved rural collectors, proposed plats, minimum maintenance roads
- [ ] **One-way directionality**: B=Both (41%), FT=From-To (23%), TF=To-From (10%), null (56%) — directional vs. undirected topology
- [ ] **Speed limit spectrum**: 0-75 mph — 30 mph (19%), 25 mph (11%), 55 mph (5%), 35 mph (4%), 20 mph (2%), 70/75 mph (0.7% interstate), 0 mph (52% null/unposted) — by RDCLASS
- [ ] **Address ranges per segment**: L_F_ADD, L_T_ADD, R_F_ADD, R_T_ADD with PARITY_L/R (E/O/B/Z) — full CLDXF bidirectional ranges
- [ ] **Street name components (NENA)**: PRD (pre-direction), STP (street type prefix), RD (street name), STS (street type suffix), POD (post-direction), POM (post-modifier) — 6-part parsing/generation
- [ ] **Jurisdictional left/right**: STATE_L/R, COUNTY_L/R, MUNI_L/R, UNINC_L/R (unincorporated), POSTCO_L/R, ZIP_L/R — county/municipal boundary straddling
- [ ] **9-1-1 routing fields**: ESN_L/R (Emergency Service Number), MSAGCO_L/R (MSAG Community), GEOMSAGL/R (geometric MSAG flag) — per-side ESN/MSAG
- [ ] **Elevation profile**: ELEV_F (from-node elevation), ELEV_T (to-node elevation) in meters — 3D grading, vertical clearance
- [ ] **Linear referencing**: LRSKEY (route-measure key), Shape_Leng (meters) — LRS integration, milepost calibration
- [ ] **Road metadata**: STATUS, TRAVEL (travel direction), EXCEPTION (address range exceptions), NOTES, RD_RENDER (cartographic render class), NGSEGID/NGKSSEGID (NENA/Kansas segment IDs), SUBMIT/SUBMITID (data stewardship)
- [ ] **Coordinate system**: Web Mercator (EPSG:3857) meters — tile-friendly, global extent

#### Statewide Address Point Enhancements (NENA NG911 Compliant)
- [ ] **Location type (LOCTYPE)**: PRIMARY (98%, main structure), ACCESS (1.6%, driveway/access point), OTHER (0.4%), null — distinguish entry types
- [ ] **Place type (PLC)**: RESIDENCE (0.5%), SCHOOL (0.002%), OFFICE/STORE/OUTDOORS/GOVERNMENT/RESTAURANT/UNKNOWN (rare) — mostly null (97%), sparse POI tagging
- [ ] **Full NENA address components**: HNO (house number), HNS (suffix), PRD, STP, RD, STS, POD, POM — matches road schema for join
- [ ] **Sub-address hierarchy**: BLD (building), FLR (floor), UNIT, ROOM, SEAT — high-rise/commercial precision
- [ ] **Landmark/locational**: LMK (landmark name), LOC (location description), PLC (place type) — supplemental locating
- [ ] **9-1-1 fields**: ESN, MSAGCO, POSTCO, ZIP, ZIP4 — emergency routing
- [ ] **Coordinates & elevation**: LONG, LAT (decimal degrees), ELEV (meters) — redundant geocoding, 3D
- [ ] **Grid references**: USNGRID (US National Grid 15-char), KSPID (Kansas parcel ID 19-char) — military/parcel cross-ref
- [ ] **Highway referencing**: MILEPOST (highway milepost), RCLMATCH (matched road segment NGSEGID), RCLSIDE (L/R) — linear reference
- [ ] **Metadata**: STEWARD, L_UPDATE/EFF_DATE/EXP_DATE, UPDATEBY, ADDURI (address URI), UNINC (unincorporated), NOTES, SUBMIT/SUBMITID, GEOMSAG, NGADDID/NGKSADDID (NENA/Kansas address IDs)
- [ ] **Density**: ~2.6 addr/segment statewide (1.04M / 393K) — rural dominant, urban pockets 10-20x higher

#### County & Municipal Scope (for Regional Assembly)
- [ ] **All 105 counties** with segment counts: Sedgwick (38K), Johnson (38K), Wyandotte (14K), Shawnee (14K), Leavenworth (12K), Douglas (11K), Butler (9K), Saline (7K), Cowley (6.8K), Lyon (6.7K)…
- [ ] **500+ municipalities**: UNINCORPORATED (47%), Wichita (6.4%), Kansas City (3.3%), Overland Park (2.9%), Topeka (2.4%), Olathe (2.0%), Lawrence (1.7%), Salina (1.0%), Shawnee (1.0%), Lenexa (1.0%)… — urban/rural mix
- [ ] **Cross-county routes**: STATE_L ≠ STATE_R (border roads), COUNTY_L ≠ COUNTY_R — regional connectors

#### Validation & Calibration Targets (from Kansas statewide)
- [ ] **RDCLASS mix**: null 52%, LOCAL 32%, SECONDARY 8%, PRIMARY 4%, PRIVATE 1.6%, RAMP 0.7%, OTHER 0.9%, ALLEY/PARKING/SERVICE/TRAIL/WALKWAY/VEHICULAR TRAIL <0.1%
- [ ] **STS suffix distribution**: 58 types, top 5 = 78% (ST, RD, AVE, DR, LN) — long tail of rural/unique types
- [ ] **Surface by RDCLASS**: PRIMARY=99% PAVED; SECONDARY=90% PAVED/10% GRAVEL; LOCAL=60% PAVED/35% GRAVEL/5% SOIL; PRIVATE=40% PAVED/50% GRAVEL
- [ ] **Speed by RDCLASS**: PRIMARY=70-75 mph; SECONDARY=55-65 mph; LOCAL=25-35 mph; RAMP=35-50 mph
- [ ] **One-way by RDCLASS**: PRIMARY=mostly B (divided); SECONDARY=some FT/TF pairs; LOCAL=mostly B
- [ ] **Address density by county**: Urban (Johnson/Sedgwick) ~5-8/segment; Rural ~0.5-2/segment
- [ ] **LOCTYPE mix**: PRIMARY 98%, ACCESS 1.6%, OTHER 0.4% — access points for long driveways
- [ ] **PLC sparsity**: 97% null — POI enrichment needed from external sources
- [ ] **Coordinate systems**: EPSG:3857 input → support output in 3857, 4326, state plane (KS zones)

### Remaining Tasks (M15-M18)

- [x] **M15 - Core Persistence & Versioning**
  - [x] Metadata layer with semantic versioning in GeoPackage
  - [x] PostGIS versioning table + migration scripts
  - [x] `synthgis version` CLI (list, show, diff, tag)
  - [x] Changelog schema in metadata
  - [x] QGIS diff layer generation
- [x] **M16 - Incremental Expansion Engine**
  - [x] `TownExpander` class (radial, corridor, infill, satellite)
  - [x] Topology-preserving layer merge logic
  - [x] `synthgis expand` CLI with all modes
  - [x] Expansion profiles config (suburban, urban, rural, corridor, transit-oriented)
  - [x] Density gradient and growth trigger configs
- [x] **M17 - Regional Assembly & Merging**
  - [x] `RegionAssembler` class
  - [x] Connector infrastructure (highway, rail, arterial)
  - [x] Service boundary harmonization (regional PSAP, mutual aid)
  - [x] `synthgis assemble-region` CLI
  - [x] Regional routing graph generation
- [x] **M18 - Advanced Growth Simulation**
  - [x] Time-travel queries (town at version X)
  - [x] Scenario branching (what-if analysis)
  - [x] Cellular automata / agent-based growth simulation
  - [x] Automated calibration from OSM (inverse problem) - M10 notebook 04
  - [x] Export to CityJSON / 3D Tiles / Cesium - CityJSON (M11), 3D Tiles (M18)
  - [ ] SynthCCD integration at specific versions - deferred to post-M22

### Remaining Tasks (M19-M22: Library Integration)

- [x] **M19 - Raster & Terrain Integration**
  - [x] Add `terrain.py` module (DEM loading, slope/aspect, flow accumulation)
  - [x] Integrate `rasterio`, `rasterstats`, `rioxarray`, `xarray`, `h5netcdf`
  - [x] DEM-constrained street generation (grade limits, ridge/valley alignment)
  - [x] DEM-derived hydrology (flow accumulation → stream derivation)
  - [x] Terrain-informed zoning (slope/aspect suitability via rasterstats)
  - [x] 3D building base elevation from DEM
  - [x] Raster band export (GeoTIFF bands: elevation, slope, aspect)
  - [x] `--dem` CLI flag for `generate` command
  - [x] `--raster-check` CLI flag for `validate` command
- [x] **M20 - H3 Spatial Indexing**
  - [x] Add `h3_index.py` module (polyfill, k-ring, parent/child, isochrone aggregation)
  - [x] Integrate `h3` library
  - [x] Town partitioning into H3 grid for spatial operations
  - [x] Response zones as H3 cells (SynthCCD dispatch integration)
  - [x] Isochrone computation → H3 aggregation
  - [x] Multi-resolution H3 for regional assembly (M17+)
  - [x] H3 index tables in GeoPackage export
  - [x] `h3` CLI command (partition, zones, dispatch, resolution)
- [x] **M21 - ESDA Validation & ML Calibration**
  - [x] Add `validation/morphology.py` (Moran's I, LISA, Getis-Ord G*)
  - [x] Integrate `esda`, `spreg`, explicit `libpysal`
  - [x] Add `calibration/` package (sampler, metrics, trainer, inverse)
  - [x] Integrate `xgboost`, `statsmodels`, `scikit-learn`
  - [x] Latin Hypercube parameter sampling for calibration
  - [x] Morphology metrics computation (momepy) for training data
  - [x] XGBoost inverse model: target morphology → generation parameters
  - [x] Spatial regression for parameter sensitivity analysis
  - [x] `calibrate` CLI command (sample, metrics, train, inverse, sensitivity)
  - [x] Notebook: `04_calibrate_from_osm.ipynb` (completed in M10)
- [x] **M22 - Cartographic Visualization & Geocoding**
  - [x] Add `viz/mapping.py` (Cartopy publication maps)
  - [x] Integrate `cartopy`, `geopy`
  - [x] Cartographic map export: projections, scale bar, north arrow, graticules
  - [x] Synthetic address validation against Nominatim/Photon
  - [x] `export-map` CLI command
  - [x] Batch geocoding validation for QA

---

## ⚠️ Known Issues / Notes

1. **Windows pip SSL timeouts** — Use `uv` or `conda` instead of raw `pip`
2. **Executable permissions** — Windows may fail on script installs; `uv` handles this better
3. **PostGIS QC** — Requires running PostgreSQL/PostGIS instance (optional)
4. **Large dependencies** — `scipy`, `scikit-learn`, `momepy` take time to compile; conda binaries are faster

---

*SynthGIS v0.1.0 — NENA-STA-006.3-2026 compliant synthetic city generator*
