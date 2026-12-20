"""
Latin Hypercube parameter sampler for SynthGIS calibration.

Provides space-filling parameter sampling across generation parameter
dimensions for calibration experiments.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np
from scipy.stats import qmc


@dataclass(slots=True)
class SamplePoint:
    """A single parameter sample point."""
    point_id: int
    parameters: dict[str, float]
    morphology_metrics: Optional[dict[str, float]] = None
    score: Optional[float] = None


@dataclass(slots=True)
class LatinHypercubeSampler:
    """
    Latin Hypercube sampler for town generation parameters.

    Generates space-filling parameter samples across the specified
    parameter ranges. Each dimension is stratified into n equal-probability
    intervals, and one sample is drawn from each interval.

    Parameters commonly sampled:
    - street_density (km/km²)
    - block_size (m²)
    - residential_proportion (0-1)
    - commercial_proportion (0-1)
    - building_floor_mean
    - setback_mean (m)
    """

    parameter_ranges: dict[str, tuple[float, float]]
    seed: int = 42
    param_names: list[str] = field(init=False)
    n_params: int = field(init=False)
    samples: list[SamplePoint] = field(init=False, default_factory=list)

    def __post_init__(self):
        self.param_names = list(self.parameter_ranges.keys())
        self.n_params = len(self.param_names)
        self.samples = []

    def sample(self, n_samples: int) -> list[SamplePoint]:
        """
        Generate Latin Hypercube samples.

        Args:
            n_samples: Number of sample points to generate.

        Returns:
            List of SamplePoint objects with parameters mapped to ranges.
        """
        sampler = qmc.LatinHypercube(d=self.n_params, seed=self.seed)
        unit_samples = sampler.random(n=n_samples)

        # Scale unit samples to parameter ranges
        scaled = qmc.scale(
            unit_samples,
            [self.parameter_ranges[name][0] for name in self.param_names],
            [self.parameter_ranges[name][1] for name in self.param_names],
        )

        self.samples = []
        for i in range(n_samples):
            params = {
                self.param_names[j]: float(scaled[i, j])
                for j in range(self.n_params)
            }
            self.samples.append(SamplePoint(point_id=i, parameters=params))

        return self.samples

    def add_results(
        self,
        point_id: int,
        morphology_metrics: dict[str, float],
        score: Optional[float] = None,
    ) -> None:
        """Add morphology metrics and score to a sample point."""
        for sample in self.samples:
            if sample.point_id == point_id:
                sample.morphology_metrics = morphology_metrics
                sample.score = score
                break

    def to_dataframe(self):
        """Convert samples to a pandas DataFrame."""
        import pandas as pd

        rows = []
        for sample in self.samples:
            row = {"point_id": sample.point_id}
            row.update(sample.parameters)
            if sample.morphology_metrics:
                for k, v in sample.morphology_metrics.items():
                    row[f"m_{k}"] = v
            if sample.score is not None:
                row["score"] = sample.score
            rows.append(row)
        return pd.DataFrame(rows)

    def best_sample(self, n: int = 1) -> list[SamplePoint]:
        """Return the top-n samples by score (ascending = better)."""
        scored = [s for s in self.samples if s.score is not None]
        scored.sort(key=lambda s: s.score)
        return scored[:n]