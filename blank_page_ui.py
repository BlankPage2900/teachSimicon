"""Shared Blank Page presentation for Streamlit views."""

from contextlib import contextmanager

import streamlit as st


@contextmanager
def workspace_sidebar():
    compact = st.session_state.get("blank_page_compact", False)
    with st.sidebar:
        with st.container(key="blank_sidebar_compact" if compact else "blank_sidebar"):
            if st.button("Expand" if compact else "Collapse sidebar", key="blank_page_collapse", width="stretch"):
                st.session_state.blank_page_compact = not compact
                st.rerun()
            yield


def workspace_heading(title, context=None):
    with st.container(key="workspace_heading"):
        st.title(title)
        if context:
            st.caption(context)


def surface_message(role, speaker, content, index):
    with st.container(key=f"message_{role}_{index}"):
        with st.chat_message(speaker):
            st.html(f"<span class='blank-speaker'>{speaker}</span>")
            st.markdown(content)


def page_table(frame):
    """Render a read-only, horizontally scrollable table using real records."""
    st.html('<div class="blank-table" tabindex="0" aria-label="Data table">'
            + frame.to_html(index=False, border=0, escape=True) + '</div>')
