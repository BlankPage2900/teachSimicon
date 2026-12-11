"""Projects table with keyboard selection and the existing double-click shortcut."""

import streamlit as st


_project_directory_component = st.components.v2.component(
    name="franke_project_directory",
    html="""<div class="project-scroll">
    <table><thead><tr><th>Project</th><th>Workspace</th><th>Status</th></tr></thead>
    <tbody></tbody></table></div>""",
    css="""
    .project-scroll { overflow: auto; max-width: 920px; color: #171717; }
    table { border-collapse: collapse; width: 100%; text-align: left; }
    th, td { padding: 12px 18px; border-bottom: 1px solid #e8e8e8; }
    th { color: #575757; background: #f5f5f5; font-weight: 600; }
    tr:nth-child(even) { background: #fafafa; }
    tr:has([aria-pressed="true"]), tbody tr:hover { background: #f0f0f0; }
    td:first-child { padding: 0; }
    button {
        font: inherit; display: block; width: 100%; text-align: left; padding: 12px 18px;
        border: 0; background: transparent; color: inherit; cursor: pointer;
    }
    button:focus-visible { outline: 2px solid #171717; outline-offset: -2px; }
    """,
    js="""
    export default function ({ data, parentElement, setStateValue, setTriggerValue }) {
        const body = parentElement.querySelector("tbody");
        body.replaceChildren();
        const buttons = [];
        for (const project of data.projects) {
            const row = body.insertRow();
            const label = document.createElement("button");
            label.type = "button";
            label.textContent = project.name;
            label.setAttribute("aria-pressed", String(project.id === data.selected));
            row.insertCell().append(label);
            row.insertCell().textContent = project.workspace;
            row.insertCell().textContent = project.status;
            buttons.push(label);
            row.addEventListener("click", () => {
                for (const button of buttons) button.setAttribute("aria-pressed", String(button === label));
                setStateValue("selected", project.id);
            });
            row.addEventListener("dblclick", () => {
                setTriggerValue("open_project", {id: project.id, event: Date.now()});
            });
        }
    }
    """,
)


def render_project_directory(projects, selected, *, key):
    return _project_directory_component(
        data={"projects": projects, "selected": selected},
        default={"selected": selected},
        key=key,
        on_selected_change=lambda: None,
        on_open_project_change=lambda: None,
    )
