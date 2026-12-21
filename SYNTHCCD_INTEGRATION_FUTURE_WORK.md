# SynthCCD Integration — Future Work Plan

> **Status**: Deferred to post-M22  
> **Relationship**: SynthGIS (producer) → SynthCCD (consumer)  
> **Prerequisite**: SynthGIS town GeoPackage output (M1-M22 complete)

---

## 1. Current State

### What SynthGIS Already Produces

SynthGIS generates a complete NENA-STA-006.3-compliant synthetic town as a single GeoPackage with these layers:

| Layer | Geometry | Key Fields |
|-------|----------|------------|
| `RoadCenterLine` | LineString | NGUID, St_Name, RoadClass, SpeedLimit, FromAddr_L/R, ToAddr_L/R, Parity_L/R, OneWay, Divided, LengthM |
| `SiteStructureAddressPoint` | Point | NGUID, AddNum, St_Name, St_PosTyp, FullName, Building, Floor, Unit, UnitType, SiteClass, Elev, Z, ESN, PSAP, MSAGCO, CensusBlock |
| `PsapPolygon` | Polygon | NGUID, Name, ServiceURN |
| `FirePolygon` / `PolicePolygon` / `EmsPolygon` | Polygon | NGUID, Name, ServiceURN |
| `FireStationPoint` / `PoliceStationPoint` / `EmsStationPoint` / `HospitalPoint` | Point | NGUID, StationName, StationNum, ServiceType, Apparatus |
| `FireZonePolygon` / `PoliceZonePolygon` / `EmsZonePolygon` | Polygon | NGUID, ZoneName, ZoneNum, StationID |
| `FireRunCard` / `PoliceRunCard` / `EmsRunCard` | — | NGUID, ZoneID, Apparatus, StationID |
| Routing Graph | — | NetworkX graph exported as pickle or pgRouting SQL |
| `ProvisioningPolygon` | Polygon | NGUID, Name, ServiceURN |

### What SynthCCD Currently Uses

SynthCCD generates synthetic 9-1-1 incidents using:

1. **Address Provider**: `OpenStreetMapAddressProvider` — fetches real addresses from Overpass API, caches locally
2. **Population Calibration**: `--population-rates` tier-based or `--population-target` for incident volume
3. **Service Boundaries**: None — PSAP/fire/police/EMS boundaries are implicit from area name
4. **Travel Time**: Static distance/speed assumptions (no routing graph)
5. **Sub-addresses**: Limited (single address point per building footprint, no floor/unit granularity)

### Problems with Current SynthCCD Approach

| Issue | Impact |
|-------|--------|
| Non-deterministic | OSM data changes over time; same area → different results |
| Network dependency | Overpass API calls required on first run; blocked by corporate proxies/TLS |
| No service boundaries | Cannot model PSAP/fire/police/EMS dispatch zones |
| Limited sub-address | Apartments/offices often have single address point |
| No routing graph | Travel time = straight-line distance / assumed speed |
| Licensing | OSM is ODbL; derivative works must share alike |

---

## 2. What SynthCCD Needs from SynthGIS

| SynthCCD Need | SynthGIS Provides | Gap |
|---------------|-------------------|-----|
| Address pool with street + number | ✅ `SiteStructureAddressPoint` with full CLDXF fields | None |
| Street segments with address ranges | ✅ `RoadCenterLine` with FromAddr/ToAddr/Parity | None |
| Service boundaries | ✅ `PsapPolygon`, `FirePolygon`, `PolicePolygon`, `EmsPolygon` | None |
| Station locations | ✅ `FireStationPoint`, `PoliceStationPoint`, `EmsStationPoint`, `HospitalPoint` | None |
| Response zones | ✅ `FireZonePolygon`, `PoliceZonePolygon`, `EmsZonePolygon` | None |
| Run cards / dispatch rules | ✅ `FireRunCard`, `PoliceRunCard`, `EmsRunCard` | None |
| Routing graph | ✅ NetworkX graph as pickle or pgRouting SQL | None |
| Population surface for demand weighting | ⚠️ Partially — building footprints + floors | Need population surface layer |
| Real street data from Overpass | ❌ Not available | Need OSM importer |
| Real population data | ❌ Not available | Need census/demographic loader |
| Real service boundaries | ❌ Not available | Need boundary import |

---

## 3. Implementation Phases

### Phase 1: SynthGIS → SynthCCD Adapter (Read-Only)

**Goal**: SynthCCD reads SynthGIS GeoPackage instead of querying Overpass API.

**Deliverables**:
- `SynthGISAddressProvider` class in SynthCCD
  - Read `SiteStructureAddressPoint` layer → address pool
  - Read `RoadCenterLine` → street segments with address ranges
  - Read service boundaries → PSAP/fire/police/EMS polygons
  - Read stations → station locations with apparatus
  - Read routing graph → travel-time calculations
