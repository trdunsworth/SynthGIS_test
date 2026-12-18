# Coffeyville, Kansas — Reference Data Sources

**City:** Coffeyville, Kansas
**County:** Montgomery County, KS (FIPS 20125)
**Bounding box (lon/lat):** (-95.65, 37.0, -95.58, 37.08)
**Fetched:** 2026-12-18 20:35:26 UTC

## Source material

| Source | File | Layer | License | Notes |
| ------ | ---- | ----- | ------- | ----- |
| US Census TIGER/Line All Roads (Montgomery County, KS) | `tl_edges_montgomery_ks.zip` | All Lines / roads (county-based) | Public domain (US Government) | Includes address ranges, not individual address points. |
| OpenStreetMap Kansas extract (Geofabrik) | `kansas-latest.osm.pbf` | Statewide OSM (roads, buildings, boundaries) | Open Database License (ODbL) 1.0 — attribution + share-alike | Shared across cities; downloaded once. Clip to Coffeyville bbox afterward. |

## Files

- `tl_edges_montgomery_ks.zip` — US Census TIGER/Line All Roads (Montgomery County, KS)
- `kansas-latest.osm.pbf` — OpenStreetMap Kansas extract (Geofabrik)

## Download commands

Re-run this script to refresh:

```bash
python -m synthgis.reference_data.download --city coffeyville
```

## Disclaimer

Verify each source's license and redistribution terms before publishing derived products. ODbL data (OpenStreetMap) requires attribution and share-alike on derived databases.
