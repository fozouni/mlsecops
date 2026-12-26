import sys
import tempfile

import pandas as pd
import yaml
import mlflow
from mlflow import MlflowClient
import skops.io as sio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
import uvicorn

from prometheus_fastapi_instrumentator import Instrumentator

sys.path.append("src")
from monitoring.simple_monitor import monitor

# --- Must match train.py exactly ---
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

REGISTERED_MODEL_NAME = "fraud_detector"
MODEL_ALIAS = "prod"  # the alias you set from the MLflow UI

TRUSTED_TYPES = [
    "sklearn.pipeline.Pipeline",
    "sklearn.preprocessing._data.StandardScaler",
    "sklearn.linear_model._stochastic_gradient.SGDClassifier",
]
# ------------------------------------

model = None
model_version = None  # which registry version is currently loaded, for /health


def load_prod_model():
    """Ask the MLflow registry which version currently holds the MODEL_ALIAS
    alias, download its skops artifact, and load it with the same
    trusted-types check the rest of the course has used throughout.

    Raises on any failure, so callers can decide how to handle "no model yet"
    vs. a real error, instead of silently leaving an old model in memory.
    """
    client = MlflowClient()
    mv = client.get_model_version_by_alias(REGISTERED_MODEL_NAME, MODEL_ALIAS)

    with tempfile.TemporaryDirectory() as tmp_dir:
        local_path = mlflow.artifacts.download_artifacts(  # type: ignore
            artifact_uri=mv.source, dst_path=tmp_dir
        )
        loaded = sio.load(local_path, trusted=TRUSTED_TYPES)

    return loaded, mv.version


@asynccontextmanager
async def lifespan(app: FastAPI):
    global model, model_version
    with open("params.yaml", "r") as f:
        config = yaml.safe_load(f)
    mlflow.set_tracking_uri(config["mlflow"]["tracking_uri"])

    try:
        model, model_version = load_prod_model()
        print(
            f"Loaded '{REGISTERED_MODEL_NAME}' version {model_version} "
            f"(alias '{MODEL_ALIAS}') from MLflow."
        )
    except mlflow.exceptions.MlflowException as e:  # type: ignore
        print(
            f"No model is currently aliased '{MODEL_ALIAS}' for "
            f"'{REGISTERED_MODEL_NAME}' (or MLflow is unreachable): {e}\n"
            f"Run train.py, then set the '{MODEL_ALIAS}' alias in the MLflow UI."
        )

    yield

    print("Shutting down application")


app = FastAPI(title="Monitored Fraud Detection API", lifespan=lifespan)
Instrumentator().instrument(app).expose(app)


class TransactionRequest(BaseModel):
    amount: float
    hour: int
    day_of_week: int
    merchant_category: str  # categorical name, e.g. "online"
    previous_amount: float
    time_since_last: float


def build_features(tx: TransactionRequest) -> pd.DataFrame:
    if tx.merchant_category not in CATEGORY_MAP:
        raise ValueError(
            f"Unknown merchant_category '{tx.merchant_category}'. "
            f"Expected one of {KNOWN_CATEGORIES}."
        )
    row = tx.model_dump()
    row["merchant_category"] = CATEGORY_MAP[tx.merchant_category]
    return pd.DataFrame([row])[FEATURE_COLS]


@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "model_loaded": model is not None,
        "registered_model_name": REGISTERED_MODEL_NAME,
        "alias": MODEL_ALIAS,
        "served_version": model_version,
    }


@app.post("/reload-model")
async def reload_model():
    """Re-check the MLflow registry for whatever version currently holds the
    'prod' alias and load it, without restarting the process. Call this right
    after promoting a new version (by hand now; from Jenkins later)."""
    global model, model_version
    try:
        new_model, new_version = load_prod_model()
    except mlflow.exceptions.MlflowException as e:  # type: ignore
        return {"reloaded": False, "error": str(e)}

    if new_version == model_version:
        return {
            "reloaded": False,
            "reason": "already serving this version",
            "served_version": model_version,
        }

    model, model_version = new_model, new_version
    return {"reloaded": True, "served_version": model_version}


@app.post("/predict")
async def predict_fraud(transaction: TransactionRequest):
    global model
    if model is None:
        return {"error": "Model not loaded"}

    try:
        data = build_features(transaction)
    except ValueError as e:
        return {"error": str(e)}

    proba = float(model.predict_proba(data)[0, 1])
    is_fraud = proba > 0.5

    monitor.log_prediction(is_fraud)

    return {
        "fraud_probability": proba,
        "is_fraud": bool(is_fraud),
        "served_model_version": model_version,
    }


@app.get("/")
async def root():
    return {"welcome to the course guys 😎"}


with open("params.yaml", "r") as f:
    config = yaml.safe_load(f)


if __name__ == "__main__":
    uvicorn.run(app, host=config["api"]["host"], port=config["api"]["port"])
