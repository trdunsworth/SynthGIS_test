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

- One subfolder per realism-checker city/region, e.g. `reference_data/springfield_il/`
- Store raw downloads in `<city>/raw/` and processed/cleaned copies in `<city>/processed/`
- Record source, license, download URL, and date fetched in a `SOURCES.md` inside each city folder
- Do NOT commit large binary data files to git (add them to `.gitignore`)

## Example layout

```
src/synthgis/reference_data/
├── __init__.py
├── README.md
├── springfield_il/
│   ├── SOURCES.md
│   ├── raw/
│   │   └── streets.gpkg
│   └── processed/
│       └── streets_clean.gpkg
└── downtown_seattle/
    ├── SOURCES.md
    ├── raw/
    │   └── buildings.geojson
    └── processed/
        └── buildings_clean.gpkg
```

## Downloading

Add download scripts here (or in `scripts/`) to fetch the data, e.g.:

```bash
# Conceptual — implement per source
python -m synthgis.reference_data.download --source osm --extract springfield_il
```
