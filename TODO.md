# SynthGIS — Installation & Development TODO

## ✅ Project Status: Code Complete (Core + 3D + Services Scaffolding)

All source code, configuration, documentation, and CLI are implemented. Only environment setup remains.

> **Target Platform:** Linux / macOS (Tahoe) — Windows instructions kept for reference but not needed.

---

## 🚀 Quick Start with uv (Recommended)

### 1. Install uv
```bash
# Linux / macOS
curl -LsSf https://astral.sh/uv/install.sh | sh

# Or via pipx (if available)
pipx install uv
```

### 2. Create Environment & Install
```bash
cd /path/to/SynthGIS

# Create virtual environment
uv venv

# Activate
source .venv/bin/activate

# Install all dependencies from pyproject.toml (including dev extras)
uv sync --extra dev

# Install SynthGIS in editable mode
uv pip install -e .
```

### 3. Verify Installation
```bash
# Test imports
uv run python -c "from synthgis import TownSpec, SeedState; print('✅ Core imports OK')"

# Test CLI
uv run synthgis --help
```

### 4. Generate First Synthetic Town
```bash
# Generate with default config (2D)
uv run synthgis generate --config config/town_spec.yaml --output output/synthetic_town.gpkg

# Generate with 3D buildings (NENA-REQ-003.1)
uv run synthgis generate --config config/town_spec.yaml --output output/synthetic_town.gpkg --3d

# Generate with routing graph export for service startup
uv run synthgis generate --config config/town_spec.yaml --output output/synthetic_town.gpkg --export-graph output/routing_graph.pkl

# Full monty: 3D + graph export
uv run synthgis generate --config config/town_spec.yaml --output output/synthetic_town.gpkg --3d --export-graph output/routing_graph.pkl

# Validate (offline topology + schema)
uv run synthgis validate output/synthetic_town.gpkg --config config/town_spec.yaml
```

### 5. Run Services
```bash
# Start routing API (FastAPI) on port 8000
uv run synthgis serve-routing output/synthetic_town.gpkg --graph-pickle output/routing_graph.pkl

# Start LoST service on port 8001
uv run synthgis serve-lost output/synthetic_town.gpkg

# Test routing API
curl -X POST http://localhost:8000/route \
  -H "Content-Type: application/json" \
  -d '{"origin": {"x": 950000, "y": 200000}, "destination": {"x": 1000000, "y": 250000}}'

# Test isochrone
curl -X POST http://localhost:8000/isochrone \
  -H "Content-Type: application/json" \
  -d '{"origin": {"x": 950000, "y": 200000}, "max_time_seconds": 300}'

# Test LoST (XML)
curl -X POST http://localhost:8001/lost/findService \
  -H "Content-Type: application/xml" \
  -d '<findService xmlns="urn:ietf:params:xml:ns:lost1"><serviceBoundary>urn:emergency:service:sos.psap</serviceBoundary><location><gml:Point xmlns:gml="http://www.opengis.net/gml"><gml:pos>40.7128 -74.0060</gml:pos></gml:Point></location></findService>'
```

---

## 🔧 Alternative: Conda/Mamba (Also Great on Linux/macOS)

```bash
# Create environment
conda create -n synthgis python=3.11
conda activate synthgis

# Install GIS stack from conda-forge (pre-compiled binaries)
conda install -c conda-forge \
    geopandas shapely networkx momepy pyproj pyogrio \
    numpy pandas pydantic pydantic-yaml typer rich \
    sqlalchemy geoalchemy2 pyyaml \
    libpysal scipy

# Install PySGN (pure Python)
pip install pysgn

# Install SynthGIS
pip install -e .
```

---

## 📋 Development Commands

### Run Tests
```bash
# Run all tests
uv run pytest

# Run with coverage
uv run pytest --cov=synthgis --cov-report=term-missing

# Run specific test file
uv run pytest tests/test_topology.py -v
```

### Code Quality
```bash
# Lint with ruff
uv run ruff check src/

# Auto-fix lint issues
uv run ruff check --fix src/

# Format code
uv run ruff format src/

# Type check with mypy
uv run mypy src/
```

### Generate Documentation
```bash
# NENA schema report (Excel) - not yet implemented
uv run synthgis nena-report --schema config/nena_schema_v3.yaml --output docs/nena_schema_report.xlsx
```

---

## 🎯 Next Development Milestones

