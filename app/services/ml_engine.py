
import os
import threading
import numpy as np
import pandas as pd
import joblib
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LogisticRegression

_lock = threading.RLock()
_state = {"reg": None, "clf": None, "trained_rows": 0}

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
MODEL_DIR = os.path.join(BASE_DIR, "instance")
DATASET_PATH = os.path.join(BASE_DIR, "data", "deployment_training_data.csv")
REG_MODEL_PATH = os.path.join(MODEL_DIR, "startup_time_model.joblib")
CLF_MODEL_PATH = os.path.join(MODEL_DIR, "success_model.joblib")
META_PATH = os.path.join(MODEL_DIR, "model_meta.joblib")


def _generate_dataset(n=800, seed=42):
    """Generates the base training dataset (used to create the CSV, and as a
    fallback if the CSV file is ever missing/deleted)."""
    rng = np.random.default_rng(seed)
    size_kb = rng.gamma(shape=2.0, scale=800, size=n)          # skewed toward small projects
    file_count = rng.poisson(lam=14, size=n) + 3
    dependency_count = rng.poisson(lam=9, size=n) + 1

    noise = rng.normal(0, 0.6, size=n)
    startup_time = (
        1.2
        + size_kb / 4000
        + dependency_count * 0.35
        + file_count * 0.03
        + noise
    ).clip(min=0.8)

    fail_logit = (
        -3.0
        + dependency_count * 0.09
        + (size_kb > 4500).astype(float) * 1.1
        + rng.normal(0, 0.5, size=n)
    )
    fail_prob = 1 / (1 + np.exp(-fail_logit))
    success = (rng.random(n) > fail_prob).astype(int)

    return pd.DataFrame({
        "project_size_kb": size_kb.round(2),
        "file_count": file_count,
        "dependency_count": dependency_count,
        "startup_time": startup_time.round(2),
        "success": success,
    })


def _load_base_dataset():
    """Loads the CSV training dataset from disk, regenerating it if missing."""
    if not os.path.exists(DATASET_PATH):
        os.makedirs(os.path.dirname(DATASET_PATH), exist_ok=True)
        df = _generate_dataset()
        df.to_csv(DATASET_PATH, index=False)
        return df
    return pd.read_csv(DATASET_PATH)


def _load_history_dataframe():
    """Pull real recorded deployments out of the ml_data table, if any exist."""
    from app.models import MLData  # local import avoids circular import at module load

    rows = MLData.query.all()
    if not rows:
        return pd.DataFrame({
            "project_size_kb": pd.Series(dtype="float64"),
            "file_count": pd.Series(dtype="int64"),
            "dependency_count": pd.Series(dtype="int64"),
            "startup_time": pd.Series(dtype="float64"),
            "success": pd.Series(dtype="int64"),
        })

    return pd.DataFrame([{
        "project_size_kb": r.project_size_kb or 0,
        "file_count": r.file_count or 0,
        "dependency_count": r.dependency_count or 0,
        "startup_time": r.startup_time or 1.0,
        "success": int(bool(r.success)),
    } for r in rows])


def train(app=None, save=True):
    """(Re)train the regressor + classifier on the CSV dataset blended with real history.
    Saves both models to disk with joblib unless save=False."""
    with _lock:
        base = _load_base_dataset()

        if app is not None:
            with app.app_context():
                history = _load_history_dataframe()
        else:
            history = _load_history_dataframe()

        data = pd.concat([base, history], ignore_index=True)
        data["success"] = data["success"].astype(int)
        X = data[["project_size_kb", "file_count", "dependency_count"]].values
        y_reg = data["startup_time"].values
        y_clf = data["success"].values

        reg = RandomForestRegressor(n_estimators=120, max_depth=8, random_state=7)
        reg.fit(X, y_reg)

        clf = LogisticRegression(max_iter=1000)
        clf.fit(X, y_clf)

        _state["reg"] = reg
        _state["clf"] = clf
        _state["trained_rows"] = len(data)

        if save:
            os.makedirs(MODEL_DIR, exist_ok=True)
            joblib.dump(reg, REG_MODEL_PATH)
            joblib.dump(clf, CLF_MODEL_PATH)
            joblib.dump({"trained_rows": len(data)}, META_PATH)

        return len(data)


def _load_saved_models():
    """Loads previously joblib-saved models from disk, if present. Returns True on success."""
    if not (os.path.exists(REG_MODEL_PATH) and os.path.exists(CLF_MODEL_PATH)):
        return False
    try:
        _state["reg"] = joblib.load(REG_MODEL_PATH)
        _state["clf"] = joblib.load(CLF_MODEL_PATH)
        meta = joblib.load(META_PATH) if os.path.exists(META_PATH) else {}
        _state["trained_rows"] = meta.get("trained_rows", 0)
        return True
    except Exception:
        # Corrupted/incompatible .joblib file (e.g. after a scikit-learn
        # version change) -- fall back to a fresh train instead of crashing.
        return False


def _ensure_trained(app=None):
    if _state["reg"] is not None and _state["clf"] is not None:
        return
    with _lock:
        already_loaded = _state["reg"] is not None and _state["clf"] is not None
    if already_loaded:
        return
    if not _load_saved_models():
        train(app)


def load_or_train(app=None):
    """
    Called once at app startup. Loads the saved .joblib models if they exist
    (fast, no retraining), otherwise trains fresh and saves them. This is the
    function app/__init__.py calls -- use train() directly when you actually
    want to retrain and overwrite the saved models.
    """
    if _load_saved_models():
        return _state["trained_rows"]
    return train(app)


def predict(project_size_kb: float, file_count: int, dependency_count: int, app=None):
    """
    Returns a dict: {startup_time_seconds, success_probability, trained_on_rows}
    """
    _ensure_trained(app)
    X = np.array([[project_size_kb, file_count, dependency_count]])

    with _lock:
        startup = float(_state["reg"].predict(X)[0])
        prob = float(_state["clf"].predict_proba(X)[0][1])

    return {
        "startup_time_seconds": round(max(startup, 0.5), 2),
        "success_probability": round(min(max(prob, 0.0), 0.999), 3),
        "trained_on_rows": _state["trained_rows"],
    }


from app import create_app

if __name__ == "__main__":
    app = create_app()

    with app.app_context():
        rows = train(app=app, save=True)

    print(f"Trained on {rows} rows.")
    print(f"Saved: {REG_MODEL_PATH}")
    print(f"Saved: {CLF_MODEL_PATH}")