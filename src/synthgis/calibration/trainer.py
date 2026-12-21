"""
Calibration model trainer for SynthGIS.

Trains surrogate models that map generation parameters to morphology metrics,
enabling inverse calibration (target morphology → optimal parameters).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import mean_squared_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler


@dataclass(slots=True)
class CalibrationResult:
    """Result of a calibration run."""

    success: bool
    best_parameters: dict[str, float]
    best_score: float
    n_samples: int
    model_metrics: dict[str, float]
    inverse_model: object | None = None
    warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class CalibrationTrainer:
    """
    Trains surrogate models for town generation parameter calibration.

    Uses XGBoost to learn the mapping from generation parameters to
    morphology metrics, enabling inverse calibration.
    """

    parameter_names: list[str]
    metric_names: list[str]
    seed: int = 42

    # Surrogate models: one XGBoost regressor per metric
    models: dict[str, xgb.XGBRegressor] = field(init=False, default_factory=dict)
    scalers: dict[str, StandardScaler] = field(init=False, default_factory=dict)
    feature_importance: dict[str, dict[str, float]] = field(init=False, default_factory=dict)

    def train(
        self,
        samples_df: pd.DataFrame,
    ) -> CalibrationResult:
        """
        Train surrogate models on sampled data.

        Args:
            samples_df: DataFrame with parameter columns and metric columns
                (prefixed with 'm_').

        Returns:
            CalibrationResult with trained models and metrics.
        """
        warnings: list[str] = []

        # Prepare features (parameters) and targets (metrics)
        X = samples_df[self.parameter_names].values
        y_dict = {}
        for metric in self.metric_names:
            col = f"m_{metric}"
            if col in samples_df.columns:
                y_dict[metric] = samples_df[col].values
            else:
                warnings.append(f"Metric '{metric}' not found in samples")

        if not y_dict:
            return CalibrationResult(
                success=False,
                best_parameters={},
                best_score=float("inf"),
                n_samples=len(samples_df),
                model_metrics={},
                warnings=["No metrics found in samples"],
            )

        # Train one model per metric
        model_metrics: dict[str, float] = {}
        X_train, X_test = train_test_split(X, test_size=0.2, random_state=self.seed)

        for metric_name, y in y_dict.items():
            y_train, y_test = train_test_split(y, test_size=0.2, random_state=self.seed)

            # Scale features
            scaler = StandardScaler()
            X_train_s = scaler.fit_transform(X_train)
            X_test_s = scaler.transform(X_test)

            model = xgb.XGBRegressor(
                n_estimators=100,
                max_depth=6,
                learning_rate=0.1,
                subsample=0.8,
                colsample_bytree=0.8,
                random_state=self.seed,
                n_jobs=-1,
            )
            model.fit(X_train_s, y_train)

            # Evaluate
            y_pred = model.predict(X_test_s)
            rmse = float(np.sqrt(mean_squared_error(y_test, y_pred)))
            r2 = float(r2_score(y_test, y_pred))

            self.models[metric_name] = model
            self.scalers[metric_name] = scaler
            model_metrics[f"{metric_name}_rmse"] = rmse
            model_metrics[f"{metric_name}_r2"] = r2

            # Feature importance
            importance = dict(
                zip(
                    self.parameter_names,
                    model.feature_importances_.tolist(),
                    strict=False,
                )
            )
            self.feature_importance[metric_name] = importance

        return CalibrationResult(
            success=True,
            best_parameters={},
            best_score=float("inf"),
            n_samples=len(samples_df),
            model_metrics=model_metrics,
            warnings=warnings,
        )

    def predict_metrics(
        self,
        parameters: dict[str, float],
    ) -> dict[str, float]:
        """
        Predict morphology metrics for given generation parameters.

        Args:
            parameters: Dict of parameter_name -> value.

        Returns:
            Dict of metric_name -> predicted value.
        """
        predictions: dict[str, float] = {}

        X = np.array([[parameters.get(name, 0.0) for name in self.parameter_names]])

        for metric_name, model in self.models.items():
            scaler = self.scalers[metric_name]
            X_s = scaler.transform(X)
            pred = float(model.predict(X_s)[0])
            predictions[metric_name] = pred

        return predictions

    def inverse_calibrate(
        self,
        target_metrics: dict[str, float],
        n_iterations: int = 100,
        parameter_bounds: dict[str, tuple[float, float]] | None = None,
    ) -> dict[str, float]:
        """
        Inverse calibration: find parameters that produce target morphology.

        Uses XGBoost surrogate models + random search to find parameters
        that minimize the distance to target metrics.

        Args:
            target_metrics: Dict of metric_name -> target value.
            n_iterations: Number of random search iterations.
            parameter_bounds: Optional parameter bounds for search.

        Returns:
            Dict of parameter_name -> optimal value.
        """
        rng = np.random.default_rng(self.seed)

        if parameter_bounds is None:
            # Use reasonable defaults
            parameter_bounds = dict.fromkeys(self.parameter_names, (0.1, 10.0))

        best_params: dict[str, float] = {}
        best_score = float("inf")

        for _ in range(n_iterations):
            # Random parameter sample
            params = {}
            for name in self.parameter_names:
                low, high = parameter_bounds.get(name, (0.1, 10.0))
                params[name] = float(rng.uniform(low, high))

            # Predict metrics
            predictions = self.predict_metrics(params)

            # Compute score (normalized RMSE to targets)
            score = 0.0
            n_matched = 0
            for metric_name, target in target_metrics.items():
                if metric_name in predictions:
                    pred = predictions[metric_name]
                    if target != 0:
                        score += abs(pred - target) / abs(target)
                    else:
                        score += abs(pred)
                    n_matched += 1

            if n_matched > 0:
                score /= n_matched

            if score < best_score:
                best_score = score
                best_params = params.copy()

        return best_params

    def parameter_sensitivity(
        self,
        baseline_parameters: dict[str, float],
        metric_name: str,
        n_points: int = 20,
    ) -> pd.DataFrame:
        """
        Compute parameter sensitivity for a metric using spatial regression.

        Varies each parameter independently and measures the change in
        the target metric.

        Args:
            baseline_parameters: Baseline parameter values.
            metric_name: Target metric name.
            n_points: Number of points per parameter sweep.

        Returns:
            DataFrame with parameter, value, predicted_metric columns.
        """
        if metric_name not in self.models:
            raise ValueError(f"Metric '{metric_name}' not trained")

        rows = []
        scaler = self.scalers[metric_name]
        model = self.models[metric_name]

        for param_name in self.parameter_names:
            low, high = 0.1, 10.0  # Default bounds
            values = np.linspace(low, high, n_points)

            for val in values:
                params = baseline_parameters.copy()
                params[param_name] = float(val)

                X = np.array([[params.get(name, 0.0) for name in self.parameter_names]])
                X_s = scaler.transform(X)
                pred = float(model.predict(X_s)[0])

                rows.append(
                    {
                        "parameter": param_name,
                        "value": val,
                        "predicted_metric": pred,
                    }
                )

        return pd.DataFrame(rows)
