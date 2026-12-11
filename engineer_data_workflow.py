"""Connect saved project datasets, model runs, and predictions in the Workspace."""

import streamlit as st

from engineer_files import project_files, select_project_file
from engineer_task_control import read_control, start_training_worker
from engineering_data import load_dataset
from engineering_executor import execute_task
from engineering_history import create_task, finish_task, get_task, list_history, start_task
from engineering_models import (
    MODEL_INTEGER_LIMITS,
    MODEL_LEARNING_RATE_LIMITS,
    available_models,
    get_model_run_history,
    model_parameter_defaults,
)
from engineering_projects import save_workspace_view


def _train_project_model(user_id: str, project_id: str, task_id: str, review: dict) -> None:
    response = execute_task(
        user_id, "confirm_and_run_model", project_id=project_id, task_id=task_id,
        confirmation_id=review["confirmation_id"], summary=review["summary"], confirm_and_run=True,
    )
    if response["status"] == "completed":
        finish_task(task_id, user_id, success=True, details={"model_run_id": response["result"]["model_run_id"]})
    elif get_task(task_id, user_id)["status"] == "Running":
        finish_task(task_id, user_id, success=False, details={"error": response["error"]})


@st.fragment(run_every=2)
def _running_model(user_id: str, task_id: str) -> None:
    read_control(user_id, task_id)
    if get_task(task_id, user_id)["status"] not in {"Pending", "Running"}:
        st.rerun()
    st.info("Training the project model in the background.")


def render_project_models(user_id: str, project_id: str, view: dict) -> None:
    datasets = project_files(user_id, project_id)
    if not datasets:
        return
    st.subheader("Train on a project dataset")
    review = view.get("project_model_review")
    if review and (task_id := review.get("task_id")):
        control = read_control(user_id, task_id)
        task = get_task(task_id, user_id)
        if task["status"] in {"Pending", "Running"}:
            _running_model(user_id, task_id)
            return
        if task["status"] == "Completed":
            entries = list_history(user_id, project_id=project_id, task_id=task_id, history_type="task")
            run_id = next((entry["details"].get("model_run_id") for entry in entries
                           if entry["action"] == "task_completed"), None)
            runs = get_model_run_history(user_id, project_id=project_id, run_id=run_id) if run_id else []
            if runs:
                st.success("Trained model is available in Prediction.")
                st.json(runs[0]["result"]["metrics"])
        else:
            status = control["state"] if control else task["status"]
            st.warning(f"Training task: {status}")
        _restart_review(user_id, project_id, view)
        return
    if review:
        st.json(review["summary"])
        selection = review["stage"] == "selection_pending"
        label = "Confirm model selection" if selection else "Train project model"
        if st.button(label, key=f"train_project_confirm_{project_id}"):
            if selection:
                response = execute_task(user_id, "confirm_model_selection", project_id=project_id,
                                        confirmation_id=review["confirmation_id"])
                if response["status"] != "completed":
                    st.error(response["error"])
                    return
                view["project_model_review"] = response["result"]
                save_workspace_view(user_id, project_id, view)
            else:
                task = create_task(user_id, project_id, "Model", "Train project model")
                review["task_id"] = task["task_id"]
                save_workspace_view(user_id, project_id, view)
                start_task(task["task_id"], user_id)
                try:
                    start_training_worker(user_id, task["task_id"], _train_project_model,
                                          user_id, project_id, task["task_id"], review)
                except Exception as error:
                    finish_task(task["task_id"], user_id, success=False, details={"error_type": type(error).__name__})
            st.rerun()
        _restart_review(user_id, project_id, view)
        return

    selected = view.get("dataset_id")
    dataset_column, target_column = st.columns(2)
    with dataset_column:
        dataset_id = select_project_file(datasets, selected, label="Project dataset",
                                         key=f"training_dataset_{project_id}_{selected}")
    try:
        columns = [column for column in load_dataset(user_id, dataset_id).columns if isinstance(column, str)]
    except (KeyError, ValueError, OSError, RuntimeError) as error:
        st.error(str(error))
        return
    if len(columns) < 2:
        st.info("Training requires a target column and at least one feature column.")
        return
    target = target_column.selectbox("Target column", columns, key=f"training_target_{dataset_id}")
    features = [column for column in columns if column != target]
    features_column, model_column = st.columns(2)
    features = features_column.multiselect("Feature columns", features, key=f"training_features_{dataset_id}_{target}")
    models = {item["id"]: item["label"] for item in available_models()}
    model = model_column.selectbox("Model type", list(models), format_func=lambda item: models[item],
                                   key=f"training_model_{project_id}")
    parameters = _training_parameters(project_id, model)
    if st.button("Review training plan", disabled=not features, key=f"training_review_{project_id}"):
        response = execute_task(
            user_id, "prepare_model_selection", project_id=project_id, dataset_id=dataset_id,
            target_column=target, features=features, model_id=model, parameters=parameters, task="regression",
            engineering_objective=f"Predict {target} using project dataset {datasets[dataset_id]['name']}",
        )
        if response["status"] != "completed":
            st.error(response["error"])
            return
        review = response["result"]
        review["summary"]["features"] = features
        view.update(dataset_id=dataset_id, project_model_review=review)
        save_workspace_view(user_id, project_id, view)
        st.rerun()


