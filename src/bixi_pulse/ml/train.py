"""Entraîne le modèle de prévision à 60 minutes et l'enregistre dans MLflow."""
import argparse
import os
import tempfile

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import mlflow
import numpy as np
import pandas as pd
from dotenv import load_dotenv
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error

from bixi_pulse.ml.features import FEATURES, TARGET, add_features, temporal_split

load_dotenv()

EXPERIMENT = "bixi-pulse-forecast"
REGISTERED_MODEL = "bixi-pulse-forecast-60min"
MODEL_PARAMS = {"loss": "absolute_error", "max_iter": 300, "random_state": 0}
# Type interne de scikit-learn que nous déclarons sûr : le modèle est créé par nous-mêmes.
TRUSTED_TYPES = ["sklearn.ensemble._hist_gradient_boosting.predictor.TreePredictor"]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Entraîne le modèle bixi-pulse.")
    parser.add_argument("--gold", default="data/gold/station_forecast.parquet", help="Fichier Parquet du gold")
    parser.add_argument("--valid-start", default="2026-11-24", help="Début de la validation (heure de Montréal)")
    parser.add_argument("--test-start", default="2026-12-01", help="Début du test (heure de Montréal)")
    return parser.parse_args(argv)


def fit_model(train: pd.DataFrame) -> HistGradientBoostingRegressor:
    """Apprend la VARIATION du nombre de vélos dans 60 minutes."""
    model = HistGradientBoostingRegressor(**MODEL_PARAMS)
    model.fit(train[FEATURES], train[TARGET] - train["bikes"])
    return model


def predict(model: HistGradientBoostingRegressor, df: pd.DataFrame) -> np.ndarray:
    """Prévision = vélos actuels + variation prédite, bornée entre 0 et la capacité."""
    return np.clip(df["bikes"] + model.predict(df[FEATURES]), 0, df["capacity"]).to_numpy()


def evaluate(df: pd.DataFrame, pred: np.ndarray, prefix: str) -> dict[str, float]:
    """Compare le modèle à la persistance (« rien ne change ») sur plusieurs métriques."""
    y = df[TARGET].to_numpy()
    persistence = df["bikes"].to_numpy()
    low = df["bikes"].to_numpy() <= 2
    mae_model = mean_absolute_error(y, pred)
    mae_persistence = mean_absolute_error(y, persistence)
    return {
        f"{prefix}_mae_model": mae_model,
        f"{prefix}_mae_persistence": mae_persistence,
        f"{prefix}_skill": 1 - mae_model / mae_persistence,
        f"{prefix}_mae_low_stock_model": mean_absolute_error(y[low], pred[low]),
        f"{prefix}_mae_low_stock_persistence": mean_absolute_error(y[low], persistence[low]),
    }


def plot_error_by_hour(df: pd.DataFrame, pred: np.ndarray) -> plt.Figure:
    """Erreur moyenne par heure locale : modèle contre persistance."""
    errors = pd.DataFrame({
        "hour": df["hour_local"].to_numpy(),
        "modèle": np.abs(df[TARGET].to_numpy() - pred),
        "persistance": np.abs(df[TARGET].to_numpy() - df["bikes"].to_numpy()),
    })
    fig, ax = plt.subplots(figsize=(8, 4))
    errors.groupby("hour")[["modèle", "persistance"]].mean().plot(ax=ax, marker="o")
    ax.set(title="MAE par heure (test)", xlabel="Heure locale", ylabel="MAE (vélos)")
    fig.tight_layout()
    return fig


def plot_residuals(df: pd.DataFrame, pred: np.ndarray) -> plt.Figure:
    """Distribution des erreurs (réel - prévu) sur le test."""
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.hist(df[TARGET].to_numpy() - pred, bins=np.arange(-15.5, 16.5, 1))
    ax.set(title="Résidus sur le test", xlabel="Réel - prévu (vélos)", ylabel="Nombre de prévisions")
    fig.tight_layout()
    return fig

def log_and_register(model: HistGradientBoostingRegressor, input_example: pd.DataFrame) -> str:
    """Sauvegarde le modèle dans le run, puis l'inscrit au registre (API compatible Azure ML)."""
    run = mlflow.active_run()
    with tempfile.TemporaryDirectory() as tmp:
        local_path = os.path.join(tmp, "model")
        mlflow.sklearn.save_model(
            model, local_path, input_example=input_example, skops_trusted_types=TRUSTED_TYPES
        )
        mlflow.log_artifacts(local_path, artifact_path="model")

    client = mlflow.MlflowClient()
    try:
        client.create_registered_model(REGISTERED_MODEL)
    except mlflow.exceptions.MlflowException as error:
        if error.error_code != "RESOURCE_ALREADY_EXISTS":
            raise
    version = client.create_model_version(
        REGISTERED_MODEL, source=f"{run.info.artifact_uri}/model", run_id=run.info.run_id
    )
    return version.version



def main() -> None:
    args = parse_args()
    df = add_features(pd.read_parquet(args.gold))
    train, valid, test = temporal_split(df, args.valid_start, args.test_start)
    print(f"Train : {len(train):,} | Validation : {len(valid):,} | Test : {len(test):,}")

    mlflow.set_tracking_uri(os.environ["MLFLOW_TRACKING_URI"])
    mlflow.set_experiment(EXPERIMENT)
    with mlflow.start_run(run_name="hgb-delta-absolute"):
        mlflow.log_params(MODEL_PARAMS)
        mlflow.log_params({
            "horizon_min": 60,
            "valid_start": args.valid_start,
            "test_start": args.test_start,
            "n_features": len(FEATURES),
            "n_train": len(train),
            "n_valid": len(valid),
            "n_test": len(test),
            "n_stations": df["station_id"].nunique(),
        })

        model = fit_model(train)
        mlflow.log_metrics(evaluate(valid, predict(model, valid), "valid"))

        final_model = fit_model(pd.concat([train, valid]))
        test_pred = predict(final_model, test)
        test_metrics = evaluate(test, test_pred, "test")
        mlflow.log_metrics(test_metrics)

        mlflow.log_figure(plot_error_by_hour(test, test_pred), "error_by_hour.png")
        mlflow.log_figure(plot_residuals(test, test_pred), "residuals.png")
        version = log_and_register(final_model, test[FEATURES].head(5))
        print(f"Modèle {REGISTERED_MODEL} enregistré, version {version}")

        for name, value in test_metrics.items():
            print(f"{name:32s} {value:.3f}")


if __name__ == "__main__":
    main()