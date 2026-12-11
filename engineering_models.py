"""Engineering Mode model-run review and confirmation flow.

The model is imported only after the user has confirmed the displayed run
summary. This keeps dataset loading and model execution behind two separate
user actions.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import logging
import pickle
import secrets
from datetime import datetime, timedelta, timezone
import streamlit as st

from engineer_task_control import read_control, start_training_worker
from engineering_data import get_dataset, load_dataset
from engineering_executor import record_operation
from engineering_history import (
    add_history_record,
    confirm_task_cancellation,
    create_task,
    decide_task_approval,
    finish_task,
    get_task,
    interrupt_task,
    list_history,
    request_task_cancellation,
    start_task,
    withdraw_task_cancellation_request,
)
from engineering_permissions import PermissionDenied, get_permissions
from engineering_projects import get_project, save_workspace_view
from engineering_storage import project_storage_path
from engineering_store import connect


# This describes the shared band-gap model comparison.
# Keep this summary in sync if that function's dataset or parameters change.
MODEL_RUN_SUMMARY = {
    "dataset": (
        "Matminer boltztrap_mp electronic features merged with "
        "expt_gap_kingsbury experimental band gaps by material formula"
    ),
    "model": (
        "Model comparison: Random Forest, HistGradientBoosting, "
        "MLP Neural Network, and a mean baseline"
    ),
    "parameters": {
        "target": "expt_gap",
        "features": "pf_n, pf_p, s_n, s_p, m_n, m_p, volume, a, b, c, num_atoms",
        "validation_split": "70% train / 30% validation",
        "split_random_state": 0,
        "random_forest": {"n_estimators": 1000, "random_state": 4, "n_jobs": -1},
        "hist_gradient_boosting": {"max_iter": 200, "random_state": 4},
        "mlp": {
            "hidden_layer_sizes": [128, 64],
            "max_iter": 1000,
            "early_stopping": True,
            "random_state": 4,
        },
        "missing_values": "median imputation",
        "metric": "mean absolute error (eV)",
    },
    "task": "Compare validation error when predicting experimental semiconductor band gaps.",
}


def _existing_model_data_fingerprint() -> dict:
    """Fingerprint the exact cached Matminer rows used by the existing predictor."""
    from blankpage_shared.material_data import BANDGAP_FEATURES, load_material_training_data

    selected = load_material_training_data().dropna(subset=["expt_gap"])[BANDGAP_FEATURES + ["expt_gap"]]
    fingerprint = hashlib.sha256(selected.to_csv(index=True).encode("utf-8")).hexdigest()
    return {
        "sha256": fingerprint,
        "rows": int(len(selected)),
        "features": list(BANDGAP_FEATURES),
    }


def _render_result(result: dict) -> None:
    st.subheader("Model run results")
    st.write(f"Rows used: {result['rows_used']}")
    st.write(f"Best model: {result['best_model']}")
    st.dataframe(
        [
            {"Model": name, "Mean absolute error (eV)": score}
            for name, score in result["results"].items()
        ],
        width="stretch",
        hide_index=True,
    )


def _train_bandgap_models(user_id: str, project_id: str, review: dict) -> None:
    """Run confirmed training independently of the Streamlit session."""
    task_id = review["task_id"]
    try:
        if _existing_model_data_fingerprint() != review["dataset_version"]:
            interrupt_task(task_id, "Model", "The dataset changed after review.")
            return
        from engineer_predictor import evaluate_bandgap_models
        from blankpage_shared.material_data import BANDGAP_FEATURES, load_material_training_data

        prediction = evaluate_bandgap_models(load_material_training_data(), BANDGAP_FEATURES)
        summary = {
            "rows_used": int(prediction["rows_used"]),
            "best_model": prediction["best_model"],
            "results": {name: float(score) for name, score in prediction["results"].items()},
        }
        add_history_record(
            user_id, project_id, "Model", "working", "predict_bandgap_ml",
            task_id=task_id, execution_status="Completed",
            dataset_ref=review["dataset_version"]["sha256"], model_ref=review["model"],
            details={"rows": review["dataset_version"]["rows"],
                     "parameters": review["parameters"], "task": review["task"]},
        )
        finish_task(task_id, user_id, success=True, details={"evaluation": summary})
    except Exception as error:
        try:
            finish_task(task_id, user_id, success=False, details={"error_type": type(error).__name__})
        except Exception:
            logging.getLogger(__name__).exception("Could not finish band-gap model task %s", task_id)
        else:
            _record_bandgap_operation(user_id, task_id, "failed", {"error_type": type(error).__name__})
    else:
        _record_bandgap_operation(
            user_id, task_id, "completed",
            {
                "dataset_sha256": review["dataset_version"]["sha256"],
                "rows": review["dataset_version"]["rows"],
                "models": review["model"],
                "metrics": "mean absolute error (eV)",
            },
        )


def _record_bandgap_operation(user_id: str, task_id: str, status: str, details: dict) -> None:
    try:
        record_operation(user_id, "predict_bandgap_ml", status, details)
    except Exception:
        logging.getLogger(__name__).exception("Could not log band-gap model task %s", task_id)


@st.fragment(run_every=2)
def _render_running_model(user_id: str, task_id: str) -> None:
    read_control(user_id, task_id)
    if get_task(task_id, user_id)["status"] not in {"Pending", "Running"}:
        st.rerun()
    st.info("Band-gap model training is in progress.")


def render_model_run(user_id: str, project_id: str) -> None:
    """Restore the model review and show the task's current persisted status."""
    suffix = hashlib.sha256(f"{user_id}\0{project_id}".encode("utf-8")).hexdigest()[:12]
    st.subheader("Band-gap model run")
    view = json.loads(get_project(user_id, project_id)["workspace_view_json"])
    review = view.get("model_review")

    if not review:
        st.markdown("#### Step 1 of 2 ? Review your request")
        st.write(f"**Task:** {MODEL_RUN_SUMMARY['task']}")
        st.write(f"**Dataset:** {MODEL_RUN_SUMMARY['dataset']}")
        st.write(f"**Models:** {MODEL_RUN_SUMMARY['model']}")
        if st.button("Confirm request and review parameters", type="primary",
                     key=f"engineering_model_first_confirmation_{suffix}"):
            try:
                if get_permissions(user_id)["operations"].get("train_model") == "Prohibited":
                    raise PermissionDenied("This Engineer has prohibited model training.")
                with st.spinner("Checking the selected dataset version..."):
                    data_version = _existing_model_data_fingerprint()
                task = create_task(user_id, project_id, "Model", "Compare semiconductor band-gap models",
                                   required_approval="engineer")
                view["model_review"] = {
                    **MODEL_RUN_SUMMARY, "dataset_version": data_version, "task_id": task["task_id"],
                }
                save_workspace_view(user_id, project_id, view)
            except Exception as error:
                st.error(f"Could not prepare the model request: {type(error).__name__}: {error}")
            else:
                st.rerun()
        return

    task_id = review["task_id"]
    read_control(user_id, task_id)
    task = get_task(task_id, user_id)
    status = task["status"]
    if status in {"Pending", "Running"}:
        _render_running_model(user_id, task_id)
        return

    if status != "Awaiting Approval":
        outcome = next(
            (record["details"] for record in list_history(
                user_id, project_id=project_id, task_id=task_id, history_type="task",
            ) if record["action"] in {"task_completed", "task_failed"}),
            {},
        )
        if status == "Completed":
            summary = outcome.get("evaluation")
            if summary:
                _render_result(summary)
            else:
                st.success("Model training completed.")
        elif status == "Failed":
            error_type = outcome.get("error_type")
            st.error(f"Model training failed ({error_type})." if error_type else "Model training failed.")
        else:
            st.warning(task.get("interruption_reason") or status)
        if st.button("Start another run", key=f"engineering_model_new_run_{suffix}"):
            view.pop("model_review")
            save_workspace_view(user_id, project_id, view)
            st.rerun()
        return

    st.markdown("#### Step 2 of 2 ? Confirm & Run")
    st.warning("The model run will load the listed datasets and train the listed models.")
    st.write(f"**Dataset:** {review['dataset']}")
    st.write(f"**Dataset rows:** {review['dataset_version']['rows']}")
    st.write(f"**Dataset SHA-256:** `{review['dataset_version']['sha256']}`")
    st.write(f"**Model:** {review['model']}")
    st.write(f"**Task:** {review['task']}")
    st.write("**Parameters:**")
    st.json(review["parameters"])

    if task["cancellation_requested_at"]:
        st.warning("Are you sure you want to cancel this task? This action cannot be undone.")
        back, confirm = st.columns(2)
        if back.button("Go Back", key=f"engineering_model_cancel_back_{suffix}"):
            withdraw_task_cancellation_request(task_id, user_id)
            st.rerun()
        if confirm.button("Confirm Cancellation", key=f"engineering_model_cancel_confirm_{suffix}",
                          type="primary"):
            confirm_task_cancellation(task_id, user_id, confirmed=True)
            view.pop("model_review")
            save_workspace_view(user_id, project_id, view)
            st.rerun()
        return

    run, cancel = st.columns(2)
    if cancel.button("Cancel", key=f"engineering_model_cancel_run_{suffix}"):
        request_task_cancellation(task_id, user_id)
        st.rerun()
    if run.button("Confirm & Run", type="primary", key=f"engineering_model_confirm_and_run_{suffix}"):
        if get_permissions(user_id)["operations"].get("train_model") == "Prohibited":
            st.error("This Engineer has prohibited model training.")
            return
        expected = json.loads(json.dumps(MODEL_RUN_SUMMARY))
        if any(review.get(key) != value for key, value in expected.items()):
            interrupt_task(task_id, "Model", "The model configuration changed after review.")
            st.rerun()
        try:
            decide_task_approval(task_id, user_id, approve=True,
                                 reason="Engineer confirmed the reviewed model run.")
            start_task(task_id, user_id)
        except (PermissionError, ValueError) as error:
            st.error(str(error))
            return
        try:
            start_training_worker(user_id, task_id, _train_bandgap_models, user_id, project_id, review)
        except Exception as error:
            finish_task(task_id, user_id, success=False, details={"error_type": type(error).__name__})
        st.rerun()


