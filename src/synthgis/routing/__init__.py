"""
Routing package for SynthGIS.

Modules:
- _core: Core routing functions (in _core.py)
- traffic: Time-dependent traffic simulation
"""

# Import from internal modules
from ._core import (
    DEFAULT_PROFILES,
    TravelMode,
    TravelProfile,
    build_routing_graph,
    compute_response_times,
    drive_time_isochrone,
    export_pgrouting_sql,
    shortest_path,
)
from .traffic import (
    DEFAULT_TRAFFIC_PROFILES,
    TrafficPattern,
    TrafficProfile,
    apply_dynamic_weights,
    bpr_travel_time,
    generate_traffic_scenario,
    simulate_traffic,
    time_dependent_speed,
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
