import os
import copy
import glob
import json
import sys
from datetime import datetime

import numpy as np
import pandas as pd
import yaml
import mlflow
from mlflow import MlflowClient
import skops.io as sio
from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    roc_auc_score,
)
from art.estimators.classification import SklearnClassifier
from art.utils import performance_diff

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
MODEL_FILENAME = os.path.basename(MODEL_PATH)

REGISTERED_MODEL_NAME = "fraud_detector"

TRUSTED_TYPES = [
    "sklearn.pipeline.Pipeline",
    "sklearn.preprocessing._data.StandardScaler",
    "sklearn.linear_model._stochastic_gradient.SGDClassifier",
]

# RONI-style gate (Reject On Negative Impact): how much ROC-AUC the
# retrained model is allowed to lose on data/raw/test.csv.
MAX_ACCEPTABLE_AUC_DROP = 0.05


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


def to_onehot(y) -> np.ndarray:
    y = np.asarray(y).astype(int)
    out = np.zeros((len(y), 2))
    out[np.arange(len(y)), y] = 1
    return out


def roni_gate(current_model, candidate_model, X_test, y_test, max_auc_drop: float):
    """🚩 Compares the model currently in production against the retrained
    candidate on the untouched golden set (X_test/y_test), using ART's own
    `performance_diff` utility, the same comparison ART's built-in
    RONIDefense does internally, run once for the whole retraining run
    rather than per sample.

    Returns (accept: bool, report: dict).
    """
    art_current = SklearnClassifier(model=current_model)
    art_candidate = SklearnClassifier(model=candidate_model)
    y_test_oh = to_onehot(y_test)

    def auc_from_probs(y_true_oh, y_pred_prob):
        y_true = np.argmax(y_true_oh, axis=1)
        return roc_auc_score(y_true, y_pred_prob[:, 1])

    # performance_diff = perf(model1) - perf(model2); positive means the
    # candidate is WORSE than the current model.
    auc_drop = performance_diff(
        art_current, art_candidate, X_test, y_test_oh, perf_function=auc_from_probs
    )

    report = {
        "golden_auc_drop": float(auc_drop),
        "threshold": max_auc_drop,
        "current_metrics": evaluate(current_model, X_test, y_test),
        "candidate_metrics": evaluate(candidate_model, X_test, y_test),
    }
    return auc_drop <= max_auc_drop, report


def register_model_version(run_id: str) -> str:
    """🚩 Register the skops artifact from this run as a new version of
    REGISTERED_MODEL_NAME, and return the new version number."""
    client = MlflowClient()
    try:
        client.create_registered_model(REGISTERED_MODEL_NAME)
    except mlflow.exceptions.MlflowException:  # type: ignore
        pass  # already exists

    source = f"runs:/{run_id}/{MODEL_FILENAME}"
    model_version = client.create_model_version(
        name=REGISTERED_MODEL_NAME, source=source, run_id=run_id
    )
    return model_version.version


