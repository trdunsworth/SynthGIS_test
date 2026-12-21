"""
Inverse calibration model for SynthGIS.

Maps target morphology metrics to optimal generation parameters using
a trained XGBoost surrogate model. Enables "what-if" calibration where
a user specifies desired urban morphology and the model suggests
generation parameters to achieve it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .trainer import CalibrationTrainer


@dataclass(slots=True)
class InverseModel:
    """
    Inverse calibration model for town generation.

    Wraps a trained CalibrationTrainer to provide:
    - Target morphology → optimal parameters (inverse calibration)
    - Parameter → morphology prediction (forward model)
    - Sensitivity analysis
    """

    trainer: CalibrationTrainer
    target_metrics: dict[str, float] = field(default_factory=dict)
    calibrated_parameters: dict[str, float] = field(default_factory=dict)
    calibration_history: list[dict] = field(default_factory=list)

    def calibrate(
        self,
        target_metrics: dict[str, float],
        n_iterations: int = 100,
        parameter_bounds: dict[str, tuple[float, float]] | None = None,
    ) -> dict[str, float]:
        """
        Find generation parameters that produce target morphology metrics.

        Args:
            target_metrics: Dict of metric_name -> target value.
            n_iterations: Number of random search iterations.
            parameter_bounds: Optional parameter bounds for search.

        Returns:
            Dict of parameter_name -> optimal value.
        """
        self.target_metrics = target_metrics.copy()
        self.calibrated_parameters = self.trainer.inverse_calibrate(
            target_metrics=target_metrics,
            n_iterations=n_iterations,
            parameter_bounds=parameter_bounds,
        )

        # Record calibration
        predicted = self.trainer.predict_metrics(self.calibrated_parameters)
        self.calibration_history.append(
            {
                "target_metrics": target_metrics.copy(),
                "calibrated_parameters": self.calibrated_parameters.copy(),
                "predicted_metrics": predicted,
                "n_iterations": n_iterations,
            }
        )

        return self.calibrated_parameters.copy()

    def forward(self, parameters: dict[str, float]) -> dict[str, float]:
        """
        Predict morphology metrics for given generation parameters.

        Args:
            parameters: Dict of parameter_name -> value.

        Returns:
            Dict of metric_name -> predicted value.
        """
        return self.trainer.predict_metrics(parameters)

    def sensitivity(
        self,
        baseline_parameters: dict[str, float],
        metric_name: str,
        n_points: int = 20,
    ):
        """
        Compute parameter sensitivity for a metric.

        Args:
            baseline_parameters: Baseline parameter values.
            metric_name: Target metric name.
            n_points: Number of points per parameter sweep.

        Returns:
            DataFrame with sensitivity results.
        """
        return self.trainer.parameter_sensitivity(
            baseline_parameters=baseline_parameters,
            metric_name=metric_name,
            n_points=n_points,
        )

    def calibration_quality(self) -> dict:
        """
        Assess calibration quality by comparing predicted vs target metrics.

        Returns:
            Dictionary with quality metrics (RMSE, max error, etc.).
        """
        if not self.target_metrics or not self.calibrated_parameters:
            return {"error": "No calibration performed yet"}

        predicted = self.trainer.predict_metrics(self.calibrated_parameters)

        errors = {}
        for metric, target in self.target_metrics.items():
            if metric in predicted:
                pred = predicted[metric]
                errors[metric] = {
                    "target": target,
                    "predicted": pred,
                    "absolute_error": abs(pred - target),
                    "relative_error": abs(pred - target) / abs(target)
                    if target != 0
                    else float("inf"),
                }

        if errors:
            max_rel_error = max(
                e["relative_error"] for e in errors.values() if e["relative_error"] != float("inf")
            )
            mean_abs_error = np.mean([e["absolute_error"] for e in errors.values()])
        else:
            max_rel_error = 0.0
            mean_abs_error = 0.0

        return {
            "calibrated_parameters": self.calibrated_parameters.copy(),
            "target_metrics": self.target_metrics.copy(),
            "predicted_metrics": predicted,
            "errors": errors,
            "max_relative_error": float(max_rel_error),
            "mean_absolute_error": float(mean_abs_error),
            "n_calibrations": len(self.calibration_history),
        }
