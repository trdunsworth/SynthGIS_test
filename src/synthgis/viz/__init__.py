"""
Cartographic visualization package for SynthGIS.

Provides Cartopy-based map production for synthetic town data.
"""

from .mapping import create_multi_panel_map, plot_town

__all__ = ["plot_town", "create_multi_panel_map"]
