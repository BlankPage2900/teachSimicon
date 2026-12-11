import os
from base64 import b64encode
from pathlib import Path

import streamlit as st
from blankpage_shared.accounts import edit_accounts, get_user_memory, load_memory, login_user, register_user
from blank_page_ui import surface_message, workspace_sidebar, workspace_heading


# ============================================================
# PAGE CONFIGURATION & CONSTANTS
# ============================================================

BRAND_NAME = "空白 Blank Page"
WELCOME_SLOGAN = "一个平台，一片天空，一张白纸。"
BRAND_SLOGAN = WELCOME_SLOGAN

st.set_page_config(
    page_title=BRAND_NAME,
    layout="wide",
)

DATABASE_FILE = os.environ.get("FRANKE_ACCOUNT_DB", "memory_test.json")

# Configure the actual Frank repository URL here if needed.
# Example: GITHUB_REPO_URL = "https://github.com/your-account/your-repository"
GITHUB_REPO_URL = ""


# ============================================================
# SESSION STATE
# ============================================================

DEFAULT_STATE = {
    "page": "welcome",
    "messages": [],
    "user_id": None,
}

for key, default_value in DEFAULT_STATE.items():
    if key not in st.session_state:
        st.session_state[key] = default_value


# ============================================================
# DATABASE
# ============================================================

database = load_memory(DATABASE_FILE)


# ============================================================
# CUSTOM CSS
# ============================================================

ASSETS = Path(__file__).with_name("assets")
st.html(ASSETS / "blank-page.css")
settings_icon = ASSETS / "blank-page-settings.svg"
if settings_icon.is_file():
    icon_data = b64encode(settings_icon.read_bytes()).decode("ascii")
    st.html(f"""<style>
    .st-key-open_settings button {{ min-width: 44px; padding: 0; }}
    .st-key-open_settings button p {{
        position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%);
    }}
    .st-key-open_settings button::before {{
        content: ""; display: block; width: 22px; height: 22px;
        background: url("data:image/svg+xml;base64,{icon_data}") center / contain no-repeat;
    }}
    </style>""")


# HEADER & MESSAGE RENDERERS
# ============================================================

def enter_frank(user_id):
    st.session_state.user_id = user_id
    st.session_state.messages = []
    st.session_state[f"frank_saved_mode_{user_id}"] = "Conversation Mode"
    st.session_state.pop(f"frank_mode_{user_id}", None)
    st.session_state.pop(f"frank_nav_{user_id}_chat", None)
    st.session_state.page = "chat"
    st.rerun()


def open_register():
    for key in ("register_username", "register_password", "register_confirm", "register_agreed"):
        st.session_state.pop(key, None)
    st.session_state.page = "register"


@st.dialog("Terms & Conditions", on_dismiss="rerun")
def show_terms():
    with st.container(key="terms_dialog"):
        st.write("The Terms & Conditions will be added here.")
        if st.button("Close", key="close_terms"):
            st.rerun()


@st.dialog("Enable Creator Mode?", on_dismiss="rerun")
def confirm_creator_mode():
    from engineering_mode import open_miru

    with st.container(key="creator_confirmation"):
        st.write("Switch to Miru’s workspace to use the Creator Mode tools.")
        cancel, confirm = st.columns(2)
        if cancel.button("Cancel", width="stretch", key="cancel_creator"):
            st.rerun()
        if confirm.button("Confirm", width="stretch", type="primary", key="confirm_creator"):
            open_miru(st.session_state.user_id)
            st.rerun()
        st.html(
            """<script>
            requestAnimationFrame(() => {
                document.querySelector('.st-key-cancel_creator button')?.focus();
            });
            </script>""",
            unsafe_allow_javascript=True,
        )


