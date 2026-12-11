"""Frank's chat modes and course navigation inside Beginner Friendly."""

import logging
import sqlite3

import streamlit as st

from blank_page_ui import workspace_heading
from learning_curriculum import CHAPTERS, COURSE_TITLE
from learning_files import graph_output_folder, graph_path
from learning_memory import is_complete, read_progress, record_understanding, select_chapter
from learning_teacher import assess_topic, learning_func


def _conversation_sidebar(user_id: str) -> None:
    archived = st.session_state.setdefault(f"frank_conversations_{user_id}", [])
    if st.sidebar.button("New Conversation", key="frank_new_conversation", width="stretch"):
        if st.session_state.messages:
            archived.append(st.session_state.messages)
        st.session_state.messages = []
        st.rerun()
    with st.sidebar.container(key="recent_conversations"):
        st.caption("Recent conversations")
        if not archived:
            st.caption("Past conversations from this session will appear here.")
        for index, messages in enumerate(archived):
            title = next((message["content"] for message in messages if message["role"] == "user"), "Conversation")
            if st.button(title[:45], key=f"frank_open_conversation_{index}", type="tertiary", width="stretch"):
                previous = archived.pop(index)
                if st.session_state.messages:
                    archived.append(st.session_state.messages)
                st.session_state.messages = previous
                st.rerun()


def render_fun_fact_magazine() -> None:
    from blankpage_shared.published_content import get_learning_fun_facts, get_learning_magazines

    with st.container(key="magazine_header"):
        workspace_heading("Fun Fact Magazine", "Semiconductor articles")
    try:
        facts = get_learning_fun_facts(limit=5)
        magazines = get_learning_magazines(limit=5)
    except (OSError, sqlite3.Error):
        st.info("Published articles are temporarily unavailable.")
        facts, magazines = [], []
    else:
        if not facts and not magazines:
            st.info("No published articles yet.")
    for index, article in enumerate(magazines):
        with st.container(border=True, key=f"magazine_article_{index}"):
            st.subheader(article["title"])
            for block in article["content"]:
                st.write(block["text"])
    for index, fact in enumerate(facts):
        with st.container(border=True, key=f"magazine_fact_{index}"):
            st.subheader(fact["title"])
            st.write(fact["content"])
            st.caption(fact["source"])
    if st.button("Back to Frank", key="frank_magazine_back"):
        st.session_state.page = "chat"
        st.rerun()


def _course_sidebar(user_id: str, account_path, chapter: str, positions: dict) -> None:
    with st.sidebar.expander(COURSE_TITLE, expanded=True):
        unlocked = is_complete("prologue", positions)
        for chapter_id, (title, _, _) in CHAPTERS.items():
            locked = chapter_id != "prologue" and not unlocked
            status = " · 未解锁" if locked else " · 已完成" if is_complete(chapter_id, positions) else ""
            if st.button(title + status, key=f"frank_chapter_{chapter_id}", disabled=locked,
                         type="primary" if chapter == chapter_id else "secondary", width="stretch"):
                select_chapter(account_path, user_id, chapter_id)
                st.rerun()


def _first_lesson_turn(user_id: str, account_path, chapter: str, topic: int, messages: list) -> None:
    attempt = f"frank_lesson_attempt_{user_id}_{chapter}_{topic}"
    if st.session_state.get(attempt) and not st.button("Retry lesson", key=f"{attempt}_retry"):
        st.info("Frank couldn't open the lesson. You can retry or ask a question below.")
        return
    try:
        with st.spinner("Frank is preparing your lesson…"):
            result = learning_func("Begin teaching the current topic now.", chapter=chapter, topic_index=topic,
                                   graph_output_dir=graph_output_folder(account_path, user_id))
    except Exception as error:
        logging.getLogger(__name__).warning("Lesson start failed (%s)", type(error).__name__)
        st.session_state[attempt] = True
        st.warning("Frank couldn't open the lesson. Your progress is saved.")
    else:
        messages.append({"role": "assistant", "content": result["explanation"], "topic": topic,
                         "graphs": result.get("graphs", [])})
        st.session_state.pop(attempt, None)


