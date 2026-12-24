import sys

import pandas as pd
import yaml
import skops.io as sio
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from contextlib import asynccontextmanager
import uvicorn

sys.path.append("src")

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
# ------------------------------------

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
    print("Application shutting down")


app = FastAPI(title="Simple Fraud Detection API", lifespan=lifespan)


class TransactionRequest(BaseModel):
    amount: float
    hour: int
    day_of_week: int
    merchant_category: str  # categorical, same values as training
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
    return {"status": "ok", "model_loaded": model is not None}


@app.post("/predict")
async def predict_fraud(transaction: TransactionRequest):
    if model is None:
        return {"error": "Model not loaded"}

    try:
        data = build_features(transaction)
    except ValueError as e:
        return {"error": str(e)}

    proba = float(model.predict_proba(data)[0, 1])
    return {
        "fraud_probability": proba,
        "is_fraud": proba > 0.5,
    }


@app.get("/", response_class=HTMLResponse)
async def root():
    return """
    <html>
        <head>
            <style>
                body {
                    display: flex;
                    justify-content: center;
                    align-items: center;
                    height: 100vh;
                    margin: 0;
                    font-family: Arial, sans-serif;
                }
                .container { text-align: center; }
            </style>
        </head>
        <body>
            <div class="container">
                <p>😎 Welcome to the MLOps Project of this course.</p>
                <p>🚀 Check <a href="/docs">/docs</a> for API documentation.</p>
                <p>😉 Best Wishes for you</p>
                <p><a href="https://m-fozouni.ir/mlsecops" target="_blank" rel="noopener noreferrer">👉 MLSecOps Course</a></p>
            </div>
        </body>
    </html>
    """


with open("params.yaml", "r") as f:
    config = yaml.safe_load(f)


if __name__ == "__main__":
    uvicorn.run(app, host=config["api"]["host"], port=config["api"]["port"])