def render_header(page):
    preferences = page in {"settings", "account"}
    creator = page == "engineering_mode"
    authenticated = page not in {"login", "register"}
    user_id = st.session_state.user_id
    mode = st.session_state.get(f"frank_saved_mode_{user_id}", "Conversation Mode")
    if page == "chat":
        mode = st.session_state.get(f"frank_nav_{user_id}_chat", mode)
    context = "Miru / Creator Mode" if creator else f"Frank / {mode}"
    if page == "learning_magazine":
        context = "Frank / Learning resources"

    with st.container(key="platform_header"):
        brand, actions = st.columns([5, 4], vertical_alignment="center")
        with brand:
            with st.container(key="brand_home"):
                if st.button(BRAND_NAME, key="header_home"):
                    st.session_state.page = "chat" if authenticated else "welcome"
                    st.rerun()
                st.html(f'<span class="brand-slogan" lang="zh-Hans">{BRAND_SLOGAN}</span>')
            if authenticated and not preferences:
                st.html(f'<span class="workspace-context">{context}</span>')
        if not authenticated:
            return
        with actions:
            mode_action, settings, account = st.columns([2.6, 1, 1.15], vertical_alignment="center")
            with mode_action:
                if creator:
                    if st.button("Back to Learning Mode", key="header_back_frank"):
                        from engineer_workspace import leave_workspace
                        leave_workspace(user_id)
                        st.session_state.page = "chat"
                        st.rerun()
                elif not preferences and st.button("Creator Mode", key="open_engineering_mode"):
                    confirm_creator_mode()
            if settings.button("Settings", key="open_settings", disabled=page == "settings"):
                if not preferences:
                    st.session_state.settings_source = page
                st.session_state.page = "settings"
                st.rerun()
            if account.button("Account", key="open_account", disabled=page == "account"):
                if not preferences:
                    st.session_state.settings_source = page
                st.session_state.page = "account"
                st.rerun()


def render_preferences(page, user_id, username):
    with st.sidebar:
        with st.container(key="preferences_navigation"):
            for destination in ("settings", "account"):
                if st.button(destination.title(), key=f"preferences_{destination}", width="stretch",
                             type="primary" if destination == page else "secondary"):
                    st.session_state.page = destination
                    st.rerun()

    with st.container(key="preferences_content"):
        workspace_heading(page.title())
        if page == "settings":
            st.subheader("Workspace")
            label, action = st.columns([3, 1], vertical_alignment="center")
            label.write("Learning Mode")
            if action.button("Open Frank", key="settings_open_frank", width="stretch"):
                st.session_state[f"frank_saved_mode_{user_id}"] = "Learning Mode"
                st.session_state.pop(f"frank_mode_{user_id}", None)
                st.session_state.pop(f"frank_nav_{user_id}_chat", None)
                st.session_state.page = "chat"
                st.rerun()
            st.divider()
            label, action = st.columns([3, 1], vertical_alignment="center")
            label.write("Creator Mode")
            if action.button("Open Miru", key="settings_open_miru", width="stretch"):
                confirm_creator_mode()
            st.divider()
            label, action = st.columns([3, 1], vertical_alignment="center")
            label.write("Account")
            if action.button("Open account", key="settings_open_account", width="stretch"):
                st.session_state.page = "account"
                st.rerun()
        else:
            st.subheader("Profile")
            st.text_input("Username", value=username, disabled=True)
            st.divider()
            st.subheader("Session")
            if GITHUB_REPO_URL.startswith("https://"):
                st.link_button("GitHub", GITHUB_REPO_URL)
            if st.button("Logout", key="header_logout"):
                st.session_state.user_id = None
                st.session_state.messages = []
                st.session_state.pop("settings_source", None)
                st.session_state.page = "welcome"
                st.rerun()
        if st.button("Back", key="settings_back"):
            st.session_state.page = st.session_state.pop("settings_source", "chat")
            st.rerun()


def render_message(message, index):
    """Render Markdown using the presentation for the active Frank mode."""

    role = message.get("role", "assistant")
    content = message.get("content", "")

    if role not in {"user", "assistant"}:
        role = "assistant"

    surface_message(role, "You" if role == "user" else "Frank", content, index)


# ============================================================
# SHARED HEADER
# ============================================================

if st.session_state.page != "welcome":
    render_header(st.session_state.page)


# ============================================================
# WELCOME PAGE
# ============================================================

if st.session_state.page == "welcome":

    with st.container(key="welcome_outer"):
        st.markdown(
            "<section class='welcome-hero' aria-labelledby='welcome-brand'>"
            "<h1 id='welcome-brand'><span lang='zh-Hans'>空白</span> Blank Page</h1>"
            f"<p lang='zh-Hans'>{WELCOME_SLOGAN}</p>"
            "</section>",
            unsafe_allow_html=True,
        )
        with st.container(key="welcome_actions"):
            register, login = st.columns(2)
            register.button("Register", width="stretch", key="welcome_register", on_click=open_register)
            if login.button("Login", width="stretch", key="welcome_login"):
                st.session_state.page = "login"
                st.rerun()


# ============================================================
# LOGIN PAGE
# ============================================================

