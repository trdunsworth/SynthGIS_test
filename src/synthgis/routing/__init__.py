"""
Routing package for SynthGIS.

Modules:
- _core: Core routing functions (in _core.py)
- traffic: Time-dependent traffic simulation
"""

# Import from internal modules
from ._core import (
    build_routing_graph,
    shortest_path,
    drive_time_isochrone,
    compute_response_times,
    export_pgrouting_sql,
    TravelMode,
    TravelProfile,
    DEFAULT_PROFILES,
)

from .traffic import (
    TrafficPattern,
    TrafficProfile,
    DEFAULT_TRAFFIC_PROFILES,
    bpr_travel_time,
    time_dependent_speed,
    simulate_traffic,
    generate_traffic_scenario,
    apply_dynamic_weights,
)

__all__ = [
    # Core routing
    "build_routing_graph",
    "shortest_path",
    "drive_time_isochrone",
    "compute_response_times",
    "export_pgrouting_sql",
    "TravelMode",
    "TravelProfile",
    "DEFAULT_PROFILES",
    # Traffic simulation
    "TrafficPattern",
    "TrafficProfile",
    "DEFAULT_TRAFFIC_PROFILES",
    "bpr_travel_time",
    "time_dependent_speed",
    "simulate_traffic",
    "generate_traffic_scenario",
    "apply_dynamic_weights",
]