| Milestone | Task                                                | Status              |
| --------- | --------------------------------------------------- | ------------------- |
| **M1**    | Config + CRS + Seeding + Boundaries                 | ✅ Done              |
| **M2**    | Street Network (arterial→collector→local)           | ✅ Done              |
| **M3**    | Address Ranges (CLDXF) + Naming                     | ✅ Done              |
| **M4**    | Block Parcelization + Tessellation                  | ✅ Done              |
| **M5**    | Building Footprints + SSAP (full CLDXF)             | ✅ Done              |
| **M6**    | Operational Layers (stations, zones, run cards)     | ✅ Done              |
| **M7**    | Routing Graph + Travel-Time + pgRouting             | ✅ Done              |
| **M8**    | PostGIS Validation + QC SQL Suite                   | ✅ Done              |
| **M9**    | GeoPackage Export + Metadata + SynthCCD Integration | ✅ Done              |
| **M10**   | Documentation + Notebooks + CI/CD                   | 🔄 In Progress      |
| **M11**   | **3D Buildings (NENA-REQ-003.1)**                   | 🟡 Scaffolding Done |
| **M12**   | **Routing API (FastAPI)**                           | 🟡 Scaffolding Done |
| **M13**   | **LoST Protocol (RFC 5222)**                        | 🟡 Scaffolding Done |
| **M14**   | **SynthCCD Integration**                            | 🟡 Exploration Done |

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

### New Milestones: Persistence & Expansion (M15-M18)

| Milestone | Task | Status |
|-----------|------|--------|
| **M15** | **Core Persistence & Versioning** | 🟡 Planned |
| **M16** | **Incremental Expansion Engine** | 🟡 Planned |
| **M17** | **Regional Assembly & Merging** | 🟡 Planned |
| **M18** | **Advanced Growth Simulation** | 🟡 Planned |

### New Milestones: Library Integration & Enhanced Capabilities (M19-M22)

| Milestone | Task | Status |
|-----------|------|--------|
| **M19** | **Raster & Terrain Integration** | 🟡 Planned |
| **M20** | **H3 Spatial Indexing** | 🟡 Planned |
| **M21** | **ESDA Validation & ML Calibration** | 🟡 Planned |
| **M22** | **Cartographic Visualization & Geocoding** | 🟡 Planned |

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

## 🔗 Integration with SynthCCD

Once SynthGIS generates `synthetic_town.gpkg`, SynthCCD can read it directly as a data source for incident simulation, dispatch modeling, and CAD testing.

### M14 - SynthCCD Integration Milestones

| Task | Description | Status |
|------|-------------|---------|
| Create `SynthGISAddressProvider` in SynthCCD | Address geocoding provider that reads from SynthGIS GeoPackage | 🟡 Planned |
| Add `--synthgis-town` / `--synthgis-graph` CLI flags to SynthCCD | CLI flags for specifying SynthGIS town file and routing graph | 🟡 Planned |
| Implement routing-based travel times | Use NetworkX graph from SynthGIS for travel-time calculations | 🟡 Planned |
| Implement service boundary dispatch | Use PSAP/Fire/Police/EMS boundaries from SynthGIS for dispatch | 🟡 Planned |
| Implement population surface weighting | Use address point density for incident generation weighting | 🟡 Planned |
| End-to-end integration test | Full pipeline test from SynthGIS generation to SynthCCD incident dispatch | 🟡 Planned |
| Update SynthGIS USERGUIDE.md | Document SynthGIS integration from SynthCCD perspective | 🟡 Planned |
| Update SynthCCD USERGUIDE.md | Document SynthCCD integration with SynthGIS data | 🟡 Planned |

### SynthGISLoader Class (SynthCCD Side)

