"""Foreground Project navigation and saved engineering view."""

import hashlib
import json
from datetime import datetime, timezone

import streamlit as st

from blank_page_ui import workspace_heading

from engineering_models import render_model_run
from engineering_projects import create_project, list_projects, open_project, save_workspace_view
from engineering_store import connect


PAGES = ("Dataset", "Models", "Prediction", "Graphs")


def _workspace_key(user_id: str) -> str:
    return f"engineering_project_workspace_{hashlib.sha256(user_id.encode()).hexdigest()[:12]}"


def _workspace_state(user_id: str) -> dict:
    return st.session_state.setdefault(
        _workspace_key(user_id),
        {"active_project_id": None, "browse_projects": False, "create_project": False},
    )


def _record_workspace_open(user_id: str, project_id: str) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        updated = db.execute(
            """INSERT INTO engineering_workspace_snapshots
                   (owner_user_id,workspace_id,active_project_id,last_opened_at,restorable)
               SELECT owner_user_id,?,project_id,?,1 FROM engineering_projects
               WHERE owner_user_id=? AND project_id=?
               ON CONFLICT(owner_user_id) DO UPDATE SET
                   active_project_id=excluded.active_project_id,
                   last_opened_at=excluded.last_opened_at,restorable=1""",
            (_workspace_key(user_id), now, user_id, project_id),
        )
        if updated.rowcount != 1:
            raise KeyError("The project does not belong to this Engineer.")


def _record_workspace_close(user_id: str, project_id: str, *, restorable: bool) -> None:
    with connect() as db:
        db.execute(
            """UPDATE engineering_workspace_snapshots SET last_closed_at=?,restorable=?
               WHERE owner_user_id=? AND active_project_id=?""",
            (datetime.now(timezone.utc).isoformat(), int(restorable), user_id, project_id),
        )


def leave_workspace(user_id: str) -> None:
    """Leave Creator Mode while preserving the foreground session for a later choice."""
    workspace = st.session_state.pop(_workspace_key(user_id), {})
    if project_id := workspace.get("active_project_id"):
        _record_workspace_close(user_id, project_id, restorable=True)


def _activate(user_id: str, project_id: str) -> None:
    _record_workspace_open(user_id, project_id)
    _workspace_state(user_id).update(
        active_project_id=project_id, browse_projects=False, create_project=False,
    )


def render_workspace_restore(user_id: str, navigation_key: str) -> None:
    workspace = _workspace_state(user_id)
    if workspace.get("active_project_id") or workspace.get("restore_dismissed"):
        return
    with connect() as db:
        snapshot = db.execute(
            """SELECT s.active_project_id,p.name FROM engineering_workspace_snapshots s
               JOIN engineering_projects p ON p.project_id=s.active_project_id
                   AND p.owner_user_id=s.owner_user_id
               WHERE s.owner_user_id=? AND s.restorable=1""",
            (user_id,),
        ).fetchone()
    if snapshot is None:
        return

    st.info(f"Resume your previous Workspace in {snapshot['name']}?")
    restore, dismiss = st.columns(2)
    if restore.button("Restore", key=f"restore_{navigation_key}"):
        project_id = snapshot["active_project_id"]
        open_project(user_id, project_id)
        _activate(user_id, project_id)
        st.session_state[navigation_key] = "Workspace"
        st.rerun()
    if dismiss.button("Don't Restore", key=f"dismiss_{navigation_key}"):
        workspace["restore_dismissed"] = True
        st.rerun()


