"""
Cartographic visualization package for SynthGIS.

Provides Cartopy-based map production for synthetic town data.
"""

from .mapping import plot_town, create_multi_panel_map

__all__ = ["plot_town", "create_multi_panel_map"]