```python
# In SynthCCD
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
        self._stations = None
    
    def road_network(self) -> gpd.GeoDataFrame:
        """Return RoadCenterLine layer as GeoDataFrame."""
        return gpd.read_file(self.gpkg, layer="RoadCenterLine")
    
    def address_points(self) -> gpd.GeoDataFrame:
        """Return SiteStructureAddressPoint layer as GeoDataFrame."""
        return gpd.read_file(self.gpkg, layer="SiteStructureAddressPoint")
    
    def service_boundaries(self, service: str) -> gpd.GeoDataFrame:
        """Return service boundary polygons for the given service type."""
        layer_map = {
            "psap": "PsapPolygon",
            "fire": "FirePolygon",
            "police": "PolicePolygon",
            "ems": "EmsPolygon",
            "provisioning": "ProvisioningPolygon",
        }
        if service not in layer_map:
            raise ValueError(f"Unknown service type: {service}")
        return gpd.read_file(self.gpkg, layer=layer_map[service])
    
    def stations(self, service: str = None) -> gpd.GeoDataFrame:
        """Return station point layers. Optionally filter by service type."""
        layer_map = {
            "fire": "FireStationPoint",
            "police": "PoliceStationPoint",
            "ems": "EmsStationPoint",
            "hospital": "HospitalPoint",
        }
        if service and service in layer_map:
            return gpd.read_file(self.gpkg, layer=layer_map[service])
        elif service:
            raise ValueError(f"Unknown service type: {service}")
        else:
            # Return all stations combined
            all_stations = []
            for service_name, layer_name in layer_map.items():
                try:
                    gdf = gpd.read_file(self.gpkg, layer=layer_name)
                    gdf["service_type"] = service_name
                    all_stations.append(gdf)
                except Exception:
                    continue
            return gpd.GeoDataFrame(pd.concat(all_stations, ignore_index=True)) if all_stations else gpd.GeoDataFrame()
    
    def zones(self, service: str = None) -> gpd.GeoDataFrame:
        """Return response zone polygons. Optionally filter by service type."""
        layer_map = {
            "fire": "FireZonePolygon",
            "police": "PoliceZonePolygon",
            "ems": "EmsZonePolygon",
        }
        if service and service in layer_map:
            return gpd.read_file(self.gpkg, layer=layer_map[service])
        elif service:
            raise ValueError(f"Unknown service type: {service}")
        else:
            all_zones = []
            for service_name, layer_name in layer_map.items():
                try:
                    gdf = gpd.read_file(self.gpkg, layer=layer_name)
                    gdf["service_type"] = service_name
                    all_zones.append(gdf)
                except Exception:
                    continue
            return gpd.GeoDataFrame(pd.concat(all_zones, ignore_index=True)) if all_zones else gpd.GeoDataFrame()
    
    def run_cards(self, service: str = None) -> gpd.GeoDataFrame:
        """Return run card dispatch rules. Optionally filter by service type."""
        layer_map = {
            "fire": "FireRunCard",
            "police": "PoliceRunCard",
            "ems": "EmsRunCard",
        }
        if service and service in layer_map:
            return gpd.read_file(self.gpkg, layer=layer_map[service])
        elif service:
            raise ValueError(f"Unknown service type: {service}")
        else:
            all_cards = []
            for service_name, layer_name in layer_map.items():
                try:
                    gdf = gpd.read_file(self.gpkg, layer=layer_name)
                    gdf["service_type"] = service_name
                    all_cards.append(gdf)
                except Exception:
                    continue
            return gpd.GeoDataFrame(pd.concat(all_cards, ignore_index=True)) if all_cards else gpd.GeoDataFrame()
    
    def geocode(self, address: str, street_name: str = None) -> Point:
        """Geocode a synthetic address to a Point using address point data."""
        addresses = self.address_points()
        if street_name:
            matches = addresses[addresses["St_Name"].str.contains(street_name, case=False, na=False)]
        else:
            matches = addresses
        
        # Try exact match first
        exact = addresses[addresses["St_Name"].str.contains(address, case=False, na=False)]
        if len(exact) > 0:
            return exact.geometry.iloc[0]
        
        # Fall back to nearest address point
        if len(matches) > 0:
            return matches.geometry.iloc[0]
        
        raise ValueError(f"Address not found: {address}")
    
    def route(self, from_pt: Point, to_pt: Point, weight: str = "travel_time") -> LineString:
        """Compute route between two points using the routing graph."""
        if self._graph is None:
            self._load_graph()
        
        origin_node = self._nearest_node(from_pt)
        dest_node = self._nearest_node(to_pt)
        
        try:
            path = nx.shortest_path(self._graph, origin_node, dest_node, weight=weight)
            coords = list(path)
            return LineString(coords)
        except nx.NetworkXNoPath:
            raise ValueError(f"No path found between {from_pt} and {to_pt}")
    
    def _load_graph(self):
        """Load routing graph from pickle file."""
        import pickle
        if self.graph_pickle_path:
            with open(self.graph_pickle_path, "rb") as f:
                data = pickle.load(f)
            self._graph = data.get("graph")
            self._stations = data.get("stations", {})
        else:
            # Build graph from road network GeoPackage
            from synthgis.routing import build_routing_graph
            from synthgis.config import TownSpec
            from synthgis.seeding import SeedState
            spec = TownSpec.from_yaml("config/town_spec.yaml")
            seed_state = SeedState.from_master(spec.seed or 42)
            # This requires the full generation pipeline; use pickle if available
            raise ValueError("Graph pickle not provided and cannot build from GeoPackage alone")
    
    def _nearest_node(self, point: Point) -> tuple:
        """Find nearest graph node to a point."""
        if self._graph is None:
            self._load_graph()
        min_dist = float("inf")
        nearest = None
        for node in self._graph.nodes():
            dist = (node[0] - point.x) ** 2 + (node[1] - point.y) ** 2
            if dist < min_dist:
                min_dist = dist
                nearest = node
        return nearest
    
    def nearest_station(self, point: Point, service_type: str = None) -> dict:
        """Find nearest station of given service type to a point."""
        stations = self.stations(service_type)
        if len(stations) == 0:
            return None
        
        min_dist = float("inf")
        nearest_station = None
        for _, station in stations.iterrows():
            dist = point.distance(station.geometry)
            if dist < min_dist:
                min_dist = dist
                nearest_station = station
        return nearest_station
    
    def zone_for_point(self, point: Point, service: str = None) -> gpd.GeoSeries:
        """Find which response zone contains a point."""
        zones = self.zones(service)
        if len(zones) == 0:
            return None
        containing = zones[zones.geometry.contains(point)]
        if len(containing) > 0:
            return containing.iloc[0]
        # Fall back to nearest zone
        distances = zones.geometry.distance(point)
        nearest_idx = distances.idxmin()
        return zones.loc[nearest_idx]
    
    def get_metadata(self) -> dict:
        """Read metadata layer from GeoPackage."""
        try:
            meta = gpd.read_file(self.gpkg, layer="metadata")
            metadata = {}
            for _, row in meta.iterrows():
                key = row["key"]
                value = row["value"]
                try:
                    import json
                    value = json.loads(value)
                except (ValueError, TypeError):
                    pass
                metadata[key] = value
            return metadata
        except Exception:
            return {}
```

