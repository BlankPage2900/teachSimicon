"""Engineering entry points for existing band-gap models."""

import hashlib
import pickle
import re

from blankpage_shared.bandgap import compare_bandgap_models, predict_bandgap_varshni, varshin_df
from blankpage_shared.material_data import BANDGAP_FEATURES, load_material_training_data


def available_materials() -> list[str]:
    return sorted(varshin_df["formula"].dropna().unique())


def available_valleys(formula: str) -> list[str]:
    return sorted(varshin_df.loc[varshin_df["formula"] == formula, "Valley"].dropna().unique())


def evaluate_bandgap_models(frame, features) -> dict:
    """Evaluate the existing model comparison on the supplied data and features."""
    return compare_bandgap_models(frame, features)


def predict_dataset(user_id: str, project_id: str, model_run_id: str, dataset_id: str, *,
                    expected_hash: str | None = None) -> dict:
    """Apply an approved model run to a dataset owned by the same project."""
    import numpy as np
    import pandas as pd

    from engineering_data import get_dataset, load_dataset
    from engineering_models import get_model_run_history
    from engineering_permissions import PermissionDenied, get_permissions
    from engineering_storage import project_storage_path

    if get_permissions(user_id)["operations"].get("predict_dataset") == "Prohibited":
        raise PermissionDenied("This Engineer has prohibited dataset prediction.")
    if not re.fullmatch(r"model_run_[0-9a-f]{24}", model_run_id):
        raise ValueError("Select a saved model run.")
    runs = get_model_run_history(user_id, project_id=project_id, run_id=model_run_id)
    if not runs or not (digest := runs[0]["configuration"].get("artifact_sha256")):
        raise ValueError("Select a fitted model from this project. Older runs may require retraining.")
    record = get_dataset(user_id, dataset_id)
    if record["project_id"] != project_id:
        raise PermissionDenied("The prediction dataset must belong to this project.")
    frame = load_dataset(user_id, dataset_id, expected_hash=expected_hash).replace([np.inf, -np.inf], np.nan)
    if len(frame) > 1000:
        raise ValueError("Prediction is limited to 1,000 input rows per run.")
    model_path = project_storage_path(user_id, project_id) / f"{model_run_id}.pkl"
    artifact = model_path.read_bytes()
    if hashlib.sha256(artifact).hexdigest() != digest:
        raise ValueError("The server-generated model artifact failed its integrity check.")
    # Only deserialize server-generated models verified against the run record.
    pipeline = pickle.loads(artifact)
    features = list(pipeline.feature_names_in_)
    missing = [field for field in features if field not in frame]
    if missing:
        raise ValueError(f"Missing model features: {', '.join(missing)}.")
    frame = frame.loc[:, features].copy()
    for kind, _, columns in pipeline.named_steps["features"].transformers_:
        if kind == "numeric":
            for column in columns:
                frame[column] = pd.to_numeric(frame[column], errors="raise")
        elif kind == "categorical":
            for column in columns:
                frame[column] = frame[column].map(lambda value: str(value) if pd.notna(value) else None)
    return {
        "model_run_id": model_run_id, "dataset_id": dataset_id,
        "predictions": pipeline.predict(frame).tolist(),
        "validation_metrics": runs[0]["result"]["metrics"],
        "target": runs[0]["configuration"]["target_column"],
    }
