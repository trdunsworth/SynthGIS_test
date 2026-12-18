# Coffeyville, Kansas — Open Data Sources for Realism Checking

**City:** Coffeyville, Kansas
**County:** Montgomery County, Kansas (FIPS 20125) — **not** Coffey County (a different Kansas county)
**Coordinates:** 37.0373° N, -95.61636° W
**ZIP:** 67337
**Population:** ~8,826 (2020 census)
**OSM ID:** node 151754287 (`place=town`)

> ⚠️ **Important:** Coffeyville is in **Montgomery County**, Kansas. Several search results mention "Coffey County" GIS — that is a different county in Kansas (county seat: Burlington). Do not confuse the two. Sources below are scoped to Montgomery County, KS / Coffeyville where possible.

---

## 1. Address Points (highest priority)

| Source | Format | Notes | License |
| ------ | ------ | ----- | ------- |
| **Montgomery County KS — NG-911 Addresses** | GIS layer (county maintained) | Montgomery County GIS Mapping Office maintains NG911 address points for Coffeyville and countywide. Coordinates with State of Kansas NG911 services. | County / NG911 (verify redistribution terms) |
| **Kansas NG911 MapServer (ArcGIS REST)** | JSON / geoJSON via REST query | Statewide service. Layers include **Address Points (layer 0)** and **Road Centerline (layer 1)**. Supports `geoJSON` query output. Can query by bounding box around Coffeyville. | Kansas PSAPs / NG911 Coordinating Council / DASC (verify) |
| **KS Geocoder (DASC)** | REST geocoding service | Statewide geocoder built on NG911 address points + road centerlines. Useful for address validation/reference. | Kansas DASC / KU (verify) |

**Links:**
- Montgomery County NG-911 Addresses page: https://www.mgcountyks.org/216/NG-911-Addresses
- Kansas NG911 MapServer: https://services.kansasgis.org/arcgis4/rest/services/NG911/NG911/MapServer
- KS Geocoder metadata: https://www.arcgis.com/sharing/rest/content/items/cbb74dd89766413e88792e1c8fbb79cd/info/metadata/metadata.xml?format=default&output=html
- Kansas NG9-1-1 GIS Data Model v2.1 (schema for Address Points + Road Centerlines): https://kansas911.gov/wp-content/uploads/2017/11/kansas_ng911_gis_data_model_v2_1_final.pdf

---

## 2. Road Centerlines

| Source | Format | Notes | License |
| ------ | ------ | ----- | ------- |
| **Kansas NG911 MapServer (ArcGIS REST)** | JSON / geoJSON | **Road Centerline (layer 1)**, statewide. Conforms to Kansas NG911 data model. Query by Coffeyville bounding box. | Kansas PSAPs / NG911 Coordinating Council / DASC (verify) |
| **OpenStreetMap (Geofabrik Kansas extract)** | `.osm.pbf`, `.gpkg.zip`, `.shp.zip` | Full Kansas state extract. Contains all roads in/around Coffeyville. Must clip/extract Coffeyville subset from state file (bounding box ~ -95.65 to -95.58 lon, 37.00 to 37.08 lat). | ODbL 1.0 (attribution + share-alike) |
| **US Census TIGER/Line — Montgomery County, KS** | Shapefile (.zip) | "All Roads" edges for Montgomery County (FIPS 20125). Includes address ranges, not individual points. Public domain. | Public domain (US Government) |
| **Montgomery County KS GIS Open Data (ArcGIS Hub)** | Multiple formats | County open data hub; Transportation category likely includes roads. "Anyone can use GIS open data at no cost." | County (verify) |

**Links:**
- Kansas NG911 MapServer: https://services.kansasgis.org/arcgis4/rest/services/NG911/NG911/MapServer
- Geofabrik Kansas downloads: https://download.geofabrik.de/north-america/us/kansas/index.html
  - `kansas-latest.osm.pbf` (~112 MB)
  - `kansas-latest-free.gpkg.zip` (~237 MB)
  - `kansas-latest-free.shp.zip` (~230 MB)