MODEL_LABELS = {
    "random_forest": "Random Forest",
    "hist_gradient_boosting": "HistGradientBoosting",
    "mlp": "MLP Neural Network",
    "xgboost": "XGBoost",
}
MODEL_CONFIRMATION_MINUTES = 30
MAX_TRAIN_ROWS = 100_000
MAX_ENCODED_FEATURE_CELLS = 10_000_000


def available_models() -> list[dict]:
    """Return only models whose required packages are installed."""
    items = [
        {"id": "random_forest", "label": MODEL_LABELS["random_forest"], "tasks": ["regression", "classification"]},
        {"id": "hist_gradient_boosting", "label": MODEL_LABELS["hist_gradient_boosting"], "tasks": ["regression", "classification"]},
        {"id": "mlp", "label": MODEL_LABELS["mlp"], "tasks": ["regression", "classification"]},
    ]
    if importlib.util.find_spec("xgboost") is not None:
        items.append({"id": "xgboost", "label": MODEL_LABELS["xgboost"], "tasks": ["regression", "classification"]})
    return items


def inspect_model_dataset(user_id: str, dataset_id: str, target_column: str) -> dict:
    """Describe model suitability and data quality for an owned dataset."""
    frame = load_dataset(user_id, dataset_id)
    if target_column not in frame.columns:
        raise ValueError(f"Target column {target_column!r} does not exist.")
    target = frame[target_column]
    class_counts = target.value_counts(dropna=True)
    class_imbalance_ratio = (
        float(class_counts.max() / class_counts.min())
        if len(class_counts) > 1 and int(class_counts.min()) > 0
        else None
    )
    return {
        "dataset_id": dataset_id,
        "rows": int(len(frame)),
        "features": int(max(0, len(frame.columns) - 1)),
        "target": target_column,
        "target_dtype": str(target.dtype),
        "target_missing": int(target.isna().sum()),
        "target_unique": int(target.nunique(dropna=True)),
        "target_numeric": bool(__import__("pandas").api.types.is_numeric_dtype(target)),
        "target_class_counts": {str(key): int(value) for key, value in class_counts.items()},
        "class_imbalance_ratio": class_imbalance_ratio,
        "missing_fraction": float(frame.drop(columns=[target_column]).isna().mean().mean()) if len(frame.columns) > 1 else 0.0,
        "categorical_features": [str(c) for c in frame.drop(columns=[target_column]).select_dtypes(exclude="number").columns],
        "numeric_features": [str(c) for c in frame.drop(columns=[target_column]).select_dtypes(include="number").columns],
    }