def continuous_training():
    with open("params.yaml", "r") as f:
        config = yaml.safe_load(f)

    try:
        model = sio.load(MODEL_PATH, trusted=TRUSTED_TYPES)
        print("Loaded existing model from", MODEL_PATH)
    except FileNotFoundError:
        print("No existing model found. Run train.py first.")
        return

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

    with mlflow.start_run() as run:
        baseline = evaluate(model, X_test, y_test)
        for k, v in baseline.items():
            mlflow.log_metric(f"baseline_{k}", v)
        print(f"Baseline test metrics: {baseline}")

        # 🚩 Work on a COPY from here on. If the gate rejects this run, the
        # original `model` (currently in production) is untouched and we
        # never saved or registered anything derived from the new batches.
        candidate_model = copy.deepcopy(model)

        total_new_samples = 0
        batch_files_this_run = []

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

            shuffle_idx = (
                pd.Series(range(len(X_mixed))).sample(frac=1, random_state=42).values
            )
            X_mixed = X_mixed.iloc[shuffle_idx]  # type: ignore
            y_mixed = y_mixed.iloc[shuffle_idx]  # type: ignore

            X_scaled = candidate_model.named_steps["scaler"].transform(X_mixed)
            candidate_model.named_steps["clf"].partial_fit(
                X_scaled, y_mixed, classes=[False, True]
            )
            total_new_samples += len(X_new)
            batch_files_this_run.append(batch_file)

            batch_metrics = evaluate(candidate_model, X_test, y_test)
            for k, v in batch_metrics.items():
                mlflow.log_metric(f"batch_{batch_idx}_{k}", v)
            print(f"  After batch {batch_idx}: {batch_metrics}")

        final_metrics = evaluate(candidate_model, X_test, y_test)
        for k, v in final_metrics.items():
            mlflow.log_metric(f"final_{k}", v)
        mlflow.log_metric("total_new_samples", total_new_samples)

        print("\nRunning RONI-style quality gate against the golden test set...")
        accepted, gate_report = roni_gate(
            model, candidate_model, X_test, y_test, MAX_ACCEPTABLE_AUC_DROP
        )
        mlflow.log_metric("gate_golden_auc_drop", gate_report["golden_auc_drop"])
        mlflow.log_param("gate_accepted", accepted)
        print(
            f"golden-set AUC drop: {gate_report['golden_auc_drop']:.4f} "
            f"(tolerance: {gate_report['threshold']})"
        )

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        metrics_data = {
            "timestamp": datetime.now().isoformat(),
            "new_samples_processed": total_new_samples,
            "model_path": MODEL_PATH,
            "baseline": baseline,
            "final": final_metrics,
            "gate": gate_report,
            "accepted": accepted,
        }
        os.makedirs("metrics", exist_ok=True)
        with open(f"metrics/continuous_metrics_{timestamp}.json", "w") as f:
            json.dump(metrics_data, f, indent=2)

        if not accepted:
            # Neutralize + restore: quarantine the batches instead of
            # processed_batches, discard the candidate model, do NOT touch
            # MODEL_PATH or the MLflow registry. 'prod' keeps serving
            # whatever it was already serving -- no manual rollback needed.
            os.makedirs("data/quarantined_batches", exist_ok=True)
            for batch_file in batch_files_this_run:
                os.rename(
                    batch_file,
                    os.path.join(
                        "data/quarantined_batches", os.path.basename(batch_file)
                    ),
                )
            print(
                f"\n🚫 REJECTED: candidate model regressed golden-set AUC by "
                f"{gate_report['golden_auc_drop']:.4f} (tolerance "
                f"{MAX_ACCEPTABLE_AUC_DROP}). {len(batch_files_this_run)} batch "
                f"file(s) moved to data/quarantined_batches/ for review.\n"
                f"'{REGISTERED_MODEL_NAME}' is unchanged. Deploy blocked."
            )
            sys.exit(1)

        # Accepted: this is now the real update path, same as before.
        os.makedirs("data/processed_batches", exist_ok=True)
        for batch_file in batch_files_this_run:
            os.rename(
                batch_file,
                os.path.join("data/processed_batches", os.path.basename(batch_file)),
            )

        sio.dump(candidate_model, MODEL_PATH)
        print(f"Model updated and saved to {MODEL_PATH}")
        mlflow.log_artifact(MODEL_PATH)

        version = register_model_version(run.info.run_id)
        print(
            f"✅ ACCEPTED and registered as '{REGISTERED_MODEL_NAME}' version "
            f"{version}.\nOpen the MLflow UI, go to Models > "
            f"{REGISTERED_MODEL_NAME} > version {version}, and add the alias "
            f"'prod' to serve the updated model."
        )
        print(
            f"Continuous training completed. Processed {total_new_samples} new samples"
        )
        print(f"Final test metrics: {final_metrics}")


if __name__ == "__main__":
    continuous_training()
