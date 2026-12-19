# Lawrence, KS + Douglas County, KS — Open Data Sources for Realism Checking

**City:** Lawrence, Kansas
**County:** Douglas County, Kansas (FIPS 20045) — Lawrence is the county seat
**Coordinates:** 38.9717° N, -95.2353° W (approx)
**ZIP:** 66044, 66045, 66046, 66047, 66049
**Population:** ~94,934 (2020 census)

> ⚠️ Lawrence and Douglas County maintain a joint GIS program ("Lawrence Atlas"). City and county layers are often published together, so sources below cover both.

---

## 1. Address Points (highest priority)

| Source | Format | Notes | License |
| ------ | ------ | ----- | ------- |
| **Lawrence Geoportal (ArcGIS Online)** | Shapefile / GeoJSON / CSV / File Geodatabase | City of Lawrence open data portal. Users can download select data layers in various formats. Look for Address Points / Addresses under Property & Zoning or Public Safety categories. | City of Lawrence (verify redistribution terms) |
| **Douglas County KS Geoportal** | Shapefile / GeoJSON / CSV | Douglas County GIS division publishes countywide layers. Address points available via the county portal or by emailing gis@dgcoks.gov (staff-time/materials charges may apply). | Douglas County, KS (verify) |
| **Kansas NG911 MapServer (ArcGIS REST)** | JSON / geoJSON via REST query | Statewide service. **Address Points (layer 0)** and **Road Centerline (layer 1)**. Query by Lawrence/Douglas County bounding box. | Kansas PSAPs / NG911 Coordinating Council / DASC (verify) |
| **KS Geocoder (DASC)** | REST geocoding service | Statewide geocoder built on NG911 address points + road centerlines. Useful for address validation/reference. | Kansas DASC / KU (verify) |

**Links:**
- Lawrence Geoportal: https://geoportal-lawrenceks.hub.arcgis.com/search
- Douglas County GIS: https://www.dgcoks.gov/information-technology/geographic-information-systems/ (FAQ notes Geoportal first, then gis@dgcoks.gov)
- Lawrence Atlas (joint City/County viewer): https://atlas.lawrenceks.gov/
- Kansas NG911 MapServer: https://services.kansasgis.org/arcgis4/rest/services/NG911/NG911/MapServer
- KS Geocoder metadata: https://www.arcgis.com/sharing/rest/content/items/cbb74dd89766413e88792e1c8fbb79cd/info/metadata/metadata.xml?format=default&output=html
- Kansas NG9-1-1 GIS Data Model v3: https://ng911.kansasgis.org/pages/standards

---

## 2. Road Centerlines

| Source | Format | Notes | License |
| ------ | ------ | ----- | ------- |
| **Kansas NG911 MapServer (ArcGIS REST)** | JSON / geoJSON | **Road Centerline (layer 1)**, statewide, conforms to Kansas NG911 data model. Query by Lawrence bounding box. | Kansas PSAPs / NG911 Coordinating Council / DASC (verify) |
| **Lawrence Geoportal** | Shapefile / GeoJSON / CSV | City streets/transportation layers. "Street Centerlines available for Douglas County Open Data" noted in search results. | City/County (verify) |
| **Douglas County Street Centerlines Open Data** | Shapefile / GeoJSON | County road centerline open data layer. | Douglas County, KS (verify) |
| **OpenStreetMap (Geofabrik Kansas extract)** | `.osm.pbf`, `.gpkg.zip`, `.shp.zip` | Full Kansas state extract. Contains all roads in/around Lawrence. Must clip Lawrence subset from state file (bounding box ~ -95.30 to -95.15 lon, 38.90 to 39.05 lat). | ODbL 1.0 (attribution + share-alike) |
| **US Census TIGER/Line — Douglas County, KS** | Shapefile (.zip) | "All Roads" edges for Douglas County (FIPS 20045). Includes address ranges, not individual points. Public domain. | Public domain (US Government) |

**Links:**
- Geofabrik Kansas downloads: https://download.geofabrik.de/north-america/us/kansas/index.html
  - `kansas-latest.osm.pbf` (~112 MB)
  - `kansas-latest-free.gpkg.zip` (~237 MB)
  - `kansas-latest-free.shp.zip` (~230 MB)
