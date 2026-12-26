import numpy as np
from sklearn.linear_model import SGDClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import accuracy_score, roc_auc_score
from art.estimators.classification import SklearnClassifier
from art.utils import performance_diff

RNG = np.random.default_rng(42)
FEATURE_COLS = [
    "amount",
    "hour",
    "day_of_week",
    "merchant_category",
    "previous_amount",
    "time_since_last",
]

# RONI-style gate: how much ROC-AUC loss on the golden set we tolerate before refusing to promote a candidate model.
# We gate on AUC, not accuracy. Fraud data is imbalanced, so a model that silently stops catching fraud barely
# moves accuracy at all while AUC collapses toward 0.5.
MAX_ACCEPTABLE_AUC_DROP = 0.05


def make_transactions(n, fraud_rate=0.1, seed=0):
    rng = np.random.default_rng(seed)
    amount = rng.exponential(80, n)
    hour = rng.integers(0, 24, n)
    dow = rng.integers(0, 7, n)
    cat = rng.integers(0, 5, n)
    prev = rng.exponential(80, n)
    tsl = rng.exponential(500, n)
    X = np.column_stack([amount, hour, dow, cat, prev, tsl])
    is_fraud = ((amount > 150) & (hour < 5)).astype(int)
    flip = rng.random(n) < 0.03
    is_fraud = np.where(flip, 1 - is_fraud, is_fraud)
    return X, is_fraud


def to_onehot(y):
    out = np.zeros((len(y), 2))
    out[np.arange(len(y)), y] = 1
    return out


def fit_pipeline(X, y, scaler=None):
    if scaler is None:
        scaler = StandardScaler().fit(X)
    clf = SGDClassifier(loss="log_loss", random_state=0)
    clf.fit(scaler.transform(X), y)
    return scaler, clf


def partial_fit_pipeline(scaler, clf, X_new, y_new):
    """Mirrors continuous_train.py's real update step exactly: scaler is
    NOT refit (matches your real pipeline), classifier gets partial_fit."""
    import copy

    new_clf = copy.deepcopy(clf)
    new_clf.partial_fit(scaler.transform(X_new), y_new, classes=[0, 1])
    return new_clf


def evaluate(scaler, clf, X, y):
    y_pred = clf.predict(scaler.transform(X))
    y_proba = clf.predict_proba(scaler.transform(X))[:, 1]
    return {
        "accuracy": accuracy_score(y, y_pred),
        "roc_auc": roc_auc_score(y, y_proba),
    }


def roni_gate(
    scaler, current_clf, candidate_clf, X_golden, y_golden
) -> tuple[bool, dict]:
    """The defense. Wraps both models as ART classifiers purely so we can
    use ART's own performance_diff utility -- the exact comparison
    RONIDefense does internally, here run once per candidate BATCH rather
    than once per individual sample (which is what makes RONI practical at
    real batch sizes instead of prohibitively slow).

    Returns (accept, report).
    """
    art_current = SklearnClassifier(model=current_clf)
    art_candidate = SklearnClassifier(model=candidate_clf)

    X_golden_s = scaler.transform(X_golden)
    y_golden_oh = to_onehot(y_golden)

    def auc_from_probs(y_true_oh, y_pred_prob):
        y_true = np.argmax(y_true_oh, axis=1)
        return roc_auc_score(y_true, y_pred_prob[:, 1])

    auc_drop = performance_diff(
        art_current,
        art_candidate,
        X_golden_s,
        y_golden_oh,
        perf_function=auc_from_probs,
    )

    current_metrics = evaluate(scaler, current_clf, X_golden, y_golden)
    candidate_metrics = evaluate(scaler, candidate_clf, X_golden, y_golden)

    report = {
        "golden_auc_drop": auc_drop,
        "current_model": current_metrics,
        "candidate_model": candidate_metrics,
        "threshold": MAX_ACCEPTABLE_AUC_DROP,
    }
    accept = auc_drop <= MAX_ACCEPTABLE_AUC_DROP
    return accept, report


def main():
    X_golden, y_golden = make_transactions(500, seed=1)

    print("=== Step 1: train the clean baseline ('prod', safe state) ===")
    X_train, y_train = make_transactions(1000, seed=2)
    scaler, prod_clf = fit_pipeline(X_train, y_train)
    print(evaluate(scaler, prod_clf, X_golden, y_golden))

    print("\n=== Step 2: attacker poisons a continuous-training batch ===")
    X_batch, y_batch_true = make_transactions(300, seed=3)
    y_batch_poisoned = y_batch_true.copy()
    fraud_idx = np.where(y_batch_true == 1)[0]
    y_batch_poisoned[fraud_idx] = 0  # flip every fraud label to "not fraud"
    print(
        f"Poisoned {len(fraud_idx)} of {len(y_batch_true)} rows "
        f"(all real fraud, relabeled as legitimate)."
    )

    candidate_clf = partial_fit_pipeline(scaler, prod_clf, X_batch, y_batch_poisoned)
    print("Candidate model (if deployed blindly, like today's continuous_train.py):")
    print(evaluate(scaler, candidate_clf, X_golden, y_golden))

    print("\n=== Step 3: RONI-style gate detects and analyzes the impact ===")
    accept, report = roni_gate(scaler, prod_clf, candidate_clf, X_golden, y_golden)
    print(
        f"golden-set AUC drop: {report['golden_auc_drop']:.4f} "
        f"(tolerance: {report['threshold']})"
    )
    print(f"current ('prod') metrics on golden set:   {report['current_model']}")
    print(f"candidate metrics on golden set:          {report['candidate_model']}")

    print("\n=== Step 4: neutralize + restore ===")
    if accept:
        print("ACCEPTED: candidate promoted to 'prod'.")
        prod_clf = candidate_clf
    else:
        print("REJECTED: batch quarantined, candidate model discarded.")
        print(
            "'prod' keeps serving the last known-good model -- no manual "
            "rollback needed, the system never left a safe state."
        )

    print("\nFinal 'prod' model metrics on golden set (should be unchanged):")
    print(evaluate(scaler, prod_clf, X_golden, y_golden))


if __name__ == "__main__":
    main()
