import os
import sys

import pandas as pd
import yaml
import mlflow
from mlflow import MlflowClient
import skops.io as sio
from sklearn.linear_model import SGDClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    roc_auc_score,
)

sys.path.append("src")

# Single source of truth for category encoding.
# train.py, continuous_train.py and the FastAPI app MUST all use this same map.
KNOWN_CATEGORIES = ["gas", "grocery", "online", "restaurant", "retail"]
CATEGORY_MAP = {cat: i for i, cat in enumerate(KNOWN_CATEGORIES)}

FEATURE_COLS = [
    "amount",
    "hour",
    "day_of_week",
    "merchant_category",
    "previous_amount",
    "time_since_last",
]

MODEL_PATH = "models/fraud_detector.skops"
MODEL_FILENAME = os.path.basename(MODEL_PATH)  # the artifact name inside the MLflow run

# The name this model is registered under in the MLflow Model Registry.
# This is what you search for in the MLflow UI ("Models" tab) to set the "prod" alias.
REGISTERED_MODEL_NAME = "fraud_detector"

TRUSTED_TYPES = [
    "sklearn.pipeline.Pipeline",
    "sklearn.preprocessing._data.StandardScaler",
    "sklearn.linear_model._stochastic_gradient.SGDClassifier",
]


def encode_categories(df: pd.DataFrame) -> pd.DataFrame:
    unknown = set(df["merchant_category"]) - set(CATEGORY_MAP)
    if unknown:
        raise ValueError(f"Unknown merchant categories: {unknown}")
    df = df.copy()
    df["merchant_category"] = df["merchant_category"].map(CATEGORY_MAP)
    return df


def evaluate(model, X_test, y_test) -> dict:
    y_pred = model.predict(X_test)
    y_proba = model.predict_proba(X_test)[:, 1]
    return {
        "accuracy": accuracy_score(y_test, y_pred),
        "precision": precision_score(y_test, y_pred, zero_division=0),
        "recall": recall_score(y_test, y_pred, zero_division=0),
        "f1": f1_score(y_test, y_pred, zero_division=0),
        "roc_auc": roc_auc_score(y_test, y_proba),
    }


def register_model_version(run_id: str) -> str:
    """Register the skops artifact from this run as a new version of
    REGISTERED_MODEL_NAME, and return the new version number.

    We use the lower-level MlflowClient.create_model_version(...) instead of the
    convenience helper mlflow.register_model(...): that helper now expects models
    logged through mlflow.<flavor>.log_model (MLflow's own "Logged Model" concept),
    which is not what we want here, since those flavors serialize with pickle.
    We are registering our own skops file as the artifact instead, so loading it
    later never needs anything but skops's trusted-types check.
    """
    client = MlflowClient()

    # Create the registered model the first time this script ever runs; ignore
    # the error every time after that.
    try:
        client.create_registered_model(REGISTERED_MODEL_NAME)
    except mlflow.exceptions.MlflowException:  # type: ignore
        pass  # already exists

    source = f"runs:/{run_id}/{MODEL_FILENAME}"
    model_version = client.create_model_version(
        name=REGISTERED_MODEL_NAME, source=source, run_id=run_id
    )
    return model_version.version


def main():
    with open("params.yaml", "r") as f:
        config = yaml.safe_load(f)

    print("Loading data...")
    train_data = pd.read_csv("data/raw/train.csv")
    test_data = pd.read_csv("data/raw/test.csv")

    print("Preprocessing data...")
    train_data = encode_categories(train_data)
    test_data = encode_categories(test_data)

    X_train = train_data[FEATURE_COLS]
    y_train = train_data["is_fraud"]
    X_test = test_data[FEATURE_COLS]
    y_test = test_data["is_fraud"]

    model = Pipeline(
        [
            ("scaler", StandardScaler()),
            (
                "clf",
                SGDClassifier(
                    loss=config["model"]["loss"],
                    random_state=config["model"]["random_state"],
                ),
            ),
        ]
    )

    mlflow.set_tracking_uri(config["mlflow"]["tracking_uri"])
    mlflow.set_experiment(config["mlflow"]["experiment_name"])

    with mlflow.start_run() as run:
        mlflow.log_params(
            {
                "loss": config["model"]["loss"],
                "random_state": config["model"]["random_state"],
                "train_samples": len(X_train),
                "test_samples": len(X_test),
            }
        )

        print(f"Training model on {len(X_train)} samples...")
        model.fit(X_train, y_train)

        os.makedirs("models", exist_ok=True)
        sio.dump(model, MODEL_PATH)
        print(f"Model saved to {MODEL_PATH}")

        metrics = evaluate(model, X_test, y_test)
        for k, v in metrics.items():
            mlflow.log_metric(f"test_{k}", v)
        mlflow.log_artifact(MODEL_PATH)

        print(f"Test metrics: {metrics}")

        version = register_model_version(run.info.run_id)
        print(
            f"Registered as '{REGISTERED_MODEL_NAME}' version {version}.\n"
            f"Open the MLflow UI, go to Models > {REGISTERED_MODEL_NAME} > "
            f"version {version}, and add the alias 'prod' to make the API serve it."
        )


if __name__ == "__main__":
    main()