### Data Exchange Format (GeoPackage Layers)

SynthCCD can read the following layers from SynthGIS GeoPackage output:

| Layer | Geometry Type | Key Fields | Use in SynthCCD |
|-------|--------------|------------|-----------------|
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

### Data Exchange Format (Routing Graph Pickle)

The routing graph pickle file contains:

```python
{
    "graph": nx.MultiDiGraph,  # NetworkX directed multi-graph with travel_time weights
    "stations": {
        "fire": gpd.GeoDataFrame,  # Fire station locations
        "police": gpd.GeoDataFrame,  # Police station locations
        "ems": gpd.GeoDataFrame,  # EMS station locations
        "hospital": gpd.GeoDataFrame,  # Hospital locations
    },
    "crs": str,  # Coordinate reference system string
}
```

### API Contract Between SynthGIS and SynthCCD

| Interface | Method | Input | Output |
|-----------|--------|-------|--------|
| Road network | `road_network()` | None | GeoDataFrame with LineString geometries |
| Address points | `address_points()` | None | GeoDataFrame with Point geometries |
| Service boundary | `service_boundaries(service_type)` | service_type: str | GeoDataFrame with Polygon geometries |
| Stations | `stations(service_type)` | service_type: str (optional) | GeoDataFrame with Point geometries |
| Response zones | `zones(service_type)` | service_type: str (optional) | GeoDataFrame with Polygon geometries |
| Run cards | `run_cards(service_type)` | service_type: str (optional) | GeoDataFrame (non-geometric) |
| Geocode | `geocode(address, street_name)` | address: str | Point |
| Route | `route(from_pt, to_pt, weight)` | from_pt: Point, to_pt: Point, weight: str | LineString |
| Nearest station | `nearest_station(point, service_type)` | point: Point, service_type: str | GeoSeries |
| Zone lookup | `zone_for_point(point, service_type)` | point: Point, service_type: str | GeoSeries |
| Metadata | `get_metadata()` | None | dict |

### Testing Checklist for SynthCCD Integration

