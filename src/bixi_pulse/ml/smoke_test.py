"""Vérifie que MLflow peut enregistrer une exécution dans Azure Machine Learning."""
import os

import mlflow
from dotenv import load_dotenv

load_dotenv()


def main() -> None:
    mlflow.set_tracking_uri(os.environ["MLFLOW_TRACKING_URI"])
    mlflow.set_experiment("bixi-pulse-smoke-test")
    with mlflow.start_run(run_name="connexion-test") as run:
        mlflow.log_param("horizon_min", 60)
        mlflow.log_metric("mae_persistance", 1.01)
        print(f"Exécution enregistrée : {run.info.run_id}")
    print(f"Serveur de suivi : {mlflow.get_tracking_uri()}")


if __name__ == "__main__":
    main()