"""Review approved engineering plans and their results in Miru Chat."""

import re

import pandas as pd
import streamlit as st

from blank_page_ui import page_table, workspace_heading
from engineer_files import project_files
from engineer_planning import (
    DEPENDENCIES, PLAN_MODULE, TOOL_LABELS, draft_plan, draft_revision, resume_plan, retry_plan, start_plan,
)
from engineer_task_control import read_control, request_control
from engineering_history import get_task, list_history, list_tasks
from engineering_models import get_model_run_history
from engineering_permissions import get_permissions
from engineering_projects import list_projects
from engineering_storage import project_storage_path


def render_workspace_task_details(user_id, project_id, tasks):
    choices = {task["task_id"]: task for task in tasks}
    selected = st.selectbox("Task", list(choices), format_func=lambda task_id: choices[task_id]["title"],
                          key=f"workspace_task_selection_{project_id}")
    task = choices[selected]
    if task["module"] == PLAN_MODULE:
        authorized = "gemini_text" in get_permissions(user_id)["authorized_external_tools"]
        _render_plan_status(user_id, project_id, selected, authorized)
    else:
        workspace_heading("Task details")
        with st.container(border=True, key="workspace_task_summary"):
            st.write(task["title"])
            st.caption(task["status"])


def render_task_planning(user_id: str, user_key: str, *, authorized: bool) -> None:
    projects = {row["project_id"]: row["name"] for row in list_projects(user_id)}
    if not projects:
        st.info("Create a project in Workspace before drafting a plan.")
        return
    project_id = st.selectbox("Plan project", list(projects), index=None,
                              format_func=projects.__getitem__, key=f"miru_plan_project_{user_key}")
    if project_id is None:
        return
    draft_key = f"miru_plan_draft_{user_key}_{project_id}"
    draft = st.session_state.get(draft_key)
    if draft:
        _render_review(user_id, draft, draft_key)
    elif authorized:
        files = project_files(user_id, project_id)
        runs = {
            row["model_run_id"]: row["result"]["model"]
            for row in get_model_run_history(user_id, project_id=project_id)
            if row["configuration"].get("artifact_sha256")
        }
        dataset_id = st.selectbox("Dataset for the plan", list(files), index=None,
                                  format_func=lambda item: f"{files[item]['name']} ({item[-8:]})",
                                  key=f"{draft_key}_dataset")
        model_run_id = st.selectbox("Model for the plan", list(runs), index=None,
                                    format_func=lambda item: f"{runs[item]} ({item[-8:]})",
                                    key=f"{draft_key}_model")
        with st.form(f"{draft_key}_form"):
            goal = st.text_area("What should Miru do?", max_chars=1000,
                                placeholder="Inspect the selected dataset, predict with the selected model, then graph the results.")
            submitted = st.form_submit_button("Draft task plan")
        if submitted:
            try:
                plan = draft_plan(user_id, project_id, goal, dataset_id=dataset_id, model_run_id=model_run_id)
            except (KeyError, PermissionError, ValueError, RuntimeError) as error:
                st.error(str(error))
            except Exception:
                st.error("The planning service could not respond. Please try again.")
            else:
                if question := plan.get("clarification"):
                    st.info(question)
                else:
                    st.session_state[draft_key] = plan
                    st.rerun()
    else:
        st.caption("Enable Gemini to draft a plan. Your saved task results remain available below.")

    tasks = {task["task_id"]: task["title"] for task in list_tasks(user_id, project_id=project_id)
             if task["module"] == PLAN_MODULE}
    if tasks:
        selected = st.selectbox("Approved plans", list(tasks), format_func=tasks.__getitem__,
                                key=f"{draft_key}_runs")
        _render_plan_status(user_id, project_id, selected, authorized)
        if not draft and get_task(selected, user_id)["status"] == "Failed":
            if st.button("Review retry", key=f"{draft_key}_retry"):
                try:
                    st.session_state[draft_key] = retry_plan(user_id, selected)
                except (KeyError, PermissionError, ValueError) as error:
                    st.error(str(error))
                else:
                    st.rerun()


def _show_plan(user_id: str, plan: dict, steps: dict) -> None:
    st.write(plan["goal"])
    if parent := plan.get("retry_of"):
        st.caption(f"Retry of {parent}. Approval runs the full plan again as a new task.")
    files = project_files(user_id, plan["project_id"])
    if "dataset_hash" in plan:
        dataset_id = plan["dataset_id"]
        st.caption(f"Dataset: {files.get(dataset_id, {}).get('name', dataset_id)} ({dataset_id})")
    if any(step["operation"] == "predict_dataset" for step in plan["steps"]):
        st.caption(f"Model run: {plan['model_run_id']}")
    for index, step in enumerate(plan["steps"], start=1):
        operation = step["operation"]
        st.write(f"{index}. {TOOL_LABELS[operation]}")
        if operation in steps:
            st.caption(steps[operation]["status"])
        if dependency := DEPENDENCIES.get(operation):
            st.caption(f"Requires: {TOOL_LABELS[dependency]}")
        if step["arguments"]:
            st.json(step["arguments"])


def _render_review(user_id: str, plan: dict, key: str) -> None:
    _show_plan(user_id, plan, {})
    approve, discard = st.columns(2)
    if approve.button("Approve and run plan", key=f"{key}_approve", type="primary"):
        try:
            start_plan(user_id, plan)
        except (OSError, KeyError, ValueError, RuntimeError) as error:
            st.error(str(error))
        else:
            del st.session_state[key]
            st.rerun()
    if discard.button("Discard draft", key=f"{key}_discard"):
        del st.session_state[key]
        st.rerun()


