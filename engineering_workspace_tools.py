"""Dataset and band-gap prediction views for the active project."""

import streamlit as st
from blank_page_ui import workspace_heading

from engineer_files import project_files, render_my_files, select_project_file
from engineering_data import inspect_frame, load_dataset
from engineering_executor import execute_task
from engineering_permissions import decide_approval, get_permissions, request_approval
from engineering_projects import save_workspace_view


def render_dataset(user_id: str, project_id: str, view: dict) -> None:
    """Browse and inspect the project's existing datasets."""
    workspace_heading("Dataset", "Inspect the selected project dataset before using it in a model.")
    datasets = project_files(user_id, project_id)
    if not datasets:
        with st.container(border=True, key="dataset_empty"):
            st.info("This project has no saved datasets.")
        render_my_files(user_id, project_id, view, label="Import dataset")
        return

    selected = view.get("dataset_id")
    dataset_id = select_project_file(
        datasets, selected, label="Saved dataset", key=f"workspace_dataset_{project_id}_{selected}",
    )
    if dataset_id != selected:
        view["dataset_id"] = dataset_id
        save_workspace_view(user_id, project_id, view)
    render_my_files(user_id, project_id, view, label="Import dataset")

    try:
        frame = load_dataset(user_id, dataset_id)
        summary = inspect_frame(frame)
    except (KeyError, OSError, ValueError, RuntimeError) as error:
        st.error(f"Could not read the dataset: {error}")
        return

    st.caption(f"{summary['rows']:,} rows · {summary['columns_count']:,} columns")
    st.dataframe(frame.head(100), width="stretch", hide_index=True)
    with st.expander("Column details"):
        st.dataframe(summary["columns"], width="stretch", hide_index=True)
    with st.expander("Quality checks"):
        try:
            duplicates = int(frame.duplicated().sum())
        except TypeError:
            duplicates = None
        st.write(f"Duplicate rows: {duplicates}" if duplicates is not None else
                 "Duplicate counting requires scalar column values.")
        numeric = frame.select_dtypes(include="number")
        if not numeric.empty:
            st.dataframe(numeric.describe().T, width="stretch")
            lower, upper = numeric.quantile(0.25), numeric.quantile(0.75)
            spread = upper - lower
            flagged = ((numeric < lower - 1.5 * spread) | (numeric > upper + 1.5 * spread)).sum()
            st.dataframe(flagged.rename("Values outside 1.5 × IQR").to_frame(), width="stretch")
    if duplicates:
        st.caption("Duplicate rows can overweight repeated observations. A derived version can keep the first instance of each row.")
        if st.button("Create version without duplicate rows", key=f"dedup_{dataset_id}"):
            _remove_duplicates(user_id, project_id, view, dataset_id)


def _remove_duplicates(user_id: str, project_id: str, view: dict, dataset_id: str) -> None:
    operation = "preprocess_dataset"
    params = {"dataset_id": dataset_id, "operations": [{"type": "drop_duplicates"}]}
    level = get_permissions(user_id)["operations"].get(operation, "Approval Required")
    if level == "Prohibited":
        st.error("Dataset processing is prohibited by your permissions.")
        return
    approval_id = None
    if level != "Automatic":
        approval_id = request_approval(user_id, operation, params, resource_type="dataset",
                                       resource_id=dataset_id, requester="Engineer")
        decide_approval(approval_id, user_id, approve=True)
    result = execute_task(user_id, operation, project_id=project_id, approval_id=approval_id, **params)
    _select_created_dataset(user_id, project_id, view, result)


def _select_created_dataset(user_id: str, project_id: str, view: dict, response: dict) -> None:
    if response["status"] != "completed":
        st.error(response["error"])
        return
    view["dataset_id"] = response["result"]["dataset_id"]
    save_workspace_view(user_id, project_id, view)
    st.rerun()


def render_prediction(user_id: str, project_id: str, view: dict) -> None:
    """Run the existing Varshni model using its bundled material parameters."""
    from engineer_data_workflow import render_model_prediction
    from engineer_predictor import available_materials, available_valleys

    workspace_heading("Prediction", "Run a saved model on a project dataset and review its output.")
    if render_model_prediction(user_id, project_id, view):
        return
    st.caption("Varshni equation · Band gap in eV")
    formulas = available_materials()
    previous = view.get("prediction_inputs", {})
    previous_formula = previous.get("formula")
    formula = st.selectbox(
        "Material", formulas, index=formulas.index(previous_formula) if previous_formula in formulas else None,
        key=f"prediction_formula_{project_id}",
    )
    if formula is None:
        if previous:
            view.pop("prediction_inputs")
            save_workspace_view(user_id, project_id, view)
        return
    valleys = available_valleys(formula)
    previous_valley = previous.get("valley") if formula == previous_formula else None
    valley_column, temperature_column = st.columns(2)
    valley = valley_column.selectbox("Valley", valleys, index=valleys.index(previous_valley) if previous_valley in valleys else 0,
                                     key=f"prediction_valley_{project_id}_{formula}")
    temperature = temperature_column.number_input("Temperature (K)", min_value=0.0,
                                                   value=previous.get("temperature", 300.0),
                                                   key=f"prediction_temperature_{project_id}")
    fields = {"formula": formula, "valley": valley, "temperature": temperature}
    if fields != previous:
        view["prediction_inputs"] = fields
        save_workspace_view(user_id, project_id, view)
    if not st.button("Predict", key=f"predict_{project_id}"):
        return

    response = execute_task(
        user_id, "predict_bandgap_varshni", project_id=project_id,
        **fields,
    )
    if response["status"] != "completed":
        st.error(response["error"])
        return
    with st.container(border=True, key="prediction_result"):
        st.metric("Predicted band gap", f"{response['result']:.4f} eV")
        st.caption(f"{formula} · {valley} valley · {temperature:g} K")
