"""Download open access reference data for SynthGIS realism checkers.

Downloads real-world geospatial data (OSM extracts, Kansas NG911 address
points / road centerlines, US Census TIGER/Line files) for configured
realism-checker cities and parks them under::

    src/synthgis/reference_data/<city>/raw/

Each city also gets a ``SOURCES.md`` recording source, license, download URL,
and fetch date (see ``reference_data/README.md`` conventions).

Only the Python standard library is used (no ``requests``/``geopandas`` etc.)
so this runs in any environment. Large binary downloads (OSM state extract)
are shared across cities and cached once.

Usage::

    python -m synthgis.reference_data.download --city coffeyville
    python -m synthgis.reference_data.download --city lawrence
    python -m synthgis.reference_data.download --city all

Sources are documented in ``src/synthgis/reference_data/coffeyville_ks.md``
and ``src/synthgis/reference_data/lawrence_ks.md``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

# ---------------------------------------------------------------------------
# Repository layout
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[3]
REFERENCE_DATA_DIR = REPO_ROOT / "src" / "synthgis" / "reference_data"

# Kansas NG911 statewide ArcGIS MapServer (Address Points = layer 0,
# Road Centerline = layer 1). Supports geoJSON output clipped by envelope.
NG911_MAPSERVER = (
    "https://services.kansasgis.org/arcgis4/rest/services/NG911/NG911/MapServer"
)

# US Census TIGER/Line base (current year). Files are county-based ZIPs.
TIGER_BASE = "https://www2.census.gov/geo/tiger/"

# Geofabrik OpenStreetMap Kansas extract (shared across cities).
GEOFABRIK_KANSAS_PBF = (
    "https://download.geofabrik.de/north-america/us/kansas-latest.osm.pbf"
)
GEOFABRIK_KANSAS_GPKG = (
    "https://download.geofabrik.de/north-america/us/kansas-latest-free.gpkg.zip"
)

USER_AGENT = "synthgis-reference-data-downloader/0.1"


# ---------------------------------------------------------------------------
# City configurations
# ---------------------------------------------------------------------------


class City:
    """A realism-checker city / region with its download sources."""

    def __init__(
        self,
        key: str,
        name: str,
        county: str,
        fips: str,
        bbox: tuple[float, float, float, float],  # minx, miny, maxx, maxy (lon/lat)
        sources: list[dict],
        manual_only: bool = False,
        dir_name: str = None,  # Override directory name if different from key
    ):
        self.key = key
        self.name = name
        self.county = county
        self.fips = fips
        self.bbox = bbox
        self.sources = sources
        self.manual_only = manual_only
        self._dir_name = dir_name or key

    @property
    def dir(self) -> Path:
        return REFERENCE_DATA_DIR / self._dir_name


CITIES: dict[str, City] = {
    "coffeyville": City(
        key="coffeyville",
        name="Coffeyville, Kansas",
        county="Montgomery County, KS",
        fips="20125",
        bbox=(-95.65, 37.00, -95.58, 37.08),
        sources=[
            {
                "id": "ng911-address-points",
                "name": "Kansas NG911 Address Points",
                "url_template": NG911_MAPSERVER
                + "/0/query?where=1=1&geometry={minx},{miny},{maxx},{maxy}"
                + "&geometryType=esriGeometryEnvelope&inSR=4326&outSR=4326&f=geojson",
                "filename": "ng911_address_points.geojson",
                "layer": "Address Points (layer 0)",
                "license": "Kansas PSAPs / NG911 Coordinating Council / DASC (verify redistribution terms)",
                "notes": "Statewide service; clipped to Coffeyville bounding box.",
            },
            {
                "id": "ng911-road-centerlines",
                "name": "Kansas NG911 Road Centerlines",
                "url_template": NG911_MAPSERVER
                + "/1/query?where=1=1&geometry={minx},{miny},{maxx},{maxy}"
                + "&geometryType=esriGeometryEnvelope&inSR=4326&outSR=4326&f=geojson",
                "filename": "ng911_road_centerlines.geojson",
                "layer": "Road Centerline (layer 1)",
                "license": "Kansas PSAPs / NG911 Coordinating Council / DASC (verify redistribution terms)",
                "notes": "Statewide service; clipped to Coffeyville bounding box.",
            },
            {
                "id": "tiger-roads",
                "name": "US Census TIGER/Line All Roads (Montgomery County, KS)",
                "url_template": TIGER_BASE + "TIGER{year}/EDGES/tl_{year}_20125_edges.zip",
                "filename": "tl_edges_montgomery_ks.zip",
                "layer": "All Lines / roads (county-based)",
                "license": "Public domain (US Government)",
                "notes": "Includes address ranges, not individual address points.",
            },
            {
                "id": "osm-kansas",
                "name": "OpenStreetMap Kansas extract (Geofabrik)",
                "url_template": GEOFABRIK_KANSAS_PBF,
                "filename": "kansas-latest.osm.pbf",
                "layer": "Statewide OSM (roads, buildings, boundaries)",
                "license": "Open Database License (ODbL) 1.0 — attribution + share-alike",
                "notes": "Shared across cities; downloaded once. Clip to Coffeyville bbox afterward.",
            },
        ],
    ),
    "lawrence": City(
        key="lawrence",
        name="Lawrence, Kansas (+ Douglas County)",
        county="Douglas County, KS",
        fips="20045",
        bbox=(-95.30, 38.90, -95.15, 39.05),
        sources=[
            {
                "id": "ng911-address-points",
                "name": "Kansas NG911 Address Points",
                "url_template": NG911_MAPSERVER
                + "/0/query?where=1=1&geometry={minx},{miny},{maxx},{maxy}"
                + "&geometryType=esriGeometryEnvelope&inSR=4326&outSR=4326&f=geojson",
                "filename": "ng911_address_points.geojson",
                "layer": "Address Points (layer 0)",
                "license": "Kansas PSAPs / NG911 Coordinating Council / DASC (verify redistribution terms)",
                "notes": "Statewide service; clipped to Lawrence bounding box.",
            },
            {
                "id": "ng911-road-centerlines",
                "name": "Kansas NG911 Road Centerlines",
                "url_template": NG911_MAPSERVER
                + "/1/query?where=1=1&geometry={minx},{miny},{maxx},{maxy}"
                + "&geometryType=esriGeometryEnvelope&inSR=4326&outSR=4326&f=geojson",
                "filename": "ng911_road_centerlines.geojson",
                "layer": "Road Centerline (layer 1)",
                "license": "Kansas PSAPs / NG911 Coordinating Council / DASC (verify redistribution terms)",
                "notes": "Statewide service; clipped to Lawrence bounding box.",
            },
            {
                "id": "tiger-roads",
                "name": "US Census TIGER/Line All Roads (Douglas County, KS)",
                "url_template": TIGER_BASE + "TIGER{year}/EDGES/tl_{year}_20045_edges.zip",
                "filename": "tl_edges_douglas_ks.zip",
                "layer": "All Lines / roads (county-based)",
                "license": "Public domain (US Government)",
                "notes": "Includes address ranges, not individual address points.",
            },
            {
                "id": "osm-kansas",
                "name": "OpenStreetMap Kansas extract (Geofabrik)",
                "url_template": GEOFABRIK_KANSAS_PBF,
                "filename": "kansas-latest.osm.pbf",
                "layer": "Statewide OSM (roads, buildings, boundaries)",
                "license": "Open Database License (ODbL) 1.0 — attribution + share-alike",
                "notes": "Shared across cities; downloaded once. Clip to Lawrence bbox afterward.",
            },
        ],
    ),
    "alexandria": City(
        key="alexandria",
        name="Alexandria, Virginia",
        county="Alexandria City, VA",
        fips="51510",
        bbox=(-77.144, 38.785, -77.037, 38.845),
        manual_only=True,
        sources=[
            {
                "id": "alexandria-open-data",
                "name": "City of Alexandria Open Data Portal",
                "url_template": "https://alexandria.opendatasoft.com/",
                "filename": "MANUAL_DOWNLOAD_REQUIRED",
                "layer": "Transport_Streets, Address_Points, RealEstate_Parcels, Hydrants, Traffic_Signals, Driveways, Contours, Police_Beats, Police_Reporting_Districts, School_Boundary, City_Boundary",
                "license": "Public Domain (CC0)",
                "notes": "All 11 layers manually downloaded from https://alexandria.opendatasoft.com/; stored as GeoJSON in reference_data/alexandria/. Licensed CC0 (Public Domain).",
            },
        ],
    ),
    "essex_va": City(
        key="essex_va",
        name="Essex County, Virginia",
        county="Essex County, VA",
        fips="51057",
        bbox=(-77.0, 37.8, -76.7, 38.0),
        manual_only=True,
        sources=[
            {
                "id": "essex-county-gis",
                "name": "Essex County GIS / Virginia Open Data",
                "url_template": "https://www.essexcountyva.gov/gis/",
                "filename": "MANUAL_DOWNLOAD_REQUIRED",
                "layer": "RoadCenterline, SiteAddressPoint",
                "license": "Public Domain (VA Government)",
                "notes": "RoadCenterline (2,853 segments) and SiteAddressPoint (7,439 points) manually downloaded from Essex County GIS / Virginia Open Data Portal. CRS: EPSG:2284 (NAD83 Virginia South ftUS).",
            },
        ],
    ),
    "kansas": City(
        key="kansas",
        name="Kansas Statewide NG911",
        county="All 105 counties",
        fips="20",
        bbox=(-102.05, 37.0, -94.6, 40.0),
        manual_only=True,
        dir_name="Kansas",  # Actual directory name is capitalized
        sources=[
            {
                "id": "kansas-ng911",
                "name": "Kansas NG911 GIS Data Portal",
                "url_template": "https://kansasng911.org/gis-data/",
                "filename": "MANUAL_DOWNLOAD_REQUIRED",
                "layer": "RoadCenterline_NG911_GCS, AddressPoints_NG911_ALL_GCS",
                "license": "Public Domain (State of Kansas)",
                "notes": "Full statewide NG911 dataset: 392,663 road segments, 1,035,861 address points. Manually downloaded from Kansas NG911 GIS Data Portal. CRS: EPSG:3857 (Web Mercator).",
            },
        ],
    ),
    "coffeyville": City(
        key="coffeyville",
        name="Coffeyville, Kansas",
        county="Montgomery County, KS",
        fips="20125",
        bbox=(-95.65, 37.00, -95.58, 37.08),
        sources=[
            {
                "id": "ng911-address-points",
                "name": "Kansas NG911 Address Points",
                "url_template": NG911_MAPSERVER
                + "/0/query?where=1=1&geometry={minx},{miny},{maxx},{maxy}"
                + "&geometryType=esriGeometryEnvelope&inSR=4326&outSR=4326&f=geojson",
                "filename": "ng911_address_points.geojson",
                "layer": "Address Points (layer 0)",
                "license": "Kansas PSAPs / NG911 Coordinating Council / DASC (verify redistribution terms)",
                "notes": "Statewide service; clipped to Coffeyville bounding box.",
            },
            {
                "id": "ng911-road-centerlines",
                "name": "Kansas NG911 Road Centerlines",
                "url_template": NG911_MAPSERVER
                + "/1/query?where=1=1&geometry={minx},{miny},{maxx},{maxy}"
                + "&geometryType=esriGeometryEnvelope&inSR=4326&outSR=4326&f=geojson",
                "filename": "ng911_road_centerlines.geojson",
                "layer": "Road Centerline (layer 1)",
                "license": "Kansas PSAPs / NG911 Coordinating Council / DASC (verify redistribution terms)",
                "notes": "Statewide service; clipped to Coffeyville bounding box.",
            },
            {
                "id": "tiger-roads",
                "name": "US Census TIGER/Line All Roads (Montgomery County, KS)",
                "url_template": TIGER_BASE + "TIGER{year}/EDGES/tl_{year}_20125_edges.zip",
                "filename": "tl_edges_montgomery_ks.zip",
                "layer": "All Lines / roads (county-based)",
                "license": "Public domain (US Government)",
                "notes": "Includes address ranges, not individual address points.",
            },
            {
                "id": "osm-kansas",
                "name": "OpenStreetMap Kansas extract (Geofabrik)",
                "url_template": GEOFABRIK_KANSAS_PBF,
                "filename": "kansas-latest.osm.pbf",
                "layer": "Statewide OSM (roads, buildings, boundaries)",
                "license": "Open Database License (ODbL) 1.0 — attribution + share-alike",
                "notes": "Shared across cities; downloaded once. Clip to Coffeyville bbox afterward.",
            },
        ],
    ),
    "lawrence": City(
        key="lawrence",
        name="Lawrence, Kansas (+ Douglas County)",
        county="Douglas County, KS",
        fips="20045",
        bbox=(-95.30, 38.90, -95.15, 39.05),
        sources=[
            {
                "id": "ng911-address-points",
                "name": "Kansas NG911 Address Points",
                "url_template": NG911_MAPSERVER
                + "/0/query?where=1=1&geometry={minx},{miny},{maxx},{maxy}"
                + "&geometryType=esriGeometryEnvelope&inSR=4326&outSR=4326&f=geojson",
                "filename": "ng911_address_points.geojson",
                "layer": "Address Points (layer 0)",
                "license": "Kansas PSAPs / NG911 Coordinating Council / DASC (verify redistribution terms)",
                "notes": "Statewide service; clipped to Lawrence bounding box.",
            },
            {
                "id": "ng911-road-centerlines",
                "name": "Kansas NG911 Road Centerlines",
                "url_template": NG911_MAPSERVER
                + "/1/query?where=1=1&geometry={minx},{miny},{maxx},{maxy}"
                + "&geometryType=esriGeometryEnvelope&inSR=4326&outSR=4326&f=geojson",
                "filename": "ng911_road_centerlines.geojson",
                "layer": "Road Centerline (layer 1)",
                "license": "Kansas PSAPs / NG911 Coordinating Council / DASC (verify redistribution terms)",
                "notes": "Statewide service; clipped to Lawrence bounding box.",
            },
            {
                "id": "tiger-roads",
                "name": "US Census TIGER/Line All Roads (Douglas County, KS)",
                "url_template": TIGER_BASE + "TIGER{year}/EDGES/tl_{year}_20045_edges.zip",
                "filename": "tl_edges_douglas_ks.zip",
                "layer": "All Lines / roads (county-based)",
                "license": "Public domain (US Government)",
                "notes": "Includes address ranges, not individual address points.",
            },
            {
                "id": "osm-kansas",
                "name": "OpenStreetMap Kansas extract (Geofabrik)",
                "url_template": GEOFABRIK_KANSAS_PBF,
                "filename": "kansas-latest.osm.pbf",
                "layer": "Statewide OSM (roads, buildings, boundaries)",
                "license": "Open Database License (ODbL) 1.0 — attribution + share-alike",
                "notes": "Shared across cities; downloaded once. Clip to Lawrence bbox afterward.",
            },
        ],
    ),
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def now_iso() -> str:
    """Return the current UTC time as an ISO-like string.

    Returns:
        A formatted timestamp like ``2026-12-20 14:30:00 UTC``.
    """
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def sha256(path: Path) -> str:
    """Compute the SHA-256 hex digest of a file.

    Args:
        path: Path to the file to hash.

    Returns:
        The hexadecimal SHA-256 digest string.
    """
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, dest: Path, timeout: int = 60) -> int:
    """Download ``url`` to ``dest``. Returns HTTP status code.

    Raises :class:`urllib.error.HTTPError` on non-2xx responses *and* on
    ArcGIS REST error bodies returned with a 200 status (e.g. a disabled
    query operation).
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    # ArcGIS REST sometimes returns HTTP 200 with an {"error": ...} body.
    try:
        probe = json.loads(data[:256].decode("utf-8", errors="replace"))
    except (ValueError, UnicodeDecodeError):
        probe = {}
    if isinstance(probe, dict) and "error" in probe:
        raise urllib.error.HTTPError(
            url,
            int(probe["error"].get("code", 500)),
            probe["error"].get("message", "ArcGIS REST error"),
            resp.headers,
            None,
        )
    with dest.open("wb") as out:
        out.write(data)
    return resp.status


