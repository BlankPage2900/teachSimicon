"""Engineering Mode page entry point, kept separate from Learning Mode."""

import hashlib

import streamlit as st

from blank_page_ui import surface_message, workspace_heading, workspace_sidebar
from engineering_executor import execute_task
from engineer_workspace import leave_workspace, render_workspace, render_workspace_restore
from engineering_store import connect


def handle_engineering_request(
    user_id: str,
    *,
    action: str | None = None,
    parameters: dict | None = None,
    question: str | None = None,
) -> dict:
    """Run a named Engineering Mode action or answer a text-only question.

    The language model is never asked to execute tools. Operational tasks must
    arrive as a named, allowlisted action and pass through engineering_executor.
    Private Memory and uploaded datasets are not added to the AI prompt.
    """
    if action:
        return execute_task(user_id, action, **(parameters or {}))
    if not question or not question.strip():
        return {"status": "error", "error": "Provide an action or an engineering question."}
    try:
        # A conversation is saved as Chatting History, not mislabeled as a
        # completed engineering operation or task.
        from engineering_executor import _call_external_tool
        from engineering_history import add_history_record

        result = _call_external_tool(user_id, "gemini_text", question.strip()[:8000], conversational=True)
        add_history_record(
            user_id, str((parameters or {}).get("project_id") or "default"),
            "Central Franke Hub", "chatting", "conversation_turn",
            task_id=(parameters or {}).get("task_id"),
            details={"engineer_message": question.strip()[:8000],
                     "franke_response": result.get("text", "")[:8000]},
        )
        result = {"status": "completed", "operation": "chat", "result": result}
        return result
    except Exception as error:
        return {"status": "error", "error_type": type(error).__name__, "error": str(error)}


def _render_miru_chat(user_id: str, user_key: str) -> None:
    from engineering_permissions import authorize_external_tool, get_permissions

    with st.container(key="miru_chat_header"):
        st.subheader("Miru（ミルー）")
    with connect() as db:
        introduced = db.execute(
            "SELECT 1 FROM engineering_creator_intro WHERE user_id=?", (user_id,)
        ).fetchone()
    if not introduced:
        _render_chat_message(
            "assistant",
            "Hi, I’m Miru. Tell me what you’re trying to figure out, and we can take it step by step. "
            "If you already have a dataset or model, open it in Workspace and we can start there.",
            0,
        )
        if st.button("Get started", key=f"creator_intro_{user_key}"):
            with connect() as db:
                db.execute("INSERT OR IGNORE INTO engineering_creator_intro VALUES (?)", (user_id,))
            st.rerun()
        return

    authorized = "gemini_text" in get_permissions(user_id)["authorized_external_tools"]
    mode_key = f"miru_mode_{user_key}"
    if mode_key not in st.session_state:
        st.session_state[mode_key] = st.session_state.get(f"miru_saved_mode_{user_key}", "Chat")
    mode = st.radio("Miru mode", ("Chat", "Task planning"), horizontal=True, key=mode_key)
    st.session_state[f"miru_saved_mode_{user_key}"] = mode
    if not authorized:
        st.caption("Enable Gemini to send the text you enter here to the configured AI service. Dataset files are kept in the Workspace.")
        if st.button("Enable Miru chat", key=f"creator_chat_enable_{user_key}"):
            try:
                authorize_external_tool(user_id, "gemini_text")
            except RuntimeError as error:
                st.error(str(error))
            else:
                st.rerun()
    if mode == "Task planning":
        from engineer_plan_ui import render_task_planning

        render_task_planning(user_id, user_key, authorized=authorized)
        return
    if not authorized:
        return

    messages = st.session_state.setdefault(f"creator_chat_{user_key}", [])
    for index, (role, content) in enumerate(messages):
        _render_chat_message(role, content, index)
    question = st.chat_input("Ask Miru about your engineering work", max_chars=8000,
                             key=f"creator_prompt_{user_key}")
    if question:
        with st.spinner("Miru is thinking…"):
            response = handle_engineering_request(user_id, question=question)
        if response["status"] == "completed":
            messages.extend([("user", question), ("assistant", response["result"]["text"])])
            st.rerun()
        st.error("Miru could not reply. Please try again.")


def _render_chat_message(role: str, content: str, index: int) -> None:
    surface_message(role, "You" if role == "user" else "Miru", content, index)


def open_miru(user_id: str) -> None:
    """Enter Miru Chat while retaining any restorable project."""
    user_key = hashlib.sha256(user_id.encode("utf-8")).hexdigest()[:12]
    st.session_state[f"creator_section_{user_key}"] = "Miru"
    st.session_state[f"miru_mode_{user_key}"] = "Chat"
    st.session_state[f"miru_saved_mode_{user_key}"] = "Chat"
    st.session_state.pop("settings_source", None)
    st.session_state.page = "engineering_mode"


def render_engineering_mode(user_id: str | None = None, *, platform_header=False) -> None:
    """Open Creator Mode in chat and keep its project Workspace accessible."""


    if not user_id:
        st.error("Sign in before using Creator Mode.")
        return
    if not platform_header and st.sidebar.button("Beginner Friendly", key="engineering_back_to_learning"):
        leave_workspace(user_id)
        st.session_state.page = "chat"
        st.rerun()

    user_key = hashlib.sha256(user_id.encode("utf-8")).hexdigest()[:12]
    navigation_key = f"creator_section_{user_key}"
    if navigation_key not in st.session_state:
        st.session_state[navigation_key] = st.session_state.get(f"creator_saved_section_{user_key}", "Miru")
    render_workspace_restore(user_id, navigation_key)
    with workspace_sidebar():
        section = st.radio("Creator Mode", ("Miru", "Workspace"), key=navigation_key,
                           format_func={"Miru": "Miru Chat", "Workspace": "Projects"}.__getitem__,
                           label_visibility="collapsed")
    st.session_state[f"creator_saved_section_{user_key}"] = section
    if section == "Miru":
        _render_miru_chat(user_id, user_key)
        return
    render_workspace(user_id, user_key)