def recommend_models(
    user_id: str,
    dataset_id: str,
    target_column: str,
    *,
    task: str,
    engineering_objective: str,
) -> dict:
    """Recommend available models using task, data quality and data size."""
    if task not in {"regression", "classification"}:
        raise ValueError("task must be regression or classification.")
    if not engineering_objective or not engineering_objective.strip():
        raise ValueError("Describe the engineering objective for the recommendation.")
    profile = inspect_model_dataset(user_id, dataset_id, target_column)
    if task == "regression" and not profile["target_numeric"]:
        raise ValueError("Regression requires a numeric target column.")
    if task == "classification" and profile["target_unique"] < 2:
        raise ValueError("Classification needs at least two target classes.")

    candidates = available_models()
    if profile["rows"] < 50:
        recommended = "random_forest"
        reason = "The dataset is small, so a tree ensemble is a practical first baseline."
    elif profile["missing_fraction"] > 0.25:
        recommended = "random_forest"
        reason = "The features contain substantial missing data; imputation and a tree ensemble are a sturdy starting point."
    elif profile["rows"] >= 1000 and len(profile["numeric_features"]) > 0:
        recommended = "hist_gradient_boosting"
        reason = "The dataset has enough rows for a gradient-boosted tree baseline."
    else:
        recommended = "random_forest"
        reason = "A tree ensemble offers a useful nonlinear baseline for mixed engineering features."

    objective = engineering_objective.strip()
    if any(word in objective.casefold() for word in ("interpret", "explain", "audit")):
        reason += " For an interpretable review, inspect feature importances and compare with a simpler baseline; this model is not a causal explanation."
    elif any(word in objective.casefold() for word in ("screen", "ranking", "priorit")):
        reason += " Use predictions for screening only and independently validate the shortlisted materials or processes."
    else:
        reason += " The engineering objective is included in this recommendation; compare validation metrics and domain constraints before relying on predictions."

    if recommended not in {model["id"] for model in candidates}:
        recommended = candidates[0]["id"]
    warnings = []
    if profile["rows"] < 100:
        warnings.append("Small datasets can produce unstable validation results.")
    if task == "classification" and profile["target_unique"] > 30:
        warnings.append("Many target classes can make class-level validation sparse; check class counts before relying on the score.")
    if task == "classification" and (profile["class_imbalance_ratio"] or 0) > 10:
        warnings.append("The target classes are strongly imbalanced; balanced accuracy and macro F1 are more informative than accuracy alone.")
    if profile["missing_fraction"] > 0.1:
        warnings.append("Missing feature values require imputation and may affect reliability.")
    if profile["target_missing"]:
        warnings.append("Rows with missing target values will be excluded.")
    warnings.append("Random train/validation scores do not replace physical experiments or domain-specific validation.")
    return {
        "recommended_model": recommended,
        "label": MODEL_LABELS[recommended],
        "task": task,
        "objective": objective,
        "reason": reason,
        "data_profile": profile,
        "available_models": candidates,
        "limitations": warnings,
    }