elif st.session_state.page == "login":

    with st.container(key="login_outer"):
        st.title("Log in")
        st.caption(BRAND_NAME)

        with st.form("login_form"):
            username = st.text_input("Username", placeholder="Enter username")
            password = st.text_input("Password", type="password", placeholder="Enter password")
            submitted = st.form_submit_button("Login", type="primary", use_container_width=True)

        if submitted:
            user_id = login_user(
                database,
                username.strip(),
                password,
            )

            if user_id:
                enter_frank(user_id)
            else:
                st.error("Incorrect username or password.")

        st.button("Register", width="stretch", key="login_register", on_click=open_register)
        if st.button("← Back", use_container_width=True, key="login_back"):
            st.session_state.page = "welcome"
            st.rerun()


# ============================================================
# REGISTER PAGE
# ============================================================

elif st.session_state.page == "register":

    with st.container(key="register_outer"):
        st.title("Create your account")
        st.caption(BRAND_NAME)

        username = st.text_input("Username", key="register_username", placeholder="Enter username")
        password = st.text_input("Password", type="password", key="register_password", placeholder="Enter password")
        confirm_password = st.text_input("Confirm password", type="password", key="register_confirm",
                                         placeholder="Re-enter password")
        with st.container(key="register_terms"):
            if st.button("Terms & Conditions", type="tertiary", key="open_terms"):
                show_terms()
            agreed = st.checkbox("I have read and agree to the Terms & Conditions.", key="register_agreed")
        submitted = st.button("Create Account", type="primary", width="stretch",
                              key="register_submit", disabled=not agreed)
        # The checkbox updates immediately outside a Streamlit form. Route Enter
        # through the same native button after the text widget commits its value.
        st.html(
            """<script>
            (() => {
                const registration = document.querySelector('.st-key-register_outer');
                if (!registration || registration.dataset.enterToSubmit) return;
                registration.dataset.enterToSubmit = 'true';
                registration.addEventListener('keydown', (event) => {
                    if (event.key !== 'Enter' || event.isComposing || event.repeat ||
                        !event.target.matches('.stTextInput input')) return;
                    requestAnimationFrame(() => {
                        registration.querySelector('.st-key-register_submit button:enabled')?.click();
                    });
                });
            })();
            </script>""",
            unsafe_allow_javascript=True,
        )

        if submitted and st.session_state.register_agreed:
            clean_username = username.strip()

            if not clean_username or not password or not confirm_password:
                st.error("Please fill in all fields.")
            elif password != confirm_password:
                st.error("Passwords do not match.")
            else:
                with edit_accounts(DATABASE_FILE) as accounts:
                    user_id = register_user(accounts, clean_username, password)

                if user_id:
                    enter_frank(user_id)
                else:
                    st.error("Username may already be taken.")

        if st.button("Login", width="stretch", key="register_login"):
            st.session_state.page = "login"
            st.rerun()
        if st.button("← Back", use_container_width=True, key="register_back"):
            st.session_state.page = "welcome"
            st.rerun()


# ============================================================
# CHAT PAGE
# ============================================================

elif st.session_state.page in {"chat", "learning_magazine", "settings", "account"}:

    user_id = st.session_state.user_id
    memory = get_user_memory(database, user_id)

    if memory is None:
        st.error("Account not found. Please log in again.")
        st.session_state.user_id = None
        st.session_state.messages = []
        st.session_state.page = "welcome"
        st.rerun()

    if st.session_state.page in {"settings", "account"}:
        render_preferences(st.session_state.page, user_id, memory["username"])
    else:
        from learning_ui import render_frank, render_frank_navigation, render_fun_fact_magazine

        with workspace_sidebar():
            mode = render_frank_navigation(user_id, magazine=st.session_state.page == "learning_magazine")
        if st.session_state.page == "learning_magazine":
            render_fun_fact_magazine()
        else:
            render_frank(user_id, DATABASE_FILE, render_message, mode=mode)


# ============================================================
# ENGINEERING MODE
# ============================================================

elif st.session_state.page == "engineering_mode":
    from engineering_mode import render_engineering_mode

    user_id = st.session_state.user_id
    memory = get_user_memory(database, user_id) if user_id else None

    if memory is None:
        st.error("Please log in to use Engineering Mode.")
        st.session_state.user_id = None
        st.session_state.page = "welcome"
        st.rerun()

    render_engineering_mode(user_id, platform_header=True)
        