def _training_parameters(project_id: str, model: str) -> dict:
    prefix = f"training_parameters_{project_id}_{model}"
    defaults = model_parameter_defaults(model)
    with st.expander("Training parameters"):
        if not st.checkbox("Customize training parameters", key=f"{prefix}_enabled"):
            return {}

        parameters = {}
        for name, label in (("n_estimators", "Number of estimators"), ("max_iter", "Maximum iterations")):
            if name in defaults:
                low, high = MODEL_INTEGER_LIMITS[name]
                parameters[name] = st.number_input(label, min_value=low, max_value=high,
                                                   value=defaults[name], key=f"{prefix}_{name}")
        if "max_depth" in defaults:
            limited = st.checkbox("Limit tree depth", value=defaults["max_depth"] is not None,
                                  key=f"{prefix}_limit_depth")
            if limited:
                low, high = MODEL_INTEGER_LIMITS["max_depth"]
                parameters["max_depth"] = st.number_input(
                    "Maximum depth", min_value=low, max_value=high,
                    value=defaults["max_depth"] or 4, key=f"{prefix}_max_depth",
                )
            else:
                parameters["max_depth"] = None
        if "learning_rate" in defaults:
            low, high = MODEL_LEARNING_RATE_LIMITS
            parameters["learning_rate"] = st.number_input(
                "Learning rate", min_value=low, max_value=high,
                value=defaults["learning_rate"], step=0.001, format="%.3f", key=f"{prefix}_rate",
            )
        parameters["random_state"] = st.number_input(
            "Random seed", min_value=0, max_value=2**32 - 1, value=defaults["random_state"],
            key=f"{prefix}_seed",
        )
        return parameters


def _restart_review(user_id: str, project_id: str, view: dict) -> None:
    if st.button("New project model", key=f"reset_project_model_{project_id}"):
        view.pop("project_model_review")
        save_workspace_view(user_id, project_id, view)
        st.rerun()


def prediction_result_key(user_id: str, project_id: str) -> str:
    return f"dataset_prediction_{user_id}_{project_id}"


def render_model_prediction(user_id: str, project_id: str, view: dict) -> bool:
    runs = {
        row["model_run_id"]: row for row in get_model_run_history(user_id, project_id=project_id)
        if row["configuration"].get("artifact_sha256")
    }
    if not runs or st.radio("Prediction method", ["Saved project model", "Varshni equation"],
                            key=f"prediction_method_{project_id}") == "Varshni equation":
        return False
    run_id = st.selectbox("Saved model run", list(runs),
                          format_func=lambda key: f"{runs[key]['result']['model']} · {key}",
                          key=f"prediction_model_run_{project_id}")
    datasets = project_files(user_id, project_id)
    preferred = view.get("dataset_id")
    if not datasets:
        st.info("Add a prediction dataset to this project.")
        return True
    dataset_id = select_project_file(datasets, preferred, label="Prediction dataset",
                                     key=f"prediction_input_dataset_{project_id}_{preferred}")
    if st.button("Run dataset prediction", key=f"predict_dataset_{project_id}"):
        response = execute_task(user_id, "predict_dataset", project_id=project_id,
                                model_run_id=run_id, dataset_id=dataset_id)
        if response["status"] != "completed":
            st.error(response["error"])
        else:
            result = response["result"]
            st.session_state[prediction_result_key(user_id, project_id)] = result
            label = f"Predicted {result['target']}"
            chart_data = {label: result["predictions"]}
            st.dataframe(chart_data, width="stretch")
            st.line_chart(chart_data, y=label, x_label="Input row order", y_label=label)
            st.caption("Validation metrics from the saved model run")
            st.json(result["validation_metrics"])
    return True
