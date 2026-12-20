# Reference / Realism-Checker Data

This folder parks open access geospatial data downloaded from real sources to
use as realism checkers when validating synthetic SynthGIS output. Realism
checker data lets you compare generated street networks, building footprints,
address points, and boundaries against real-world equivalents.

## Purpose

- Compare synthetic town morphology against real city targets
- Calibrate generation parameters from real data (M21 calibration)
- Validate QC rules against known-good real datasets

## Suggested open access sources

| Source | Data | Format | Notes |
| ------ | ---- | ------ | ----- |
| OpenStreetMap (GeoFabrik extracts) | Streets, buildings, boundaries | .osm.pbf → .gpkg/.geojson | Frequent updates, worldwide |
| US Census TIGER/Line | Roads, addresses, boundaries | shapefile / geodatabase | US only, public domain |
| Natural Earth | Populated places, admin boundaries | shapefile / geojson | Global, small scale |
| OpenAddresses | Address points | .csv/.zip | Global, address-focused |
| USGS The National Map | Structures, transportation, boundaries | gdb/shapefile | US only |
| City open-data portals | Local parcels, footprints, zones | gpkg/geojson/shapefile | Varies by city |

## Conventions

- One subfolder per realism-checker city/region, e.g. `reference_data/alexandria/`
- Store raw downloads in `<city>/raw/` and processed/cleaned copies in `<city>/processed/`
- Record source, license, download URL, and date fetched in a `SOURCES.md` inside each city folder
- Do NOT commit large binary data files to git (add them to `.gitignore`)

## Curated datasets (as of 2026-12-18)

| City/Region | Type | CRS | Streets | Addresses | Parcels | Other layers | SOURCES.md |
| ----------- | ---- | --- | ------- | --------- | ------- | ------------ | ---------- |
| **Essex County, VA** | Rural county | EPSG:2284 (ftUS) | 2,853 | 7,439 | — | — | ✅ |
| **Alexandria, VA** | Urban city | EPSG:4326 | 5,677 | 34,490 | 47,414 | Hydrants, signals, driveways, contours, police, schools | ✅ |
| **Kansas Statewide** | Statewide | EPSG:3857 | 392,663 | 1,035,861 | — | — | ✅ |
| **Coffeyville, KS** | Small town | EPSG:4326 | TIGER/Line + OSM | — | — | — | ✅ |

## Current folder layout

```
src/synthgis/reference_data/
├── __init__.py
├── README.md
├── download.py
├── essex_va/
│   ├── SOURCES.md
│   ├── RoadCenterlines20230524_-2025782709715331295.gpkg
│   └── Addresses20230726_-4207991543446664081.gpkg
├── alexandria/
│   ├── SOURCES.md
│   ├── ALX_Transport_Streets.geojson
│   ├── ALX_Address_Points.geojson
│   ├── RealEstate_Parcels.geojson
│   ├── ALX_Hydrants.geojson
│   ├── ALX_Traffic_Signals.geojson
│   ├── Driveways.geojson
│   ├── ALX_Topographic_Contours_-_10_ft_&_2_ft_Download.geojson
│   ├── ALX_Police_Beats.geojson
│   ├── ALX_Police_Reporting_Districts.geojson
│   ├── ALX_School_Boundary.geojson
│   └── ALX_Boundary_-3048081805185712102.geojson
├── Kansas/
│   ├── SOURCES.md
│   ├── RoadCenterline_NG911_GCS_-4009968843830894059.gpkg
│   └── AddressPoints_NG911_ALL_GCS_-2959704218761995624.gpkg
├── coffeyville/
│   ├── SOURCES.md
│   └── (download scripts only; raw data not committed)
└── lawrence_ks.md (notes)
```

## Downloading

Add download scripts here (or in `scripts/`) to fetch the data, e.g.:

```bash
# Conceptual — implement per source
python -m synthgis.reference_data.download --source osm --extract springfield_il

# For existing datasets:
# python -m synthgis.reference_data.download --city alexandria
# python -m synthgis.reference_data.download --city kansas
# python -m synthgis.reference_data.download --city essex_va
```