MODEL_INTEGER_LIMITS = {
    "n_estimators": (10, 500),
    "max_iter": (20, 500),
    "max_depth": (1, 20),
    "n_jobs": (1, 1),
}
MODEL_LEARNING_RATE_LIMITS = (0.001, 0.5)


def model_parameter_defaults(model_id: str) -> dict:
    defaults = {
        "random_forest": {"n_estimators": 200, "max_depth": None, "random_state": 42, "n_jobs": 1},
        "hist_gradient_boosting": {"max_iter": 150, "learning_rate": 0.1, "random_state": 42},
        "mlp": {"hidden_layer_sizes": [64, 32], "max_iter": 500, "random_state": 42, "early_stopping": True},
        "xgboost": {"n_estimators": 200, "max_depth": 4, "learning_rate": 0.1, "random_state": 42, "n_jobs": 1},
    }
    if model_id not in defaults or model_id not in {item["id"] for item in available_models()}:
        raise ValueError(f"Model {model_id!r} is not available in this environment.")
    return defaults[model_id]


def _validated_parameters(model_id: str, parameters: dict | None) -> dict:
    result = model_parameter_defaults(model_id)
    supplied = parameters or {}
    unknown = set(supplied) - set(result)
    if unknown:
        raise ValueError(f"Unsupported model parameters: {sorted(unknown)}")
    result.update(supplied)
    for key, (low, high) in MODEL_INTEGER_LIMITS.items():
        if key in result and result[key] is not None:
            if not isinstance(result[key], int) or not low <= result[key] <= high:
                raise ValueError(f"{key} must be an integer from {low} to {high}.")
    if "learning_rate" in result:
        value = float(result["learning_rate"])
        low, high = MODEL_LEARNING_RATE_LIMITS
        if not low <= value <= high:
            raise ValueError("learning_rate must be between 0.001 and 0.5.")
        result["learning_rate"] = value
    if "random_state" in result and (
        not isinstance(result["random_state"], int)
        or not 0 <= result["random_state"] <= 2**32 - 1
    ):
        raise ValueError("random_state must be a non-negative 32-bit integer.")
    if "early_stopping" in result and not isinstance(result["early_stopping"], bool):
        raise ValueError("early_stopping must be true or false.")
    if "max_depth" in result and result["max_depth"] is not None and (
        not isinstance(result["max_depth"], int) or not 1 <= result["max_depth"] <= 20
    ):
        raise ValueError("max_depth must be None or an integer from 1 to 20.")
    if model_id == "mlp":
        layers = result.get("hidden_layer_sizes", [64, 32])
        if not isinstance(layers, (list, tuple)) or not layers or len(layers) > 4:
            raise ValueError("hidden_layer_sizes must contain one to four layer sizes.")
        if any(not isinstance(size, int) or not 4 <= size <= 256 for size in layers):
            raise ValueError("Each MLP layer size must be between 4 and 256.")
        result["hidden_layer_sizes"] = tuple(layers)
    return result


