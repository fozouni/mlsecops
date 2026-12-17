import os
import sys

import pandas as pd
import yaml
import mlflow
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


def encode_categories(df: pd.DataFrame) -> pd.DataFrame:
    unknown = set(df["merchant_category"]) - set(CATEGORY_MAP)
    if unknown:
        raise ValueError(f"Unknown merchant categories: {unknown}")
    df = df.copy()
    df["merchant_category"] = df["merchant_category"].map(CATEGORY_MAP)
    return df


def evaluate(model, X_test, y_test, threshold=0.50) -> dict:
    y_proba = model.predict_proba(X_test)[:, 1]
    y_pred = (y_proba >= threshold).astype(int)

    return {
        "accuracy": accuracy_score(y_test, y_pred),
        "precision": precision_score(y_test, y_pred, zero_division=0),
        "recall": recall_score(y_test, y_pred, zero_division=0),
        "f1": f1_score(y_test, y_pred, zero_division=0),
        "roc_auc": roc_auc_score(y_test, y_proba),
    }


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
                    loss="log_loss",
                    random_state=42,
                    learning_rate="constant",
                    eta0=0.01,
                    max_iter=1000,
                    tol=1e-3,
                ),
            ),
        ]
    )

    mlflow.set_tracking_uri(config["mlflow"]["tracking_uri"])
    mlflow.set_experiment(config["mlflow"]["experiment_name"])

    with mlflow.start_run():
        mlflow.log_params(
            {
                "loss": "log_loss",
                "random_state": 42,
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


if __name__ == "__main__":
    main()