def download_text(url: str, timeout: int = 60) -> str:
    """Download ``url`` and return its text content.

    Args:
        url: The URL to fetch.
        timeout: Request timeout in seconds.

    Returns:
        The response body decoded as UTF-8 text.
    """
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def write_sources_md(city: City, fetched: list[dict]) -> None:
    """Write per-city SOURCES.md documenting provenance."""
    lines = [
        f"# {city.name} — Reference Data Sources",
        "",
        f"**City:** {city.name}",
        f"**County:** {city.county} (FIPS {city.fips})",
        f"**Bounding box (lon/lat):** {city.bbox}",
        f"**Fetched:** {now_iso()}",
        "",
        "## Source material",
        "",
        "| Source | File | Layer | License | Notes |",
        "| ------ | ---- | ----- | ------- | ----- |",
    ]
    for item in fetched:
        lines.append(
            "| {name} | `{filename}` | {layer} | {license} | {notes} |".format(
                name=item["name"],
                filename=item["filename"],
                layer=item["layer"],
                license=item["license"],
                notes=item["notes"],
            )
        )
    lines += [
        "",
        "## Files",
        "",
    ]
    for item in fetched:
        lines.append(f"- `{item['filename']}` — {item['name']}")
    lines += [
        "",
        "## Download commands",
        "",
        "Re-run this script to refresh:",
        "",
        "```bash",
        f"python -m synthgis.reference_data.download --city {city.key}",
        "```",
        "",
        "## Disclaimer",
        "",
        "Verify each source's license and redistribution terms before publishing "
        "derived products. ODbL data (OpenStreetMap) requires attribution and "
        "share-alike on derived databases.",
    ]
    (city.dir / "SOURCES.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Per-city download logic
# ---------------------------------------------------------------------------


def fetch_city(city: City, skip_osm: bool = False) -> list[dict]:
    """Download all sources for a city. Returns provenance records.
    
    For manual_only cities, skips download but still writes SOURCES.md
    based on existing files in the directory.
    """
    city.dir.mkdir(parents=True, exist_ok=True)
    raw_dir = city.dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    # Handle manual-only cities (data already downloaded manually)
    if city.manual_only:
        print(f"  [manual] {city.name} — data already downloaded manually")
        fetched = []
        # Scan existing files in the city directory
        for ext in (".gpkg", ".geojson", ".shp", ".zip", ".pbf"):
            for file_path in city.dir.glob(f"*{ext}"):
                if file_path.is_file():
                    # For manual cities, use the first source as the base
                    # and override layer/filename per file
                    base_src = city.sources[0] if city.sources else {
                        "name": "Unknown source",
                        "layer": "Unknown",
                        "license": "Unknown",
                        "notes": "Manual download",
                        "url_template": "",
                    }
                    
                    # Try to determine layer from filename
                    layer = base_src.get("layer", "Unknown")
                    fname_lower = file_path.name.lower()
                    
                    # Map common file patterns to layers
                    layer_map = {
                        "transport_streets": "Transport_Streets",
                        "address_points": "Address_Points",
                        "realestate_parcels": "RealEstate_Parcels",
                        "hydrants": "Hydrants",
                        "traffic_signals": "Traffic_Signals",
                        "driveways": "Driveways",
                        "contours": "Contours",
                        "police_beats": "Police_Beats",
                        "police_reporting_districts": "Police_Reporting_Districts",
                        "school_boundary": "School_Boundary",
                        "boundary": "City_Boundary",
                        "roadcenterline": "RoadCenterline",
                        "siteaddresspoint": "SiteAddressPoint",
                        "addresspoints": "Address_Points",
                        "roadcenterlines": "RoadCenterline",
                        # Kansas NG911 patterns
                        "roadcenterline_ng911_gcs": "RoadCenterline_NG911_GCS",
                        "addresspoints_ng911_all_gcs": "AddressPoints_NG911_ALL_GCS",
                        # Essex VA patterns
                        "roadcenterlines": "RoadCenterline",
                        "addresses": "SiteAddressPoint",
                    }
                    
                    for key, layer_name in layer_map.items():
                        if key in file_path.name.lower():
                            layer = layer_name
                            break
                    
                    fetched.append({
                        "name": base_src["name"],
                        "filename": file_path.name,
                        "layer": layer,
                        "license": base_src["license"],
                        "notes": f"Part of {base_src['name']} manual download",
                        "url": base_src["url_template"],
                        "sha256": sha256(file_path),
                        "size": file_path.stat().st_size,
                    })
        
        write_sources_md(city, fetched)
        print(f"  wrote {city.dir / 'SOURCES.md'} (from existing files)")
        return fetched

    minx, miny, maxx, maxy = city.bbox
    fetched: list[dict] = []

    for src in city.sources:
        if src["id"] == "osm-kansas" and skip_osm:
            print(f"  [skip] {src['name']} (--skip-osm)")
            continue

        filename = src["filename"]
        dest = raw_dir / filename

        if src["id"] == "osm-kansas":
            # Shared state-wide extract: download once into a cache, then
            # symlink/copy into each city's raw folder.
            cache = REFERENCE_DATA_DIR / "_cache" / filename
            if not cache.exists():
                print(f"  [download] {src['name']} -> {cache}")
                download(src["url_template"], cache)
                print(f"      sha256={sha256(cache)} size={cache.stat().st_size:,} bytes")
            else:
                print(f"  [cache hit] {src['name']} ({cache.stat().st_size:,} bytes)")
            if not dest.exists():
                shutil.copy2(cache, dest)
            fetched.append(
                {
                    "name": src["name"],
                    "filename": filename,
                    "layer": src["layer"],
                    "license": src["license"],
                    "notes": src["notes"],
                    "url": src["url_template"],
                    "sha256": sha256(dest),
                    "size": dest.stat().st_size,
                }
            )
            continue

        # ArcGIS REST / Census ZIP: build URL from template.
        # TIGER/Line releases lag the current year; try recent years until one
        # resolves (2026 may not exist yet).
        print(f"  [download] {src['name']}")
        tried = []
        for year in (datetime.now(timezone.utc).year,
                     datetime.now(timezone.utc).year - 1,
                     datetime.now(timezone.utc).year - 2,
                     2024):
            url = src["url_template"].format(
                minx=minx, miny=miny, maxx=maxx, maxy=maxy, year=year
            )
            tried.append(url)
            dest_tmp = raw_dir / (filename + f".{year}.tmp")
            try:
                status = download(url, dest_tmp)
            except urllib.error.HTTPError as exc:
                print(f"    !! HTTP {exc.code} for {url}")
                dest_tmp.unlink(missing_ok=True)
                continue
            print(f"    HTTP {status} -> {dest_tmp} ({dest_tmp.stat().st_size:,} bytes)")
            dest_tmp.replace(dest)
            fetched.append(
                {
                    "name": src["name"],
                    "filename": filename,
                    "layer": src["layer"],
                    "license": src["license"],
                    "notes": src["notes"],
                    "url": url,
                    "sha256": sha256(dest),
                    "size": dest.stat().st_size,
                }
            )
            break
        else:
            print(f"    !! all download attempts failed for {src['name']}: {tried}")
            continue

    write_sources_md(city, fetched)
    print(f"  wrote {city.dir / 'SOURCES.md'}")
    return fetched


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: Optional[list[str]] = None) -> int:
    """CLI entry point for downloading reference data.

    Downloads open access reference data for SynthGIS realism checkers
    (streets, addresses, parcels, boundaries) for configured cities.

    Args:
        argv: Optional command-line arguments (defaults to sys.argv[1:]).

    Returns:
        Exit code (0 on success).
    """
    parser = argparse.ArgumentParser(
        description="Download open access reference data for SynthGIS realism checkers."
    )
        description="Download open access reference data for SynthGIS realism checkers."
    )
    parser.add_argument(
        "--city",
        nargs="+",
        choices=list(CITIES) + ["all"],
        default=["all"],
        help="City/region to fetch (default: all).",
    )
    parser.add_argument(
        "--skip-osm",
        action="store_true",
        help="Skip the large OpenStreetMap Kansas state extract.",
    )
    args = parser.parse_args(argv)

    cities = list(CITIES) if "all" in args.city else args.city

    REFERENCE_DATA_DIR.mkdir(parents=True, exist_ok=True)

    for key in cities:
        city = CITIES[key]
        print(f"\n== {city.name} ({city.county}) ==")
        fetch_city(city, skip_osm=args.skip_osm)

    print("\nDone. Raw data lives under:")
    for key in cities:
        print(f"  {REFERENCE_DATA_DIR / key / 'raw'}")
    print("\nRemember: do not commit large binary files to git (see .gitignore).")

    return 0


if __name__ == "__main__":
    sys.exit(main())