def _canonical_payload(payload: dict) -> tuple[str, str]:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return canonical, hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def prepare_model_selection(
    user_id: str,
    dataset_id: str,
    target_column: str,
    *,
    task: str,
    engineering_objective: str,
    model_id: str = "recommend",
    parameters: dict | None = None,
    features: list[str] | None = None,
) -> dict:
    """Prepare a model choice; this does not train or load a model."""
    if not user_id:
        raise PermissionError("An authenticated engineer is required.")
    record = get_dataset(user_id, dataset_id)
    profile = inspect_model_dataset(user_id, dataset_id, target_column)
    recommendation = recommend_models(
        user_id, dataset_id, target_column, task=task,
        engineering_objective=engineering_objective,
    )
    selected_model = recommendation["recommended_model"] if model_id == "recommend" else model_id
    if selected_model not in {model["id"] for model in available_models()}:
        raise ValueError("Select a model available in the current environment.")
    if task not in {"regression", "classification"}:
        raise ValueError("task must be regression or classification.")
    selected_parameters = _validated_parameters(selected_model, parameters)
    payload = {
        "dataset_id": dataset_id,
        "dataset_hash": record["content_hash"],
        "model_id": selected_model,
        "parameters": selected_parameters,
        "target_column": target_column,
        "task": task,
        "engineering_objective": engineering_objective.strip(),
        "execution_settings": {
            "validation_split": "80% train / 20% validation",
            "split_random_state": selected_parameters.get("random_state", 42),
            "categorical_encoding": "one-hot",
            "numeric_missing_values": "median imputation",
            "categorical_missing_values": "most-frequent imputation",
            "all_missing_features": "excluded",
            "evaluation_metrics": ["MAE", "RMSE", "R2", "mean-target baseline MAE"] if task == "regression" else ["accuracy", "balanced accuracy", "macro F1", "majority-class baseline accuracy"],
        },
    }
    if features is not None:
        columns = set(load_dataset(user_id, dataset_id).columns) - {target_column}
        if not features or len(set(features)) != len(features) or not set(features) <= columns:
            raise ValueError("Select one or more distinct feature columns from this dataset.")
        payload["features"] = list(features)
    payload_json, payload_hash = _canonical_payload(payload)
    confirmation_id = "model_confirm_" + secrets.token_urlsafe(18)
    now = datetime.now(timezone.utc)
    with connect() as db:
        db.execute(
            """INSERT INTO engineering_model_confirmations
               (confirmation_id, user_id, dataset_id, payload_json, payload_hash,
                state, created_at, expires_at)
               VALUES (?, ?, ?, ?, ?, 'pending_selection', ?, ?)""",
            (
                confirmation_id, user_id, dataset_id, payload_json, payload_hash,
                now.isoformat(), (now + timedelta(minutes=MODEL_CONFIRMATION_MINUTES)).isoformat(),
            ),
        )
    return {
        "confirmation_id": confirmation_id,
        "stage": "selection_pending",
        "recommendation": recommendation,
        "selection": payload,
        "summary": {
            "dataset": record["name"],
            "dataset_id": dataset_id,
            "dataset_hash": record["content_hash"],
            "model": MODEL_LABELS[selected_model],
            "parameters": selected_parameters,
            "target": target_column,
            "task": task,
            "engineering_objective": engineering_objective.strip(),
            "validation_plan": "80% train / 20% validation; deterministic random state set in parameters",
            "execution_settings": payload["execution_settings"],
            "data_profile": profile,
            "limitations": recommendation["limitations"],
        },
    }


def confirm_model_selection(user_id: str, confirmation_id: str) -> dict:
    """Stage one: engineer confirms the selected model and recommendation."""
    permissions = get_permissions(user_id)
    if permissions["operations"].get("train_model", "Approval Required") == "Prohibited":
        raise PermissionDenied("This engineer has prohibited model training.")
    expired_error = None
    payload = None
    with connect() as db:
        row = db.execute(
            "SELECT * FROM engineering_model_confirmations WHERE confirmation_id=? AND user_id=?",
            (confirmation_id, user_id),
        ).fetchone()
        if row is None:
            raise KeyError("Model selection confirmation was not found.")
        if row["state"] != "pending_selection":
            raise ValueError("This selection is no longer waiting for confirmation.")
        if _canonical_payload(json.loads(row["payload_json"]))[1] != row["payload_hash"]:
            raise PermissionDenied("The stored model selection was changed; prepare a new request.")
        if datetime.fromisoformat(row["expires_at"]) <= datetime.now(timezone.utc):
            db.execute(
                "UPDATE engineering_model_confirmations SET state='expired' WHERE confirmation_id=?",
                (confirmation_id,),
            )
            expired_error = "Model selection expired; prepare and review it again."
        else:
            payload = json.loads(row["payload_json"])
    if expired_error:
        raise ValueError(expired_error)
    current_record = get_dataset(user_id, payload["dataset_id"])
    if current_record["content_hash"] != payload["dataset_hash"]:
        with connect() as db:
            db.execute(
                "UPDATE engineering_model_confirmations SET state='expired' WHERE confirmation_id=? AND state='pending_selection'",
                (confirmation_id,),
            )
        raise ValueError("The dataset changed; prepare and confirm the model selection again.")
    with connect() as db:
        updated = db.execute(
            "UPDATE engineering_model_confirmations SET state='selection_confirmed' WHERE confirmation_id=? AND user_id=? AND state='pending_selection'",
            (confirmation_id, user_id),
        )
        if updated.rowcount != 1:
            raise ValueError("This model selection was already confirmed or changed.")
    return {
        "confirmation_id": confirmation_id,
        "stage": "execution_summary",
        "summary": _make_execution_summary(user_id, payload),
    }


