"""Graph project datasets and results, with private PNG export."""

import re
import secrets
from io import BytesIO

import pandas as pd
import streamlit as st
from matplotlib.figure import Figure

from blank_page_ui import workspace_heading
from blankpage_shared.material_plot import render_material_plot
from engineer_files import project_files, select_project_file
from engineering_data import get_user_artifact_dir, load_dataset
from engineering_models import get_model_run_history
from engineering_projects import save_workspace_view
from engineering_storage import project_storage_path


def plot_material(user_id: str, materials: list[str], x_property: str,
                  y_property: str, graph_type: str, title: str) -> dict[str, str]:
    return render_material_plot(
        materials, x_property, y_property, graph_type, title, get_user_artifact_dir(user_id),
    )


def _plot_frame(frame: pd.DataFrame, x: str, y: str, kind: str, title: str) -> Figure:
    plot = frame[[x, y]].dropna()
    if plot.empty:
        raise ValueError("The selected axes contain no rows with both values.")
    if len(plot) > 10_000:
        raise ValueError("Graph export supports up to 10,000 rows with values on both axes.")
    plot = plot.sort_values(x, kind="stable")
    if not pd.api.types.is_numeric_dtype(plot[x]):
        plot = plot.assign(**{x: plot[x].astype(str)})
    figure = Figure(figsize=(9, 5), layout="constrained")
    axes = figure.subplots()
    axis_plot = {"Scatter": axes.scatter, "Line": axes.plot, "Bar": axes.bar}
    axis_plot[kind](plot[x], plot[y], color="black")
    axes.set(xlabel=x, ylabel=y, title=title)
    axes.grid(axis="y", color="#d6d6d6", linewidth=0.8)
    axes.set_axisbelow(True)
    axes.spines[["top", "right", "left"]].set_visible(False)
    axes.spines["bottom"].set_color("#d6d6d6")
    return figure


def render_graphs(user_id: str, project_id: str, view: dict) -> None:
    from engineer_data_workflow import prediction_result_key

    workspace_heading("Graphs", "Configure a graph from project data and save it to the workspace.")
    settings = view.get("graph_settings", {})
    files = project_files(user_id, project_id)
    runs = {row["model_run_id"]: row for row in get_model_run_history(user_id, project_id=project_id)
            if row["result"].get("metrics")}
    prediction = st.session_state.get(prediction_result_key(user_id, project_id))
    sources = []
    if files:
        sources.append("Dataset")
    if runs:
        sources.append("Model evaluation")
    if prediction:
        sources.append("Latest prediction")
    if not sources:
        st.info("Add a project dataset or run a model to create a graph.")
        return

    source = _select_saved("Graph source", sources, settings.get("source"), f"graph_source_{project_id}")
    if source == "Dataset":
        dataset_id = select_project_file(
            files, settings.get("dataset_id") or view.get("dataset_id"),
            label="Graph dataset", key=f"graph_dataset_{project_id}_{view.get('dataset_id')}",
        )
        title = files[dataset_id]["name"]
        try:
            frame = load_dataset(user_id, dataset_id)
        except (KeyError, ValueError, OSError, RuntimeError) as error:
            st.error(str(error))
            return
        settings["dataset_id"] = dataset_id
    elif source == "Model evaluation":
        run_id = _select_saved("Graph model run", list(runs), settings.get("model_run_id"),
                               f"graph_run_{project_id}")
        model = runs[run_id]["result"]
        title = f"{model['model']} validation"
        frame = pd.DataFrame(model["metrics"].items(), columns=["Metric", "Value"])
        settings["model_run_id"] = run_id
    else:
        title = f"Predicted {prediction['target']}"
        values = prediction["predictions"]
        frame = pd.DataFrame({"Input row": range(1, len(values) + 1), title: values})

    numeric = [column for column in frame.select_dtypes(include="number") if isinstance(column, str)]
    axes = [column for column in frame.columns if isinstance(column, str)]
    if not numeric or len(axes) < 2:
        st.info("Choose data with at least two columns and a numeric Y-axis.")
        return
    folder = project_storage_path(user_id, project_id)
    with st.expander("Chart settings", expanded=not settings.get("filename")):
        x_column, y_column = st.columns(2)
        with y_column:
            y = _select_saved("Y axis", numeric, settings.get("y"), f"graph_y_{project_id}_{source}")
        with x_column:
            x = _select_saved("X axis", [column for column in axes if column != y],
                              settings.get("x"), f"graph_x_{project_id}_{source}_{y}")
        kind = _select_saved("Chart type", ["Scatter", "Line", "Bar"], settings.get("kind"),
                             f"graph_kind_{project_id}")
        if st.button("Generate and save graph", key=f"graph_generate_{project_id}"):
            try:
                figure = _plot_frame(frame.replace([float("inf"), float("-inf")], float("nan")),
                                     x, y, kind, title)
                buffer = BytesIO()
                figure.savefig(buffer, format="png", dpi=160)
                filename = f"graph_{secrets.token_hex(12)}.png"
                with (folder / filename).open("xb") as output:
                    output.write(buffer.getbuffer())
            except (ValueError, TypeError, OSError) as error:
                st.error(str(error))
            else:
                settings.update(source=source, x=x, y=y, kind=kind, filename=filename, title=title)
                view["graph_settings"] = settings
                save_workspace_view(user_id, project_id, view)
    filename = settings.get("filename", "")
    if re.fullmatch(r"graph_[0-9a-f]{24}\.png", filename):
        try:
            picture = (folder / filename).read_bytes()
        except OSError:
            st.warning("The saved graph file is no longer available.")
        else:
            with st.container(border=True, key="engineering_chart"):
                st.image(picture, caption=settings["title"], width="stretch")
            st.download_button("Download PNG", picture, filename, "image/png",
                               key=f"graph_download_{project_id}")


def _select_saved(label: str, choices: list, selected: str | None, key: str) -> str:
    return st.selectbox(label, choices, index=choices.index(selected) if selected in choices else 0, key=key)