def render_frank_navigation(user_id: str, *, magazine=False) -> str:
    choices = ("Conversation Mode", "Learning Mode")
    mode_key = f"frank_saved_mode_{user_id}"
    mode = st.radio("Frank mode", (*choices, "Fun Fact Magazine"),
                    index=2 if magazine else choices.index(st.session_state.get(mode_key, choices[0])),
                    key=f"frank_nav_{user_id}_{'magazine' if magazine else 'chat'}",
                    label_visibility="collapsed")
    if mode == "Fun Fact Magazine":
        if not magazine:
            st.session_state.page = "learning_magazine"
            st.rerun()
        return mode
    st.session_state[mode_key] = mode
    if magazine:
        st.session_state.pop(f"frank_nav_{user_id}_chat", None)
        st.session_state.page = "chat"
        st.rerun()
    return mode


def render_frank(user_id: str, account_path, render_message, *, mode=None) -> None:
    if mode is None:
        choices = ("Conversation Mode", "Learning Mode")
        mode_key = f"frank_saved_mode_{user_id}"
        mode = st.sidebar.radio("Frank mode", choices, index=choices.index(st.session_state.get(mode_key, choices[0])),
                                key=f"frank_mode_{user_id}")
        st.session_state[mode_key] = mode
    lesson = mode == "Learning Mode"
    chapter, topic = None, 0
    if lesson:
        chapter, positions = read_progress(account_path, user_id)
        topic = positions.get(chapter, 0)
        _course_sidebar(user_id, account_path, chapter, positions)
        with st.container(key="frank_lesson_header"):
            context = "本章已完成。你可以继续提问，或从侧栏选择开放章节。" if is_complete(chapter, positions) else CHAPTERS[chapter][2][topic]
            workspace_heading(CHAPTERS[chapter][0], context)
        messages = st.session_state.setdefault(f"frank_lesson_{user_id}_{chapter}", [])
        has_topic = any(item["role"] == "assistant" and item.get("topic") == topic for item in messages)
        if not has_topic and not is_complete(chapter, positions):
            _first_lesson_turn(user_id, account_path, chapter, topic, messages)
    else:
        _conversation_sidebar(user_id)
        messages = st.session_state.messages
        with st.container(key="frank_conversation_header"):
            workspace_heading("Conversation", "Explore a semiconductor question with Frank." if messages else
                              "What would you like to learn about semiconductors?")

    for index, message in enumerate(messages):
        render_message(message, index)
        for artifact in message.get("graphs", []):
            path = graph_path(account_path, user_id, artifact)
            if path.is_file():
                st.image(str(path), width="stretch")

    prompt = st.chat_input("Ask Frank something?", key="frank_chat_input", accept_file=False)
    if prompt and prompt.strip():
        _answer(user_id, account_path, chapter, topic, messages, prompt.strip())


def _answer(user_id, account_path, chapter, topic, messages, prompt) -> None:
    teacher_turn = next((item["content"] for item in reversed(messages)
                         if item["role"] == "assistant" and item.get("topic") == topic), None)
    advance = False
    with st.spinner("Frank is thinking…"):
        if chapter and teacher_turn and topic < len(CHAPTERS[chapter][2]):
            try:
                advance = assess_topic(chapter, topic, teacher_turn, prompt)
            except Exception as error:
                logging.getLogger(__name__).warning("Understanding check failed (%s)", type(error).__name__)
        try:
            next_topic = topic + int(advance)
            reply = learning_func(prompt, conversation_history=messages, chapter=chapter,
                                  topic_index=next_topic,
                                  graph_output_dir=graph_output_folder(account_path, user_id))
        except Exception as error:
            logging.getLogger(__name__).warning("Frank reply failed (%s)", type(error).__name__)
            st.error("Frank couldn't reply. Try again. Your progress hasn't changed.")
            return
    if advance and not record_understanding(account_path, user_id, chapter, topic):
        st.warning("Progress changed in another session. Reopen the current lesson before continuing.")
        return
    messages.extend([{"role": "user", "content": prompt},
                     {"role": "assistant", "content": reply["explanation"], "topic": next_topic,
                      "graphs": reply.get("graphs", [])}])
    st.rerun()
