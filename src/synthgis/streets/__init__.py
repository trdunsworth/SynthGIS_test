"""
Street network generation package.

Modules:
- generator: Procedural street network (arterial → collector → local)
- topology: Topology cleanup, splitting, validation
- addressing: CLDXF-compliant address range assignment
- naming: Fictional street name generation
"""

from .addressing import Parity, assign_address_ranges, interpolate_address_point
from .generator import StreetNetworkGenerator
from .naming import StreetNameGenerator
from .topology import clean_topology, split_at_intersections, validate_street_topology

__all__ = [
    "StreetNetworkGenerator",
    "clean_topology",
    "split_at_intersections",
    "validate_street_topology",
    "assign_address_ranges",
    "interpolate_address_point",
    "Parity",
    "StreetNameGenerator",
]
