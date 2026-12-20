# Lawrence, Kansas (+ Douglas County) — Reference Data Sources

**City:** Lawrence, Kansas (+ Douglas County)
**County:** Douglas County, KS (FIPS 20045)
**Bounding box (lon/lat):** (-95.3, 38.9, -95.15, 39.05)
**Fetched:** 2026-12-19 03:09:04 UTC

## Source material

| Source | File | Layer | License | Notes |
| ------ | ---- | ----- | ------- | ----- |
| US Census TIGER/Line All Roads (Douglas County, KS) | `tl_edges_douglas_ks.zip` | All Lines / roads (county-based) | Public domain (US Government) | Includes address ranges, not individual address points. |
| OpenStreetMap Kansas extract (Geofabrik) | `kansas-latest.osm.pbf` | Statewide OSM (roads, buildings, boundaries) | Open Database License (ODbL) 1.0 — attribution + share-alike | Shared across cities; downloaded once. Clip to Lawrence bbox afterward. |

## Files

- `tl_edges_douglas_ks.zip` — US Census TIGER/Line All Roads (Douglas County, KS)
- `kansas-latest.osm.pbf` — OpenStreetMap Kansas extract (Geofabrik)

## Download commands

Re-run this script to refresh:

```bash
python -m synthgis.reference_data.download --city lawrence
```

## Disclaimer

Verify each source's license and redistribution terms before publishing derived products. ODbL data (OpenStreetMap) requires attribution and share-alike on derived databases.
