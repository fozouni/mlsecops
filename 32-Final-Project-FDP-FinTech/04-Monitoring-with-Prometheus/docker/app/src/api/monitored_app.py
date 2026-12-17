import sys

import pandas as pd
import yaml
import skops.io as sio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from pydantic import BaseModel
import uvicorn

from prometheus_fastapi_instrumentator import Instrumentator

sys.path.append("src")
from monitoring.simple_monitor import monitor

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

TRUSTED_TYPES = [
    "sklearn.pipeline.Pipeline",
    "sklearn.preprocessing._data.StandardScaler",
    "sklearn.linear_model._stochastic_gradient.SGDClassifier",
]

model = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global model
    try:
        model = sio.load(MODEL_PATH, trusted=TRUSTED_TYPES)
        print(f"Model loaded from {MODEL_PATH}")
    except FileNotFoundError:
        print(f"Model file not found at {MODEL_PATH}. Run train.py first.")
    except Exception as e:
        print(f"Error loading model: {e}")

    yield

    print("Shutting down application")


app = FastAPI(title="Monitored Fraud Detection API", lifespan=lifespan)

Instrumentator().instrument(app).expose(app)


class TransactionRequest(BaseModel):
    amount: float
    hour: int
    day_of_week: int
    merchant_category: str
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


@app.post("/reload-model")
async def reload_model():
    global model
    try:
        new_model = sio.load(MODEL_PATH, trusted=TRUSTED_TYPES)
        model = new_model
        return {"status": "reloaded", "model_loaded 😎": True}
    except FileNotFoundError:
        return {"status": "error", "detail": f"Model not found at {MODEL_PATH} 😔"}
    except Exception as e:
        return {"status": "error", "detail": str(e)}


@app.get("/health")
async def health_check():
    return {"status": "healthy", "model_loaded": model is not None}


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
    }


@app.get("/")
async def root():
    return {"message": "😎 Welcome to the MLSecOps project of this course."}


with open("params.yaml", "r") as f:
    config = yaml.safe_load(f)


if __name__ == "__main__":
    uvicorn.run(app, host=config["api"]["host"], port=config["api"]["port"])
