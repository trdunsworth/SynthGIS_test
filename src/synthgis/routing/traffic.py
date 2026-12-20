"""
Traffic simulation for time-dependent routing.

Implements time-dependent speed models for realistic traffic patterns.
Based on standard traffic engineering models (HCM, BPR function).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable, Optional
import numpy as np


class TrafficPattern(str, Enum):
    """Predefined traffic patterns."""
    FREE_FLOW = "free_flow"          # No congestion
    MORNING_PEAK = "morning_peak"    # 7-9 AM
    EVENING_PEAK = "evening_peak"    # 5-7 PM
    MIDDAY = "midday"                # 10 AM - 3 PM
    NIGHT = "night"                  # 10 PM - 5 AM
    WEEKEND = "weekend"              # Weekend pattern
    INCIDENT = "incident"            # Incident/closure


@dataclass(slots=True)
class TrafficProfile:
    """Time-dependent traffic profile for a road class."""
    road_class: str
    base_speed_mph: float
    capacity_vphpl: float = 1800  # vehicles per hour per lane
    lanes: int = 2
    
    # BPR function parameters: t = t0 * (1 + alpha * (v/c)^beta)
    alpha: float = 0.15
    beta: float = 4.0
    
    # Pattern multipliers (time of day -> speed factor)
    pattern_multipliers: dict[str, float] = None
    
    def __post_init__(self):
        if self.pattern_multipliers is None:
            # Default patterns based on FHWA traffic patterns
            self.pattern_multipliers = {
                TrafficPattern.FREE_FLOW.value: 1.0,
                TrafficPattern.MORNING_PEAK.value: 0.65,
                TrafficPattern.EVENING_PEAK.value: 0.60,
                TrafficPattern.MIDDAY.value: 0.85,
                TrafficPattern.NIGHT.value: 0.95,
                TrafficPattern.WEEKEND.value: 0.80,
                TrafficPattern.INCIDENT.value: 0.30,
            }


# Default traffic profiles by road class
DEFAULT_TRAFFIC_PROFILES = {
    "PRIMARY": TrafficProfile(
        road_class="PRIMARY",
        base_speed_mph=65,
        capacity_vphpl=2200,
        lanes=3,
        alpha=0.15,
        beta=4.0,
    ),
    "SECONDARY": TrafficProfile(
        road_class="SECONDARY",
        base_speed_mph=45,
        capacity_vphpl=1800,
        lanes=2,
        alpha=0.15,
        beta=4.0,
    ),
    "LOCAL": TrafficProfile(
        road_class="LOCAL",
        base_speed_mph=25,
        capacity_vphpl=1000,
        lanes=1,
        alpha=0.25,
        beta=4.0,
    ),
    "RAMP": TrafficProfile(
        road_class="RAMP",
        base_speed_mph=35,
        capacity_vphpl=1600,
        lanes=1,
        alpha=0.20,
        beta=4.0,
    ),
    "PRIVATE": TrafficProfile(
        road_class="PRIVATE",
        base_speed_mph=15,
        capacity_vphpl=500,
        lanes=1,
        alpha=0.50,
        beta=4.0,
    ),
}


def bpr_travel_time(
    free_flow_time: float,
    volume: float,
    capacity: float,
    alpha: float = 0.15,
    beta: float = 4.0,
) -> float:
    """
    Bureau of Public Roads (BPR) travel time function.
    
    t = t0 * (1 + alpha * (v/c)^beta)
    
    Args:
        free_flow_time: Free-flow travel time (seconds)
        volume: Current volume (vehicles/hour)
        capacity: Capacity (vehicles/hour)
        alpha: BPR alpha parameter
        beta: BPR beta parameter
        
    Returns:
        Congested travel time (seconds)
    """
    if capacity <= 0:
        return free_flow_time
    v_over_c = volume / capacity
    return free_flow_time * (1 + alpha * (v_over_c ** beta))


def time_dependent_speed(
    base_speed_mph: float,
    hour: int,
    road_class: str,
    traffic_profiles: dict[str, TrafficProfile] = None,
    incident_factor: float = 1.0,
) -> float:
    """
    Calculate time-dependent speed for a given hour.
    
    Args:
        base_speed_mph: Posted/free-flow speed
        hour: Hour of day (0-23)
        road_class: Road class
        traffic_profiles: Optional custom traffic profiles
        incident_factor: Incident reduction factor (1.0 = normal, < 1.0 = incident)
        
    Returns:
        Effective speed in mph
    """
    if traffic_profiles is None:
        traffic_profiles = DEFAULT_TRAFFIC_PROFILES
    
    profile = traffic_profiles.get(road_class.upper())
    if not profile:
        return base_speed_mph * incident_factor
    
    # Determine traffic pattern for this hour
    if 5 <= hour < 9:
        pattern = TrafficPattern.MORNING_PEAK
    elif 16 <= hour < 19:
        pattern = TrafficPattern.EVENING_PEAK
    elif 10 <= hour < 16:
        pattern = TrafficPattern.MIDDAY
    elif 22 <= hour or hour < 5:
        pattern = TrafficPattern.NIGHT
    else:
        pattern = TrafficPattern.FREE_FLOW
    
    multiplier = profile.pattern_multipliers.get(pattern.value, 1.0)
    effective_speed = base_speed_mph * multiplier * incident_factor
    
    return max(effective_speed, base_speed_mph * 0.1)  # Floor at 10%


def simulate_traffic(
    graph,
    traffic_profiles: dict[str, TrafficProfile] = None,
    hour: int = 8,
    day_type: str = "weekday",
    incident_edges: list = None,
) -> dict:
    """
    Apply time-dependent traffic to routing graph edges.
    
    Updates edge travel_time attributes based on current traffic conditions.
    
    Args:
        graph: NetworkX MultiDiGraph with edge attributes
        traffic_profiles: Traffic profiles by road class
        hour: Hour of day (0-23)
        day_type: "weekday" or "weekend"
        incident_edges: List of (u, v, key) tuples for incident edges
        
    Returns:
        Dict of updated edges with new travel times
    """
    if traffic_profiles is None:
        traffic_profiles = DEFAULT_TRAFFIC_PROFILES
    
    incident_set = set(incident_edges) if incident_edges else set()
    updated = {}
    
    for u, v, key, data in graph.edges(keys=True, data=True):
        road_class = data.get("road_class", "LOCAL").upper()
        base_speed = data.get("speed_mph", 25)
        length = data.get("length", 0)
        
        if length <= 0:
            continue
            
        # Determine pattern
        if day_type == "weekend":
            pattern = TrafficPattern.WEEKEND
        elif 5 <= hour < 9:
            pattern = TrafficPattern.MORNING_PEAK
        elif 16 <= hour < 19:
            pattern = TrafficPattern.EVENING_PEAK
        elif 10 <= hour < 16:
            pattern = TrafficPattern.MIDDAY
        elif 22 <= hour or hour < 5:
            pattern = TrafficPattern.NIGHT
        else:
            pattern = TrafficPattern.FREE_FLOW
        
        # Check for incident
        incident_factor = 0.3 if (u, v, key) in incident_set else 1.0
        
        profile = traffic_profiles.get(road_class)
        if profile:
            multiplier = profile.pattern_multipliers.get(pattern.value, 1.0)
            effective_speed = base_speed * multiplier * incident_factor
        else:
            effective_speed = base_speed * incident_factor
        
        effective_speed = max(effective_speed, base_speed * 0.1)
        
        # Update travel time
        speed_ms = effective_speed * 0.44704
        new_travel_time = length / max(speed_ms, 0.1)
        
        # Update all mode-specific travel times
        for mode_key in [k for k in data.keys() if k.startswith("travel_time_")]:
            base_time = data.get(mode_key, new_travel_time)
            data[mode_key] = new_travel_time
        
        data["speed_mph_current"] = effective_speed
        data["traffic_pattern"] = pattern.value
        data["incident_factor"] = incident_factor
        
        updated[(u, v, key)] = {
            "old_speed": base_speed,
            "new_speed": effective_speed,
            "new_travel_time": new_travel_time,
            "pattern": pattern.value,
        }
    
    return updated


def generate_traffic_scenario(
    graph,
    scenario: str = "morning_peak",
    traffic_profiles: dict[str, TrafficProfile] = None,
) -> dict:
    """
    Apply a predefined traffic scenario to the graph.
    
    Scenarios:
    - free_flow: No congestion
    - morning_peak: 7-9 AM weekday
    - evening_peak: 5-7 PM weekday
    - midday: 10 AM - 3 PM
    - night: 10 PM - 5 AM
    - weekend: Weekend pattern
    - incident: Major incident on primary roads
    
    Args:
        graph: Routing graph
        scenario: Scenario name
        traffic_profiles: Traffic profiles
        
    Returns:
        Dict of updates applied
    """
    scenario_hours = {
        "free_flow": (14, "weekday"),
        "morning_peak": (8, "weekday"),
        "evening_peak": (17, "weekday"),
        "midday": (12, "weekday"),
        "night": (23, "weekday"),
        "weekend": (10, "weekend"),
        "incident": (8, "weekday"),
    }
    
    if scenario not in scenario_hours:
        raise ValueError(f"Unknown scenario: {scenario}")
    
    hour, day_type = scenario_hours[scenario]
    
    # For incident scenario, add incident on primary roads
    incident_edges = None
    if scenario == "incident":
        incident_edges = [
            (u, v, key) for u, v, key, data in graph.edges(keys=True, data=True)
            if data.get("road_class", "").upper() == "PRIMARY"
        ][:3]  # Affect first 3 primary edges
    
    return simulate_traffic(
        graph,
        traffic_profiles=traffic_profiles,
        hour=hour,
        day_type=day_type,
        incident_edges=incident_edges,
    )


def apply_dynamic_weights(
    graph,
    weight_func: Callable[[dict], float],
) -> None:
    """
    Apply dynamic weight function to all edges.
    
    Args:
        graph: Routing graph
        weight_func: Function(edge_data) -> weight value
    """
    for u, v, key, data in graph.edges(keys=True, data=True):
        data["dynamic_weight"] = weight_func(data)