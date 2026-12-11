"""One project file entry for the engineering Workspace tools."""

from pathlib import Path

import streamlit as st

from engineering_data import search_datasets
from engineering_executor import execute_task
from engineering_projects import save_workspace_view


def project_files(user_id: str, project_id: str) -> dict:
    return {row["dataset_id"]: row for row in search_datasets(user_id, project_id=project_id)}


def select_project_file(files: dict, preferred: str | None, *, label: str, key: str) -> str:
    ids = list(files)
    return st.selectbox(
        label, ids, index=ids.index(preferred) if preferred in files else 0,
        format_func=lambda item: f"{files[item]['name']} ({item[-8:]})", key=key,
    )


def render_my_files(user_id: str, project_id: str, view: dict, *, label="Project datasets") -> None:
    with st.expander(label):
        files = project_files(user_id, project_id)
        if files:
            selected = view.get("dataset_id")
            dataset_id = select_project_file(files, selected, label="Project file",
                                             key=f"my_files_{project_id}_{selected}")
            if st.button("Use project file", key=f"my_files_select_{project_id}"):
                _use_project_file(user_id, project_id, view, dataset_id)
        else:
            st.caption("This project has no files.")
        upload = st.file_uploader("Upload a dataset", type=["csv", "tsv", "json", "xlsx"],
                                  key=f"dataset_upload_{project_id}")
        if st.button("Add uploaded dataset", disabled=upload is None, key=f"add_upload_{project_id}"):
            add_project_file(user_id, project_id, view, upload.name, upload.getvalue())
        if st.button("Add BlankPage materials dataset", key=f"add_platform_{project_id}"):
            source = Path(__file__).with_name("materials.csv")
            add_project_file(user_id, project_id, view, source.name, source.read_bytes())


def add_project_file(user_id: str, project_id: str, view: dict, filename: str, content: bytes) -> None:
    response = execute_task(user_id, "upload_dataset", project_id=project_id, filename=filename, content=content)
    if response["status"] != "completed":
        st.error(response["error"])
        return
    _use_project_file(user_id, project_id, view, response["result"]["dataset_id"])


def _use_project_file(user_id: str, project_id: str, view: dict, dataset_id: str) -> None:
    view["dataset_id"] = dataset_id
    if "graph_settings" in view:
        view["graph_settings"]["dataset_id"] = dataset_id
    save_workspace_view(user_id, project_id, view)
    st.rerun()
