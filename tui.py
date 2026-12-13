#!/usr/bin/env python3
"""SynthGIS terminal user interface — launcher.

Run from the repository root:

    python tui.py

Equivalent packaged forms (after ``pip install -e .``)::

    synthgis-tui
    python -m synthgis.tui

The implementation lives in ``src/synthgis/tui.py``; this shim only makes
``python tui.py`` work from a fresh clone without an install step.
"""

import sys
from pathlib import Path

# Prefer an installed synthgis; fall back to the in-repo src/ layout.
try:
    from synthgis.tui import main
except ImportError:  # pragma: no cover - exercised only without install
    sys.path.insert(0, str(Path(__file__).parent / "src"))
    from synthgis.tui import main

if __name__ == "__main__":
    raise SystemExit(main())