def _control_action(action, *args, **kwargs) -> None:
    try:
        action(*args, **kwargs)
    except (ValueError, KeyError, OSError, RuntimeError) as error:
        st.error(str(error))
    else:
        st.rerun()


def _render_controls(user_id: str, task_id: str, control: dict, authorized: bool) -> None:
    state = control["state"]
    pause_key = f"miru_pause_consent_{task_id}"
    if state == "Running":
        if st.button("Pause", key=f"pause_{task_id}"):
            _control_action(request_control, user_id, task_id, "pause")
        if authorized and st.button("Request plan changes", key=f"request_revision_{task_id}"):
            st.session_state[pause_key] = True
        if st.session_state.get(pause_key):
            st.info("May Miru pause the plan at the next safe boundary so you can review changes?")
            allow, refuse = st.columns(2)
            if allow.button("Allow pause for revision", key=f"allow_revision_{task_id}"):
                st.session_state.pop(pause_key, None)
                _control_action(request_control, user_id, task_id, "pause_for_revision")
            if refuse.button("Keep original plan running", key=f"deny_revision_{task_id}"):
                st.session_state.pop(pause_key, None)
                st.rerun()
    elif state in {"Pausing", "Pausing for revision", "Cancelling"}:
        st.caption("Waiting for running steps to reach a safe boundary.")
    elif state in {"Paused", "Revision ready", "Interrupted"}:
        if state == "Interrupted":
            st.warning("The worker stopped. Resume will keep completed results and rerun steps without a saved outcome.")
        if st.button("Resume original plan" if state == "Revision ready" else "Resume plan",
                     key=f"resume_{task_id}"):
            _control_action(resume_plan, user_id, task_id)
    if state in {"Running", "Pausing", "Pausing for revision", "Paused", "Revision ready", "Interrupted"}:
        with st.popover("Cancel plan"):
            st.caption("In-flight steps may finish before cancellation. Saved results remain available.")
            if st.button("Confirm cancellation", key=f"cancel_confirm_{task_id}"):
                _control_action(request_control, user_id, task_id, "cancel")

    if state == "Revision ready":
        _render_revision(user_id, task_id, control, authorized)


def _render_revision(user_id: str, task_id: str, control: dict, authorized: bool) -> None:
    key = f"miru_revision_draft_{task_id}"
    revision = st.session_state.get(key)
    if revision:
        st.subheader("Review revised plan")
        _show_plan(user_id, revision, control["steps"])
        if st.button("Approve revised plan and resume", key=f"approve_revision_{task_id}", type="primary"):
            try:
                resume_plan(user_id, task_id, revised_plan=revision)
            except (ValueError, KeyError, OSError, RuntimeError) as error:
                st.error(str(error))
            else:
                del st.session_state[key]
                st.rerun()
        if st.button("Discard revision", key=f"discard_revision_{task_id}"):
            del st.session_state[key]
            st.rerun()
    elif authorized:
        with st.form(f"revision_{task_id}"):
            changes = st.text_area("Changes to pending steps", max_chars=500)
            submitted = st.form_submit_button("Draft revised plan")
        if submitted and changes.strip():
            try:
                result = draft_revision(user_id, task_id, changes)
            except (ValueError, KeyError, OSError, RuntimeError) as error:
                st.error(str(error))
            except Exception:
                st.error("The planning service could not respond.")
            else:
                if question := result.get("clarification"):
                    st.info(question)
                else:
                    st.session_state[key] = result
                    st.rerun()


@st.fragment(run_every=2)
def _render_plan_status(user_id: str, project_id: str, task_id: str, authorized: bool) -> None:
    task = get_task(task_id, user_id)
    control = read_control(user_id, task_id)
    status = control["state"] if control else task["status"]
    workspace_heading("Task details")
    with st.container(border=True, key="task_summary"):
        st.write(task["title"])
        st.caption(f"Plan status: {status}")
    if control:
        page_table(pd.DataFrame(
            [{"Subtask": TOOL_LABELS[step["operation"]],
              "Status": control["steps"].get(step["operation"], {}).get("status", "Pending")}
             for step in control["plan"]["steps"]],
            columns=["Subtask", "Status"],
        ))
        with st.expander("Current plan"):
            _show_plan(user_id, control["plan"], control["steps"])
        _render_controls(user_id, task_id, control, authorized)
    records = list_history(user_id, project_id=project_id, task_id=task_id, history_type="working")
    for record in reversed(records):
        details = record["details"]
        if record["action"] != "miru_plan_step":
            continue
        st.write(f"{TOOL_LABELS[details['operation']]} · {record['execution_status']}")
        if "reason" in details:
            st.caption(details["reason"])
        if "band_gap_ev" in details:
            st.metric("Predicted band gap", f"{details['band_gap_ev']:.4f} eV")
        if "rows" in details:
            st.caption(f"Rows: {details['rows']}")
        filename = details.get("filename", "")
        if re.fullmatch(r"miru_plan_[0-9a-f]{24}(?:_[0-9a-f]{24})?\.(csv|png)", filename):
            try:
                content = (project_storage_path(user_id, project_id) / filename).read_bytes()
            except OSError:
                st.warning("The saved output is no longer available.")
            else:
                is_chart = filename.endswith(".png")
                if is_chart:
                    st.image(content, width="stretch")
                st.download_button("Download chart" if is_chart else "Download predictions", content, filename,
                                   "image/png" if is_chart else "text/csv", key=f"miru_output_{filename}")
