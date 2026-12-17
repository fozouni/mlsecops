import os
import glob
import json
import sys
from datetime import datetime

import pandas as pd
import yaml
import mlflow
import skops.io as sio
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


with open("params.yaml", "r") as f:
    config = yaml.safe_load(f)


def continuous_training():
    try:
        model = sio.load(MODEL_PATH, trusted=TRUSTED_TYPES)
        print("Loaded existing model from", MODEL_PATH)
    except FileNotFoundError:
        print("No existing model found. Run simple_train.py first.")
        return

    # Load Test Data
    test_data = encode_categories(pd.read_csv("data/raw/test.csv"))
    X_test = test_data[FEATURE_COLS]
    y_test = test_data["is_fraud"]

    print("Loading original train data for replay buffer...")
    old_train_data = encode_categories(pd.read_csv("data/raw/train.csv"))

    new_batch_files = sorted(glob.glob("data/new_batches/*.csv"))
    if not new_batch_files:
        print("No new data batches found")
        return
    print(f"Found {len(new_batch_files)} new batches")

    mlflow.set_tracking_uri(config["mlflow"]["tracking_uri"])
    mlflow.set_experiment(config["mlflow"]["cts_experiment_name"])

    with mlflow.start_run():

        baseline = evaluate(model, X_test, y_test)
        for k, v in baseline.items():
            mlflow.log_metric(f"baseline_{k}", v)
        print(f"Baseline test metrics: {baseline}")

        total_new_samples = 0

        for batch_idx, batch_file in enumerate(new_batch_files):
            print(f"Processing {batch_file}")
            data = pd.read_csv(batch_file)

            try:
                data = encode_categories(data)
            except ValueError as e:
                print(f"Skipping {batch_file}: {e}")
                continue

            X_new = data[FEATURE_COLS]
            y_new = data["is_fraud"]

            replay_sample = old_train_data.sample(n=len(X_new), random_state=42)
            X_mixed = pd.concat([X_new, replay_sample[FEATURE_COLS]])
            y_mixed = pd.concat([y_new, replay_sample["is_fraud"]])

            # Shuffle the mixed data
            shuffle_idx = (
                pd.Series(range(len(X_mixed))).sample(frac=1, random_state=42).values
            )
            X_mixed = X_mixed.iloc[shuffle_idx]  # type: ignore
            y_mixed = y_mixed.iloc[shuffle_idx]  # type: ignore

            X_scaled = model.named_steps["scaler"].transform(X_mixed)
            model.named_steps["clf"].partial_fit(
                X_scaled, y_mixed, classes=[False, True]
            )  # 🚩 HERE we indeed are doing incremental learning stuffs for our model
            total_new_samples += len(X_new)

            batch_metrics = evaluate(model, X_test, y_test)
            for k, v in batch_metrics.items():
                mlflow.log_metric(f"batch_{batch_idx}_{k}", v)
            print(f"  After batch {batch_idx}: {batch_metrics}")

            os.makedirs("data/processed_batches", exist_ok=True)
            os.rename(
                batch_file,
                os.path.join("data/processed_batches", os.path.basename(batch_file)),
            )

        sio.dump(model, MODEL_PATH)
        print(f"Model updated and saved to {MODEL_PATH}")

        final_metrics = evaluate(model, X_test, y_test)
        for k, v in final_metrics.items():
            mlflow.log_metric(f"final_{k}", v)

        mlflow.log_metric("total_new_samples", total_new_samples)
        mlflow.log_artifact(MODEL_PATH)

        metrics_data = {
            "timestamp": datetime.now().isoformat(),
            "new_samples_processed": total_new_samples,
            "model_path": MODEL_PATH,
            "baseline": baseline,
            "final": final_metrics,
        }
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        os.makedirs("metrics", exist_ok=True)
        with open(f"metrics/continuous_metrics_{timestamp}.json", "w") as f:
            json.dump(metrics_data, f, indent=2)

        print(
            f"Continuous training completed. "
            f"Processed {total_new_samples} new samples"
        )
        print(f"Final test metrics: {final_metrics}")


if __name__ == "__main__":
    continuous_training()
