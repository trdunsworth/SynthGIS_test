"""
Parcel generation package.

Modules:
- tessellation: Morphological tessellation (momepy)
- subdivision: Block → parcel subdivision with setbacks
- zoning: Land use assignment
"""

from .subdivision import ParcelConfig, subdivide_blocks
from .tessellation import blocks_from_streets, generate_morphological_tessellation
from .zoning import ZoningAssigner, assign_zoning

__all__ = [
    "generate_morphological_tessellation",
    "blocks_from_streets",
    "subdivide_blocks",
    "ParcelConfig",
    "assign_zoning",
    "ZoningAssigner",
]
