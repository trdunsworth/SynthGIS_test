# Kansas Statewide NG911 — Reference Data Sources

**City:** Kansas Statewide NG911
**County:** All 105 counties (FIPS 20)
**Bounding box (lon/lat):** (-102.05, 37.0, -94.6, 40.0)
**Fetched:** 2026-12-19 03:10:44 UTC

## Source material

| Source | File | Layer | License | Notes |
| ------ | ---- | ----- | ------- | ----- |
| Kansas NG911 GIS Data Portal | `RoadCenterline_NG911_GCS_-4009968843830894059.gpkg` | RoadCenterline | Public Domain (State of Kansas) | Part of Kansas NG911 GIS Data Portal manual download |
| Kansas NG911 GIS Data Portal | `AddressPoints_NG911_ALL_GCS_-2959704218761995624.gpkg` | Address_Points | Public Domain (State of Kansas) | Part of Kansas NG911 GIS Data Portal manual download |

## Files

- `RoadCenterline_NG911_GCS_-4009968843830894059.gpkg` — Kansas NG911 GIS Data Portal
- `AddressPoints_NG911_ALL_GCS_-2959704218761995624.gpkg` — Kansas NG911 GIS Data Portal

## Download commands

Re-run this script to refresh:

```bash
python -m synthgis.reference_data.download --city kansas
```

## Disclaimer

Verify each source's license and redistribution terms before publishing derived products. ODbL data (OpenStreetMap) requires attribution and share-alike on derived databases.
