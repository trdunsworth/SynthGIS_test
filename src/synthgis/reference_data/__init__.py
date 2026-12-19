"""Reference / realism-checker data.

This package parks open access data (GeoPackage, GeoJSON, shapefile, etc.)
downloaded from real sources (OpenStreetMap extracts, US Census TIGER/Line,
Natural Earth, OpenAddresses, USGS The National Map, city open-data portals)
to use as realism checkers when validating synthetic SynthGIS output.

Downloaded data is NOT committed to the repository. Use the download scripts
in ``scripts/`` (or add them here) to fetch data for the realism-checker
cities you want to compare against. Record each dataset's source, license,
and download URL in ``reference_data/README.md``.
"""

__all__ = []