- `--synthgis-town <path>` CLI flag in SynthCCD
- `--synthgis-graph <path>` CLI flag for routing graph pickle
- When `--synthgis-town` is provided, `--area` (OSM query) is ignored

**Example Usage**:
```bash
# Generate synthetic town with SynthGIS
uv run synthgis generate --config config/my_town.yaml \
  --output output/my_town.gpkg --3d --export-graph graph.pkl --seed 42

# Generate incidents using that town's geography
uv run SynthCCD generate \
  --synthgis-town output/my_town.gpkg \
  --synthgis-graph output/graph.pkl \
  --config config/my_center.yaml \
  --rows 50000 \
  --format parquet
```

**Work Items**:
- [ ] Create `SynthGISAddressProvider` class
- [ ] Map NENA/CLDXF fields to SynthCCD address schema
- [ ] Add `--synthgis-town` / `--synthgis-graph` CLI flags
- [ ] Point-in-polygon service boundary lookup
- [ ] Travel-time calculation using routing graph
- [ ] Unit tests

---

### Phase 2: Real Data Import into SynthGIS (OSM/Overpass)

**Goal**: Allow SynthGIS to import real street data from OpenStreetMap via Overpass API, so SynthCCD can use real locations with real street data.

**Deliverables**:
- `src/synthgis/streets/osm_importer.py` — Overpass API client
- Download street centerlines from Overpass API
- Convert OSM ways to `RoadCenterLine` GeoPackage layer with NENA fields
- Map OSM tags → RoadClass, Classification, SurfaceType, SegmentType
- Import address nodes → `SiteStructureAddressPoint` layer
- Import boundary relations → PSAP/fire/police/EMS polygons (if available in OSM)

**Overpass API Query Pattern**:
```python
# Example: Fetch street centerlines for a bounding box
[out:json][timeout:60];
(
  way["highway"](51.4, -0.2, 51.6, -0.1);
  node["addr:housenumber"](area);
);
out center;
```

**OSM → NENA Mapping**:
| OSM Tag | SynthGIS Field |
|---------|---------------|
| `highway` | `RoadClass` |
| `name` | `St_Name` |
| `addr:housenumber` | `FromAddr_L` / `FromAddr_R` |
| `addr:street` | `St_Name` |
| `maxspeed` | `SpeedLimit` |
| `lanes` | `Lanes` |
| `oneway` | `OneWay` |
| `surface` | `Surface` |
| `bridge` | `SegmentType` = `BRIDGE/OVERPASS` |

**Work Items**:
- [ ] Create `streets/osm_importer.py` with Overpass API client
- [ ] Map OSM tags to NENA fields
- [ ] Import address nodes as `SiteStructureAddressPoint`
- [ ] Import service boundary relations if available
- [ ] Add `--osm-url` or `--osm-area` flag to `generate` command
- [ ] Test with real OSM data extract

---

### Phase 3: Real Population Data Import

**Goal**: SynthGIS can load real census/demographic data to weight address points for incident density.

**Deliverables**:
- `src/synthgis/demographics/population_loader.py` — Census/ACS data loader
- Load census block population from CSV/GeoJSON/Shapefile
- Distribute population to address points within each block
- Store as `population` attribute on `SiteStructureAddressPoint`
- Daytime/nighttime population split (commercial vs residential zones)

**Work Items**:
- [ ] Create `demographics/population_loader.py`
- [ ] Support CSV, GeoJSON, Shapefile census inputs
- [ ] Spatial join: address points → census blocks → assign population
- [ ] Daytime/nighttime population split based on zone type
- [ ] Add `--population-data` flag to `generate` command
- [ ] Test with real census extract

---

### Phase 4: Real Service Boundary Import

**Goal**: SynthGIS can load real PSAP/fire/police/EMS boundaries instead of generating Voronoi partitions.

**Deliverables**:
- Import boundary GeoJSON/Shapefile from real PSAP/fire/police/EMS datasets
- Validate boundary polygons against NENA schema
- Replace Voronoi-generated boundaries with real ones
- Preserve NENA attributes (ServiceURN, State, County, etc.)

**Work Items**:
- [ ] Boundary import function in `boundaries.py`
- [ ] Support GeoJSON/Shapefile inputs
- [ ] NENA schema validation for imported boundaries
- [ ] Test with real boundary data

---

### Phase 5: SynthCCD Dispatch Logic

**Goal**: SynthCCD uses SynthGIS geography for realistic dispatch simulation.