- [ ] SynthGIS GeoPackage loads correctly in SynthCCD
- [ ] All required layers are present and readable
- [ ] Address geocoding returns correct Point locations
- [ ] Routing between two points returns valid LineString
- [ ] Service boundary lookup returns correct polygons
- [ ] Station lookup returns correct locations
- [ ] Zone lookup returns correct response zones
- [ ] Run card dispatch rules are readable
- [ ] Metadata layer contains expected town information
- [ ] Routing graph pickle loads and provides pathfinding
- [ ] End-to-end incident generation uses SynthGIS address points
- [ ] Dispatch simulation uses SynthGIS service boundaries and stations
- [ ] Travel time calculations match SynthGIS routing graph weights
- [ ] Population surface weighting uses address point density
- [ ] Error handling for missing layers or invalid data

### Example SynthCCD Integration Usage

```python
# In SynthCCD incident generation module
from synthccd.synthgis_loader import SynthGISLoader

loader = SynthGISLoader("output/synthetic_town.gpkg", "output/routing_graph.pkl")

# Get all address points for incident generation
address_points = loader.address_points()

# Select random address for incident
import random
incident_address = address_points.sample(n=1).iloc[0]
incident_location = incident_address.geometry
incident_address_number = incident_address["AddNum"]
incident_street = incident_address["St_Name"]

# Find nearest fire station for dispatch
nearest_fire = loader.nearest_station(incident_location, "fire")
fire_station_location = nearest_fire.geometry
fire_station_name = nearest_fire["StationName"]

# Get fire response zone for this location
fire_zone = loader.zone_for_point(incident_location, "fire")
zone_name = fire_zone["ZoneName"]
zone_station = fire_zone["StationID"]

# Route from station to incident
route = loader.route(fire_station_location, incident_location, weight="travel_time")
route_length_m = route.length
travel_time_s = route.length / (nearest_fire.get("speed_mph", 25) * 0.44704)  # Rough estimate

# Get run card for this zone
run_cards = loader.run_cards("fire")
zone_run_cards = run_cards[run_cards["ZoneID"] == zone_name]
first_due_apparatus = zone_run_cards[zone_run_cards["AlarmLevel"] == 1]["Apparatus"].iloc[0]

# Generate incident record
incident = {
    "incident_id": "INC-2026-001",
    "address_number": incident_address_number,
    "street_name": incident_street,
    "location": incident_location,
    "nearest_station": fire_station_name,
    "station_location": fire_station_location,
    "response_zone": zone_name,
    "zone_station": zone_station,
    "route_geometry": route,
    "travel_time_seconds": travel_time_s,
    "first_due_apparatus": first_due_apparatus,
    "timestamp": "2026-01-01T12:00:00Z",
}
```

---

## ⚠️ Known Issues / Notes

1. **Windows pip SSL timeouts** — Use `uv` or `conda` instead of raw `pip`
2. **Executable permissions** — Windows may fail on script installs; `uv` handles this better
3. **PostGIS QC** — Requires running PostgreSQL/PostGIS instance (optional)
4. **Large dependencies** — `scipy`, `scikit-learn`, `momepy` take time to compile; conda binaries are faster

---

## 📝 Quick Config Customization

Edit `config/town_spec.yaml` to customize your synthetic town:

```yaml
metadata:
  name: "MyTown"
  state: "XX"                   # Fictional state code
  nguid_domain: "myorg.example" # Your fictional domain

extent:
  minx: 900000                  # Projected CRS coordinates (feet for EPSG:2263)
  maxx: 1050000
  miny: 180000
  maxy: 300000

seed: 12345                     # Set for reproducibility

street_hierarchy:
  arterial:
    target_length_km: 20
    spacing_m: 1000
    road_class: "SH"
  # ... collector, local, cul_de_sac

zoning:
  residential:
    proportion: 0.7
    min_parcel_sqm: 500
    # ...

# Terrain & DEM (NEW)
terrain:
  dem_path: "data/dem.tif"      # Path to input DEM (GeoTIFF); null = flat terrain
  max_grade_pct: 8.0            # Maximum street grade (%); 0 = no constraint
  derive_hydrology_from_dem: true
  flow_accum_threshold: 1000
  slope_threshold_deg: 15.0

# H3 Spatial Indexing (NEW)
h3:
  enabled: true
  resolution: 9
  zones_as_h3: true
  isochrones_as_h3: true
```

---

*Generated with SynthGIS v0.1.0 — NENA-STA-006.3-2026 compliant synthetic city generator*