- TIGER/Line Montgomery County KS (data.gov): https://catalog.data.gov/ (search "TIGER Line Montgomery County KS roads")
- Montgomery County GIS Open Data: https://opendata-mcgov-gis.hub.arcgis.com

---

## 3. Other Useful Data (boundaries, parcels, buildings, zoning, etc.)

| Source | Format | Notes | License |
| ------ | ------ | ----- | ------- |
| **City of Coffeyville (coffeyville.com)** | PDF / GIS layers | City zoning map layers; document references GIS-based zoning. May have city-boundary, parcels, zoning data available via DocumentCenter. | City of Coffeyville (verify) |
| **Montgomery County KS GIS & Mapping** | Shapefile / geodatabase (by request) | Maintains 8,000+ parcels, 5,400+ addresses, 3,200+ road centerlines countywide. Requires GIS Data Request Form + Open Records Request; possible fee. | County (fee may apply) |
| **US Census TIGER/Line — Montgomery County, KS** | Shapefile | County/subdivision boundaries, places, ZIP codes, address ranges. Public domain. | Public domain |
| **OpenStreetMap (Geofabrik Kansas)** | `.osm.pbf` / `.gpkg` | Buildings, parcels (limited), administrative boundaries, water, points of interest. | ODbL 1.0 |

**Links:**
- Coffeyville city site: https://www.coffeyville.com/
- Coffeyville zoning/GIS document: https://www.coffeyville.com/DocumentCenter/View/3497
- Coffey County (different county!) GIS page — do not use for Coffeyville: https://www.coffeycountyks.org/164/GIS-Mapping
- Montgomery County GIS & Mapping (Coffey County site result is the wrong county; verify the correct Montgomery County KS site): https://www.mgcountyks.org/

---

## 4. Suggested Download Commands

These are starting points. Verify URLs before running; some county sources require a request form rather than a direct download.

```bash
# 1. OpenStreetMap Kansas extract (contains Coffeyville roads, buildings, boundaries)
# Full state PBF (~112 MB) — clip to Coffeyville bbox afterward with osmium/ogr2ogr
wget https://download.geofabrik.de/north-america/us/kansas-latest.osm.pbf

# Or the GeoPackage flavor (~237 MB)
wget https://download.geofabrik.de/north-america/us/kansas-latest-free.gpkg.zip
unzip kansas-latest-free.gpkg.zip

# 2. Kansas NG911 statewide Address Points + Road Centerlines (ArcGIS REST)
# Query example (Coffeyville bbox, approx):
# https://services.kansasgis.org/arcgis4/rest/services/NG911/NG911/MapServer/0/query?where=1=1&geometry=-95.65,37.00,-95.58,37.08&geometryType=esriGeometryEnvelope&inSR=4326&outSR=4326&f=geojson

# 3. US Census TIGER/Line Montgomery County KS (roads + address ranges)
# Find current year file at: https://www2.census.gov/geo/tiger/TIGER_DP/
# Pattern: tl_YYYY_20125_edges.zip (All Lines) and tl_YYYY_20125_addr.zip (Address Ranges)
```

---

## 5. Recommended Realism-Checker Dataset for Coffeyville

For SynthGIS realism checking, prioritize:

1. **Address points** — Kansas NG911 MapServer layer 0 (query Coffeyville bbox, export as GeoJSON/GeoPackage). Best match to SynthGIS address-point output.
2. **Road centerlines** — Kansas NG911 MapServer layer 1, or OSM Kansas extract clipped to Coffeyville. Best match to SynthGIS street network.
3. **Municipal boundary** — NG911 MapServer layer 2 (Municipal Boundaries) or Census TIGER place boundary, to define the Coffeyville study area.
4. **Buildings / parcels** — OSM Kansas extract (buildings) or Montgomery County parcel request, for building-footprint comparison.

Record each downloaded file's source, URL, license, and fetch date in a per-city `SOURCES.md` (see `src/synthgis/reference_data/README.md` for conventions).