**Deliverables**:
- Station placement from `FireStationPoint`/`PoliceStationPoint`/`EmsStationPoint`
- Response zones from `FireZonePolygon`/`PoliceZonePolygon`/`EmsZonePolygon`
- Run cards from `FireRunCard`/`PoliceRunCard`/`EmsRunCard`
- Mutual aid across PSAP boundaries
- Travel time from routing graph (not straight-line)

**Work Items**:
- [ ] Station loading from SynthGIS GeoPackage
- [ ] Zone assignment via point-in-polygon
- [ ] Run card parsing and application
- [ ] Mutual aid logic across service boundaries
- [ ] End-to-end dispatch simulation test

---

### Phase 6: End-to-End Test

**Goal**: Verify complete SynthGIS → SynthCCD pipeline with real data.

**Test Scenarios**:
1. **Synthetic town only**: Generate town with SynthGIS → generate incidents with SynthCCD → verify all addresses come from town, zones honored, travel times from routing graph
2. **Real OSM streets**: Generate town from OSM data via SynthGIS → generate incidents → verify addresses match real street names
3. **Real population**: Import census population → generate incidents → verify spatial distribution matches population density
4. **Mixed**: Real streets + synthetic parcels → generate incidents → verify address-point-to-street alignment

**Success Criteria**:
- All incident addresses have valid NGUIDs from SynthGIS town
- All incidents fall within service boundaries
- Travel times computed from routing graph (not straight-line)
- Incident density correlates with population surface
- Deterministic: same seed → same incidents

---

## 4. Key Interfaces

### SynthGISAddressProvider (in SynthCCD)

```python
class SynthGISAddressProvider:
    """Reads synthetic town GeoPackage produced by SynthGIS."""
    
    def __init__(self, gpkg_path: Path, seed: int = 42):
        # Load all NENA layers from GeoPackage
        ...
    
    def get_address_pool(self) -> list[Address]:
        """Return all address points as structured address objects."""
        ...
    
    def get_street_segments(self) -> list[StreetSegment]:
        """Return street segments with CLDXF address ranges."""
        ...
    
    def find_service_boundary(self, point: Point, service: str) -> str:
        """Find which service boundary contains a point."""
        ...
    
    def find_nearest_station(self, point: Point, agency: str) -> Station:
        """Find nearest station with travel time from routing graph."""
        ...
    
    def get_population_surface(self) -> gpd.GeoDataFrame:
        """Return population surface for incident density weighting."""
        ...
```

### SynthGISRouter (in SynthCCD)

```python
class SynthGISRouter:
    """Router using SynthGIS NetworkX graph with travel-time weights."""
    
    def __init__(self, graph: nx.MultiDiGraph, stations: dict[str, gpd.GeoDataFrame]):
        ...
    
    def get_travel_time(self, station_id: str, destination: Point) -> float:
        """Get travel time from station to destination using routing graph."""
        ...
    
    def get_turnout_time(self, address: Point, agency: str) -> float:
        """Get turnout time (station to wheels rolling)."""
        ...
    
    def find_nearest_station(self, point: Point, agency: str) -> str:
        """Find nearest station by straight-line distance."""
        ...
```

---

## 5. Real Data Support Details

### Overpass API → SynthGIS Import

SynthGIS currently generates streets procedurally via PySGN/Watts-Strogatz. To support real street data:

1. **Overpass API Client**: Query OSM for street centerlines within a bounding box or named area
2. **OSM → GeoPackage**: Convert OSM ways to `RoadCenterLine` GeoPackage layer
3. **Tag Mapping**:
   - `highway` → `RoadClass` (motorway→I, trunk→SH, primary→SH, secondary→CO, tertiary→CO, residential→LO, etc.)
   - `name` → `St_Name`
   - `maxspeed` → `SpeedLimit`
   - `lanes` → `Lanes`
   - `oneway` → `OneWay`
   - `surface` → `Surface`
   - `bridge`/`tunnel` → `SegmentType`
   - `addr:housenumber` + `addr:street` → Address points

### Census/Demographic Import

1. **CSV/GeoJSON/Shapefile Loader**: Read census block population data
2. **Spatial Join**: Match address points to census blocks
3. **Population Distribution**: Distribute block population to address points within each block
4. **Daytime/Nighttime Split**: Commercial zones → daytime weight; residential zones → nighttime weight

### Real Boundary Import

1. **GeoJSON/Shapefile Loader**: Read PSAP/fire/police/EMS boundary polygons
2. **NENA Validation**: Ensure required fields (NGUID, Name, ServiceURN, State, County)
3. **Replace Voronoi**: Use real boundaries instead of procedurally generated ones

---

## 6. Configuration Extensions

### SynthGIS Config (`town_spec.yaml`)