def _make_execution_summary(user_id: str, payload: dict) -> dict:
    record = get_dataset(user_id, payload["dataset_id"])
    summary = {
        "dataset": record["name"],
        "dataset_id": payload["dataset_id"],
        "dataset_hash": record["content_hash"],
        "model": MODEL_LABELS[payload["model_id"]],
        "model_id": payload["model_id"],
        "parameters": payload["parameters"],
        "target": payload["target_column"],
        "task": payload["task"],
        "engineering_objective": payload["engineering_objective"],
        "validation_plan": "80% train / 20% validation; seed is included in the model parameters",
        "execution_settings": payload["execution_settings"],
    }
    if "features" in payload:
        summary["features"] = payload["features"]
    return summary


def confirm_and_run_model(
    user_id: str,
    confirmation_id: str,
    *,
    summary: dict,
    confirm_and_run: bool,
) -> dict:
    """Stage two: validate the displayed summary and run only after the button."""
    if confirm_and_run is not True:
        raise PermissionDenied("The explicit Confirm & Run action is required.")
    permissions = get_permissions(user_id)
    if permissions["operations"].get("train_model", "Approval Required") == "Prohibited":
        raise PermissionDenied("This engineer has prohibited model training.")
    expired_error = None
    payload = None
    with connect() as db:
        row = db.execute(
            "SELECT * FROM engineering_model_confirmations WHERE confirmation_id=? AND user_id=?",
            (confirmation_id, user_id),
        ).fetchone()
        if row is None or row["state"] != "selection_confirmed":
            raise PermissionDenied("Confirm the model selection before execution.")
        if _canonical_payload(json.loads(row["payload_json"]))[1] != row["payload_hash"]:
            raise PermissionDenied("The stored model selection was changed; prepare a new request.")
        if datetime.fromisoformat(row["expires_at"]) <= datetime.now(timezone.utc):
            db.execute(
                "UPDATE engineering_model_confirmations SET state='expired' WHERE confirmation_id=?",
                (confirmation_id,),
            )
            expired_error = "The execution confirmation expired; review the request again."
        else:
            payload = json.loads(row["payload_json"])
    if expired_error:
        raise PermissionDenied(expired_error)
    expected = _make_execution_summary(user_id, payload)
    _, displayed_hash = _canonical_payload(summary)
    _, expected_hash = _canonical_payload(expected)
    record = get_dataset(user_id, payload["dataset_id"])
    if displayed_hash != expected_hash or record["content_hash"] != payload["dataset_hash"]:
        with connect() as db:
            db.execute(
                "UPDATE engineering_model_confirmations SET state='expired' WHERE confirmation_id=? AND state='selection_confirmed'",
                (confirmation_id,),
            )
        raise PermissionDenied("Dataset, model, task, or parameters changed; confirm the new run first.")
    with connect() as db:
        # Consume it before training. Replays or double-click reruns are rejected.
        updated = db.execute(
            """UPDATE engineering_model_confirmations SET state='consumed', consumed_at=?
               WHERE confirmation_id=? AND state='selection_confirmed'""",
            (datetime.now(timezone.utc).isoformat(), confirmation_id),
        )
        if updated.rowcount != 1:
            raise PermissionDenied("This model-run confirmation was already used.")

    frame = load_dataset(user_id, payload["dataset_id"])
    result, pipeline = _fit_model(
        frame,
        target_column=payload["target_column"],
        task=payload["task"],
        model_id=payload["model_id"],
        parameters=payload["parameters"],
        features=payload.get("features"),
    )
    run_id = "model_run_" + secrets.token_hex(12)
    artifact = pickle.dumps(pipeline, protocol=pickle.HIGHEST_PROTOCOL)
    config = payload | {"model_run_id": run_id, "artifact_sha256": hashlib.sha256(artifact).hexdigest()}
    model_path = project_storage_path(user_id, record["project_id"]) / f"{run_id}.pkl"
    with model_path.open("xb") as output:
        output.write(artifact)
    try:
        _save_model_run(user_id, config, result)
    except Exception:
        model_path.unlink(missing_ok=True)
        raise
    return result | {"model_run_id": run_id, "configuration": config}