def render_workspace(user_id: str, user_key: str) -> None:
    from engineering_project_browser import render_project_directory

    workspace = _workspace_state(user_id)
    workspace.pop("open_project_ids", None)
    projects = list_projects(user_id)
    project_rows = {project["project_id"]: project for project in projects}
    active = project_rows.get(workspace["active_project_id"])

    if active and workspace.get("show_task_details"):
        from engineer_plan_ui import render_workspace_task_details
        from engineering_history import list_tasks

        tasks = list_tasks(user_id, project_id=active["project_id"])
        if tasks:
            render_workspace_task_details(user_id, active["project_id"], tasks)
            if st.button("Back to workspace", key=f"close_task_details_{user_key}"):
                workspace.pop("show_task_details", None)
                st.rerun()
            return
        workspace.pop("show_task_details", None)

    def activate(project_id: str) -> None:
        _activate(user_id, project_id)
        st.rerun()

    def reopen(project_id: str) -> None:
        try:
            project = open_project(user_id, project_id)
        except Exception as error:
            st.error(f"Project could not be opened: {type(error).__name__}: {error}")
        else:
            activate(project["project_id"])

    if active:
        switch, close = st.columns(2)
        if switch.button("Switch project", key=f"workspace_switch_{user_key}"):
            workspace.update(browse_projects=True, create_project=False)
            st.rerun()
        if close.button("Close Workspace", key=f"workspace_close_{user_key}"):
            _record_workspace_close(user_id, active["project_id"], restorable=False)
            workspace.update(active_project_id=None, browse_projects=False, create_project=False)
            st.rerun()

    with st.expander("Workspace History"):
        recent = sorted(
            (project for project in projects
             if project["last_opened_at"] and project["project_id"] != workspace["active_project_id"]),
            key=lambda project: project["last_opened_at"],
            reverse=True,
        )
        if not recent:
            st.caption("No previous Workspaces.")
        for project in recent:
            label, action = st.columns([4, 1])
            label.write(project["name"])
            accessed = datetime.fromisoformat(project["last_opened_at"])
            label.caption(f"Last accessed {accessed:%Y-%m-%d %H:%M UTC}")
            if action.button("Reopen", key=f"workspace_reopen_{user_key}_{project['project_id']}"):
                reopen(project["project_id"])

    if workspace["create_project"]:
        st.subheader("Start a New Project")
        with st.form(f"engineering_create_project_form_{user_key}"):
            project_name = st.text_input("Project name", max_chars=100)
            project_description = st.text_area("Description (optional)", max_chars=1000)
            submitted = st.form_submit_button("Create Project", type="primary")
        if st.button("Back", key=f"engineering_project_create_back_{user_key}"):
            workspace["create_project"] = False
            st.rerun()
        if submitted:
            try:
                project = create_project(user_id, project_name, description=project_description)
            except Exception as error:
                st.error(f"Project could not be created: {type(error).__name__}: {error}")
            else:
                activate(project["project_id"])
        return

    if not active or workspace["browse_projects"]:
        workspace_heading("Projects", "Open a project or start a new engineering workspace.")
        if active and st.button("Back to Workspace", key=f"workspace_back_{user_key}"):
            workspace["browse_projects"] = False
            st.rerun()
        if st.button("Start a New Project", key=f"engineering_start_project_{user_key}"):
            workspace["create_project"] = True
            st.rerun()
        if projects:
            rows = []
            for project in projects:
                saved = json.loads(project["workspace_view_json"])
                rows.append({"id": project["project_id"], "name": project["name"],
                             "workspace": " · ".join(saved.get("open_pages") or []),
                             "status": "Open" if project == active else "Saved"})
            selected_id = workspace.get("selected_project_id")
            if selected_id not in project_rows:
                selected_id = projects[0]["project_id"]
            directory = render_project_directory(rows, selected_id, key=f"engineering_project_directory_{user_key}")
            if getattr(directory, "selected", None) in project_rows:
                selected_id = directory.selected
                workspace["selected_project_id"] = selected_id
            event = getattr(directory, "open_project", None)
            if event and event["id"] in project_rows and event["event"] != workspace.get("directory_event"):
                workspace["directory_event"] = event["event"]
                reopen(event["id"])
            with st.container(border=True, key="selected_project"):
                selected = project_rows[selected_id]
                st.subheader(selected["name"])
                if selected["description"]:
                    st.write(selected["description"])
            if st.button("Open workspace", key=f"project_open_{user_key}"):
                reopen(selected_id)
        else:
            st.info("There are no saved projects yet.")
        return

    project_id = active["project_id"]
    view = json.loads(active["workspace_view_json"])
    from engineer_files import render_my_files

    with st.container(key="project_tab_bar"):
        st.caption(active["name"])
        page = _render_tabs(user_id, project_id, view)
    if page != "Dataset":
        with st.sidebar:
            render_my_files(user_id, project_id, view)
    if page is None:
        st.info("Open a tool to get started.")
    elif page == "Models":
        from engineer_data_workflow import render_project_models

        workspace_heading("Models", "Train a model on a project dataset and review the plan before running.")
        render_project_models(user_id, project_id, view)
        render_model_run(user_id, project_id)
    elif page == "Graphs":
        from engineer_graphs import render_graphs

        render_graphs(user_id, project_id, view)
    else:
        from engineering_workspace_tools import render_dataset, render_prediction

        render = render_dataset if page == "Dataset" else render_prediction
        render(user_id, project_id, view)

    from engineering_history import list_tasks

    tasks = list_tasks(user_id, project_id=project_id)
    if tasks:
        with st.sidebar.container(key="task_tracker"):
            st.caption("Task Tracker")
            st.write(tasks[0]["title"])
            st.caption(tasks[0]["status"])
            if st.button("View task details", key=f"workspace_tasks_{user_key}", width="stretch"):
                workspace["show_task_details"] = True
                st.rerun()


def _render_tabs(user_id: str, project_id: str, view: dict) -> str | None:
    previous = view.get("page", "Models")
    legacy_tabs = [previous] if previous in PAGES else ["Models"]
    opened = dict.fromkeys(page for page in view.get("open_pages", legacy_tabs) if page in PAGES)
    selected = previous if previous in opened else next(reversed(opened), None)

    with st.sidebar:
        with st.container(key="engineering_destinations"):
            for page in PAGES:
                if st.button(f"Open {page}", key=f"open_{project_id}_{page}", width="stretch",
                             type="primary" if selected == page else "tertiary"):
                    opened.setdefault(page)
                    view.update(open_pages=list(opened), page=page)
                    save_workspace_view(user_id, project_id, view)
                    st.rerun()

    if opened:
        columns = st.columns(len(opened), gap="small")
        for column, page in zip(columns, tuple(opened), strict=True):
            with column:
                tab, close = st.columns([4, 1], gap="small")
                if tab.button(page, key=f"tab_{project_id}_{page}",
                              type="primary" if selected == page else "secondary", width="stretch"):
                    view.update(open_pages=list(opened), page=page)
                    save_workspace_view(user_id, project_id, view)
                    st.rerun()
                if close.button("×", key=f"close_{project_id}_{page}", help=f"Close {page}"):
                    del opened[page]
                    next_page = next(reversed(opened), None) if selected == page else selected
                    view.update(open_pages=list(opened), page=next_page)
                    save_workspace_view(user_id, project_id, view)
                    st.rerun()
    if "open_pages" not in view or selected != previous:
        view.update(open_pages=list(opened), page=selected)
        save_workspace_view(user_id, project_id, view)
    return selected