- TIGER/Line Douglas County KS (data.gov): https://catalog.data.gov/ (search "TIGER Line Douglas County KS roads")
- Douglas County street centerlines: search result noted "Street Centerlines Open Data ... available for Douglas County Open Data"

---

## 3. Other Useful Data (boundaries, parcels, buildings, zoning, etc.)

| Source | Format | Notes | License |
| ------ | ------ | ----- | ------- |
| **Lawrence Geoportal** | Multiple formats | City parcels, zoning, boundaries, infrastructure layers available for download. | City of Lawrence (verify) |
| **Douglas County GIS (Geoportal / email request)** | Shapefile / geodatabase | County parcels, boundaries, aerial photos (2022 aerial available as MapServer), public safety layers. Staff-time/materials charges may apply for custom requests. | Douglas County, KS (verify) |
| **Lawrence Atlas** | Web viewer | Joint City of Lawrence / Douglas County GIS viewer for parcels, zoning, addresses, streets. Good for interactive reference. | City/County |
| **US Census TIGER/Line — Douglas County, KS** | Shapefile | County/subdivision boundaries, places, ZIP codes, address ranges. Public domain. | Public domain |
| **OpenStreetMap (Geofabrik Kansas)** | `.osm.pbf` / `.gpkg` | Buildings, parcels (limited), administrative boundaries, water, points of interest. | ODbL 1.0 |

**Links:**
- Douglas County aerial photos (2022): https://tiles.arcgis.com/tiles/8O9UlSTnqjKptoda/arcgis/rest/services (Douglas_County_Kansas_2022_Aerial_Photos MapServer)
- Lawrence street base map: same tiles domain (Lawrence_Street_Base_Map MapServer)
- Lawrence city site: https://lawrenceks.gov/
- Douglas County site: https://www.dgcoks.gov/

---

## 4. Suggested Download Commands

```bash
# 1. OpenStreetMap Kansas extract (contains Lawrence roads, buildings, boundaries)
# Full state PBF (~112 MB) — clip to Lawrence bbox afterward with osmium/ogr2ogr
wget https://download.geofabrik.de/north-america/us/kansas-latest.osm.pbf

# Or the GeoPackage flavor (~237 MB)
wget https://download.geofabrik.de/north-america/us/kansas-latest-free.gpkg.zip
unzip kansas-latest-free.gpkg.zip

# 2. Kansas NG911 statewide Address Points + Road Centerlines (ArcGIS REST)
# Query example (Lawrence bbox, approx):
# https://services.kansasgis.org/arcgis4/rest/services/NG911/NG911/MapServer/0/query?where=1=1&geometry=-95.30,38.90,-95.15,39.05&geometryType=esriGeometryEnvelope&inSR=4326&outSR=4326&f=geojson

# 3. US Census TIGER/Line Douglas County KS (roads + address ranges)
# Find current year file at: https://www2.census.gov/geo/tiger/TIGER_DP/
# Pattern: tl_YYYY_20045_edges.zip (All Lines) and tl_YYYY_20045_addr.zip (Address Ranges)

# 4. Lawrence Geoportal / Douglas County portal
# Browse https://geoportal-lawrenceks.hub.arcgis.com/search and download desired layers directly.
```

---

## 5. Recommended Realism-Checker Dataset for Lawrence

For SynthGIS realism checking, prioritize:

1. **Address points** — Kansas NG911 MapServer layer 0 (query Lawrence/Douglas County bbox, export as GeoJSON/GeoPackage), or Lawrence Geoportal address layer. Best match to SynthGIS address-point output.
2. **Road centerlines** — Kansas NG911 MapServer layer 1, Douglas County street centerlines open data, or OSM Kansas extract clipped to Lawrence. Best match to SynthGIS street network.
3. **Municipal boundary** — NG911 MapServer layer 2 (Municipal Boundaries), Lawrence city boundary from Geoportal, or Census TIGER place boundary, to define the Lawrence study area.
4. **Parcels / buildings / zoning** — Lawrence Geoportal parcel & zoning layers, or OSM Kansas extract (buildings), for building-footprint and land-use comparison.

Record each downloaded file's source, URL, license, and fetch date in a per-city `SOURCES.md` (see `src/synthgis/reference_data/README.md` for conventions).
