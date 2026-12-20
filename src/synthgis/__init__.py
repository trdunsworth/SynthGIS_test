"""
SynthGIS — Synthetic City GIS Generator for NG9-1-1 Compliance

A seed-locked procedural generator that produces NENA-STA-006.3-compliant
synthetic city data as GeoPackage/PostGIS for NG9-1-1 testing, training,
and SynthCCD incident generation.
"""

__version__ = "0.1.0"
__author__ = "Tony Dunsworth"
__license__ = "MIT"

from .config import TownSpec, CRSConfig, StreetHierarchyConfig, ZoningConfig, SchoolConfig
from .demographics import PopulationEstimate, estimate_population
from .h3_index import H3Indexer, create_h3_indexer
from .seeding import SeedState
from .services import create_routing_app, RoutingService, create_lost_app, LoSTService
from .terrain import TerrainModel, create_terrain_model
from .calibration import (
    LatinHypercubeSampler, SamplePoint, MorphologyMetrics,
    CalibrationTrainer, CalibrationResult, InverseModel,
)
from .geocode import Geocoder, GeocodeResult, ValidationResult, create_geocoder
from .viz.mapping import plot_town, create_multi_panel_map

__all__ = [
    "TownSpec",
    "CRSConfig",
    "StreetHierarchyConfig",
    "ZoningConfig",
    "SchoolConfig",
    "SeedState",
    "PopulationEstimate",
    "estimate_population",
    "H3Indexer",
    "create_h3_indexer",
    "create_routing_app",
    "RoutingService",
    "create_lost_app",
    "LoSTService",
    "TerrainModel",
    "create_terrain_model",
    "LatinHypercubeSampler",
    "SamplePoint",
    "MorphologyMetrics",
    "CalibrationTrainer",
    "CalibrationResult",
    "InverseModel",
    "Geocoder",
    "GeocodeResult",
    "ValidationResult",
    "create_geocoder",
    "plot_town",
    "create_multi_panel_map",
]