"""
Calibration package for SynthGIS.

Provides parameter calibration for synthetic town generation by matching
generated morphology to real-city targets. Supports:

- Latin Hypercube parameter sampling
- Morphology metrics computation (momepy integration)
- Model training (XGBoost inverse model: target morphology → parameters)
- Spatial regression for parameter sensitivity analysis
- CLI calibration command
"""

from .inverse import InverseModel
from .metrics import MorphologyMetrics
from .sampler import LatinHypercubeSampler, SamplePoint
from .trainer import CalibrationResult, CalibrationTrainer

__all__ = [
    "LatinHypercubeSampler",
    "SamplePoint",
    "MorphologyMetrics",
    "CalibrationTrainer",
    "CalibrationResult",
    "InverseModel",
]
