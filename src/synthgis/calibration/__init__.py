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

from .sampler import LatinHypercubeSampler, SamplePoint
from .metrics import MorphologyMetrics
from .trainer import CalibrationTrainer, CalibrationResult
from .inverse import InverseModel

__all__ = [
    "LatinHypercubeSampler",
    "SamplePoint",
    "MorphologyMetrics",
    "CalibrationTrainer",
    "CalibrationResult",
    "InverseModel",
]