```yaml
# New sections for real data import
osm_import:
  enabled: false
  overpass_url: "https://overpass-api.de/api/interpreter"
  area_name: "Kansas City, MO"  # or bounding box
  cache_dir: "~/.cache/synthgis/osm"

population_import:
  enabled: false
  source: "census_blocks.geojson"  # or CSV/Shapefile
  population_column: "total_pop"
  daytime_multiplier: 1.5  # commercial zones
  nighttime_multiplier: 1.0

boundary_import:
  enabled: false
  psap_boundary: "psap_boundaries.geojson"
  fire_boundary: "fire_boundaries.geojson"
  police_boundary: "police_boundaries.geojson"
  ems_boundary: "ems_boundaries.geojson"
```

### SynthCCD Realism Config (`realism_config.yaml`)

```yaml
synthgis_integration:
  enabled: true
  town_gpkg: "output/town.gpkg"
  routing_graph: "output/graph.pkl"
  use_routing_for_travel: true
  use_population_weighting: true
  use_service_boundaries: true
  use_run_cards: true

# Override population if using SynthGIS
population: null  # Will be derived from SynthGIS town surface
```

---

## 7. Testing Strategy

### Unit Tests
```python
def test_synthgis_address_provider():
    provider = SynthGISAddressProvider("tests/fixtures/test_town.gpkg")
    addresses = provider.get_address_pool()
    assert len(addresses) > 0
    assert all(hasattr(a, 'street_address') for a in addresses)
    assert all(hasattr(a, 'building') for a in addresses)

def test_routing_travel_time():
    router = SynthGISRouter(graph, stations)
    time = router.get_travel_time("FIRE-01", Point(x, y))
    assert time > 0
    assert time < 3600  # reasonable

def test_incident_with_synthgis():
    provider = SynthGISAddressProvider("tests/fixtures/test_town.gpkg")
    incident = generator.generate_incident_with_synthgis(provider, realism, rng)
    assert incident.psap_boundary is not None
    assert incident.travel_time_calculated > 0

def test_population_weighting():
    provider = SynthGISAddressProvider("tests/fixtures/test_town.gpkg")
    picks = [provider._pick_address_weighted(rng) for _ in range(10000)]
    # Verify commercial areas picked more during day
```

### Integration Tests
```bash
# 1. Generate town
uv run synthgis generate --config test_town.yaml --output test.gpkg --export-graph graph.pkl

# 2. Generate incidents using town
uv run SynthCCD generate \
  --synthgis-town test.gpkg \
  --synthgis-graph graph.pkl \
  --rows 1000 \
  --format parquet \
  --output test_output/

# 3. Validate output
df = pd.read_parquet("test_output/synthetic_911_incidents.parquet")
assert len(df) == 1000
assert df['address_source'].eq('synthgis').all()
assert df['psap_boundary'].notna().all()
assert df['travel_time_calculated'].gt(0).all()
```

### Real Data Test
```bash
# Import real OSM data into SynthGIS
uv run synthgis generate --config test_town.yaml \
  --osm-area "Kansas City, MO" \
  --output real_town.gpkg

# Generate incidents using real streets
uv run SynthCCD generate \
  --synthgis-town real_town.gpkg \
  --rows 1000 \
  --format parquet \
  --output real_output/
```

---

## 8. Open Questions

1. **Coordinate Systems**: SynthGIS uses projected CRS (e.g., EPSG:2263 ftUS, EPSG:3857 meters); SynthCCD expects WGS84 lat/lon. Handle in provider (transform on read).
2. **Address Schema Mapping**: SynthGIS NENA/CLDXF fields → SynthCCD address fields. Need explicit mapping table.
3. **Run Card Format**: SynthGIS generates run cards as GPKG layer; SynthCCD needs to parse and use.
4. **3D Buildings**: If `--3d` used, SynthCCD could get floor-level address precision for high-rises.
5. **Multi-Town**: Support multiple SynthGIS towns in one SynthCCD run (regional PSAP)?
6. **Streaming/Real-time**: Future: SynthGIS routing service + SynthCCD incident stream = real-time dispatch simulation.

---

## 9. Next Steps (Priority Order)

1. **Create `SynthGISAddressProvider`** in SynthCCD repo (new file)
2. **Add `--synthgis-town` / `--synthgis-graph` CLI flags** to SynthCCD
3. **Test with minimal town** (100 addresses, 10 streets)
4. **Build OSM importer** for SynthGIS (Overpass API → GeoPackage)
5. **Build population importer** for SynthGIS (census → address point weights)
6. **Iterate on routing integration**
7. **Document in both USERSGUIDE.md files**

The foundation is solid — both projects use deterministic seeding, NENA standards, and modern Python GIS stack. The integration is primarily data plumbing with rich semantic payoff.
```