def _save_model_run(user_id: str, config: dict, result: dict) -> None:
    run_id = config["model_run_id"]
    with connect() as db:
        db.execute(
            """INSERT INTO engineering_model_runs
               (model_run_id, user_id, dataset_id, config_json, metrics_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                run_id, user_id, config["dataset_id"], json.dumps(config, default=str),
                json.dumps(result, default=str), datetime.now(timezone.utc).isoformat(),
            ),
        )
        db.execute(
            """INSERT INTO engineering_operation_logs
               (operation_id,user_id,operation,resource_id,status,details_json,created_at)
               VALUES (?,?,?,?,?,?,?)""",
            (
                "operation_" + secrets.token_hex(12), user_id, "train_model", run_id,
                "completed", json.dumps({"model": config["model_id"], "dataset_id": config["dataset_id"]}),
                datetime.now(timezone.utc).isoformat(),
            ),
        )


def train_model(
    frame,
    *,
    target_column: str,
    task: str,
    model_id: str,
    parameters: dict | None = None,
) -> dict:
    """Train an allowlisted sklearn model and report multiple validation metrics."""
    result, _ = _fit_model(frame, target_column=target_column, task=task,
                           model_id=model_id, parameters=parameters)
    return result


def _fit_model(frame, *, target_column, task, model_id, parameters, features=None):
    import numpy as np
    import pandas as pd
    from sklearn.compose import ColumnTransformer
    from sklearn.impute import SimpleImputer
    from sklearn.metrics import (
        accuracy_score,
        balanced_accuracy_score,
        f1_score,
        mean_absolute_error,
        mean_squared_error,
        r2_score,
    )
    from sklearn.model_selection import train_test_split
    from sklearn.neural_network import MLPClassifier, MLPRegressor
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler
    from sklearn.ensemble import (
        HistGradientBoostingClassifier,
        HistGradientBoostingRegressor,
        RandomForestClassifier,
        RandomForestRegressor,
    )

    if task not in {"regression", "classification"}:
        raise ValueError("task must be regression or classification.")
    if model_id not in {item["id"] for item in available_models()}:
        raise ValueError("Selected model is not installed or supported.")
    if target_column not in frame.columns:
        raise ValueError("The selected target column is missing.")
    clean = frame.replace([np.inf, -np.inf], np.nan).dropna(subset=[target_column]).copy()
    if len(clean) < 20:
        raise ValueError("At least 20 rows with a target value are required for a validation run.")
    if len(clean) > MAX_TRAIN_ROWS:
        raise ValueError(f"Training is limited to {MAX_TRAIN_ROWS:,} rows per run.")
    y = clean[target_column]
    X = clean.drop(columns=[target_column]) if features is None else clean.loc[:, features].copy()
    if X.empty:
        raise ValueError("At least one feature column is required.")
    all_missing = [column for column in X if X[column].isna().all()]
    if all_missing:
        X = X.drop(columns=all_missing)
    if X.empty:
        raise ValueError("All feature columns are empty; there is no data to train on.")
    if task == "regression":
        y = pd.to_numeric(y, errors="coerce")
        keep = y.notna()
        X, y = X.loc[keep], y.loc[keep]
        if len(y) < 20:
            raise ValueError("At least 20 numeric target rows are required for regression.")
    elif y.nunique() < 2:
        raise ValueError("Classification requires at least two target classes.")

    numeric = list(X.select_dtypes(include="number").columns)
    categorical = list(X.columns.difference(numeric))
    encoded_width = len(numeric) + sum(int(X[column].nunique(dropna=True)) for column in categorical)
    if encoded_width <= 0 or len(X) * encoded_width > MAX_ENCODED_FEATURE_CELLS:
        raise ValueError(
            "The encoded feature matrix would be too large for this student project; "
            "reduce rows or high-cardinality columns before training."
        )
    for column in categorical:
        X[column] = X[column].map(lambda value: str(value) if pd.notna(value) else None)
    transformers = []
    if numeric:
        numeric_steps = [("imputer", SimpleImputer(strategy="median"))]
        if model_id == "mlp":
            numeric_steps.append(("scaler", StandardScaler()))
        transformers.append(("numeric", Pipeline(numeric_steps), numeric))
    if categorical:
        try:
            encoder = OneHotEncoder(handle_unknown="ignore", sparse_output=False)
        except TypeError:
            encoder = OneHotEncoder(handle_unknown="ignore", sparse=False)
        categorical_pipe = Pipeline([
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("encoder", encoder),
        ])
        transformers.append(("categorical", categorical_pipe, categorical))
    transformer = ColumnTransformer(transformers, remainder="drop")

    params = _validated_parameters(model_id, parameters)
    if task == "regression":
        model_classes = {
            "random_forest": RandomForestRegressor,
            "hist_gradient_boosting": HistGradientBoostingRegressor,
            "mlp": MLPRegressor,
        }
    else:
        model_classes = {
            "random_forest": RandomForestClassifier,
            "hist_gradient_boosting": HistGradientBoostingClassifier,
            "mlp": MLPClassifier,
        }
    if model_id == "xgboost":
        if task == "regression":
            from xgboost import XGBRegressor as XGBModel
        else:
            from xgboost import XGBClassifier as XGBModel
    else:
        XGBModel = None

    model_parameters = dict(params)
    if model_id == "mlp":
        model_parameters["hidden_layer_sizes"] = tuple(model_parameters["hidden_layer_sizes"])
    if model_id == "random_forest":
        model_parameters["n_jobs"] = model_parameters.get("n_jobs", 1)
    if model_id == "xgboost":
        model_parameters["n_jobs"] = model_parameters.get("n_jobs", 1)
        model_parameters["verbosity"] = 0
        model_parameters["eval_metric"] = "rmse" if task == "regression" else "logloss"
    estimator_class = XGBModel if model_id == "xgboost" else model_classes[model_id]
    estimator = estimator_class(**model_parameters)
    pipeline = Pipeline([("features", transformer), ("model", estimator)])

    stratify = None
    if task == "classification":
        counts = y.value_counts()
        validation_rows = int(np.ceil(len(y) * 0.2))
        training_rows = len(y) - validation_rows
        if counts.min() >= 2 and validation_rows >= len(counts) and training_rows >= len(counts):
            stratify = y
    X_train, X_valid, y_train, y_valid = train_test_split(
        X, y, test_size=0.2, random_state=params.get("random_state", 42), stratify=stratify
    )
    pipeline.fit(X_train, y_train)
    prediction = pipeline.predict(X_valid)
    valid_target_rows = len(y)
    if task == "regression":
        metrics = {
            "mae": float(mean_absolute_error(y_valid, prediction)),
            "rmse": float(mean_squared_error(y_valid, prediction) ** 0.5),
            "r2": float(r2_score(y_valid, prediction)) if len(y_valid) >= 2 else None,
        }
        metrics["mean_target_baseline_mae"] = float(mean_absolute_error(y_valid, np.repeat(y_train.mean(), len(y_valid))))
    else:
        metrics = {
            "accuracy": float(accuracy_score(y_valid, prediction)),
            "balanced_accuracy": float(balanced_accuracy_score(y_valid, prediction)),
            "macro_f1": float(f1_score(y_valid, prediction, average="macro", zero_division=0)),
            "majority_class_baseline_accuracy": float(
                accuracy_score(y_valid, np.repeat(y_train.value_counts().idxmax(), len(y_valid)))
            ),
        }
    profile = {
        "rows_used": int(len(clean)),
        "training_rows": int(len(X_train)),
        "validation_rows": int(len(X_valid)),
        "excluded_target_rows": int(len(frame) - valid_target_rows),
        "feature_count": int(X.shape[1]),
        "categorical_feature_count": len(categorical),
    }
    return {
        "status": "completed",
        "model": MODEL_LABELS[model_id],
        "task": task,
        "target": target_column,
        "metrics": metrics,
        "data_profile": profile,
        "uncertainty_and_limitations": [
            "A single random holdout can vary with the split; use cross-validation for a stronger comparison.",
            "Scores measure agreement with this dataset, not physical correctness or safe operating limits.",
            "Predictions outside the feature ranges represented in training may be unreliable.",
            "Feature association is not proof of causation.",
        ],
    }, pipeline


def get_model_run_history(user_id: str, dataset_id: str | None = None, *,
                          project_id: str | None = None, run_id: str | None = None) -> list[dict]:
    sql = """SELECT r.* FROM engineering_model_runs r
             JOIN engineering_datasets d ON d.dataset_id=r.dataset_id
             WHERE r.user_id=? AND d.owner_user_id=r.user_id"""
    args: list[object] = [user_id]
    if dataset_id:
        sql += " AND r.dataset_id=?"
        args.append(dataset_id)
    if project_id:
        sql += " AND d.project_id=?"
        args.append(project_id)
    if run_id:
        sql += " AND r.model_run_id=?"
        args.append(run_id)
    sql += " ORDER BY r.created_at DESC"
    with connect() as db:
        rows = db.execute(sql, args).fetchall()
    return [
        dict(row)
        | {"configuration": json.loads(row["config_json"]), "result": json.loads(row["metrics_json"])}
        for row in rows
    ]
