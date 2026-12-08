from pathlib import Path
import inspect

import streamlit as st
from main import handle_message

from memorizer import (
    get_user_memory,
    load_memory,
    login_user,
    process_message,
    register_user,
    save_memory,
)


# ============================================================
# PAGE CONFIGURATION & CONSTANTS
# ============================================================

st.set_page_config(
    page_title="Franke",
    page_icon="🔬",
    layout="wide",
)

DATABASE_FILE = "memory_test.json"

# Configure the actual Franke repository URL here if needed.
# Example: GITHUB_REPO_URL = "https://github.com/your-account/your-repository"
GITHUB_REPO_URL = ""

ICON_PATH = Path("assets") / "Icon.png"

# Width reserved on the right side on desktop so the bottom chat composer
# does not overlap or push against a right-side selection panel.
# Adjust this value if your right-side panel is wider or narrower.
RIGHT_PANEL_WIDTH = "0rem"

TOOL_OPTIONS = [
    "Automatic",
    "Generate Graph",
    "Analyse Data",
]


# ============================================================
# SESSION STATE
# ============================================================

DEFAULT_STATE = {
    "page": "welcome",
    "messages": [],
    "user_id": None,
    "franke_error": None,
}

for key, default_value in DEFAULT_STATE.items():
    if key not in st.session_state:
        st.session_state[key] = default_value


def invoke_franke(question, student_memory=None, conversation_history=None):
    """Call main.handle_message with the context its current version supports."""

    try:
        parameters = inspect.signature(handle_message).parameters
    except (TypeError, ValueError):
        parameters = {}

    accepts_arbitrary_keywords = any(
        parameter.kind == inspect.Parameter.VAR_KEYWORD
        for parameter in parameters.values()
    )

    context = {}
    for name, value in (
        ("student_memory", student_memory),
        ("conversation_history", conversation_history),
    ):
        parameter = parameters.get(name)
        accepts_named_keyword = (
            parameter is not None
            and parameter.kind != inspect.Parameter.POSITIONAL_ONLY
        )
        if accepts_arbitrary_keywords or accepts_named_keyword:
            context[name] = value

    return handle_message(question, **context)


# ============================================================
# DATABASE
# ============================================================

database = load_memory(DATABASE_FILE)


# ============================================================
# CUSTOM CSS
# ============================================================

st.markdown(
    f"""
    <style>
    :root {{
        color-scheme: light;
        --franke-beige: #E8CDBB;
        --franke-white: #FFFFFF;
        --franke-panel: #F3E5DC;
        --franke-brown: #49372F;
        --franke-brown-hover: #382923;
        --franke-terracotta: #D4A58E;
        --franke-terracotta-hover: #C49178;
        --franke-border: #D9C5B9;
        --franke-right-panel: {RIGHT_PANEL_WIDTH};
    }}

    /* 1. Consistent warm beige background across app & chrome */
    html,
    body,
    .stApp,
    [data-testid="stAppViewContainer"],
    [data-testid="stHeader"],
    [data-testid="stBottom"] {{
        background-color: var(--franke-beige) !important;
    }}

    [data-testid="stHeader"] {{
        height: 0 !important;
        min-height: 0 !important;
        overflow: hidden !important;
        border: none !important;
    }}

    .block-container {{
        max-width: 1120px;
        padding-top: 5.5rem !important;
        padding-bottom: 3rem !important;
    }}

    /* Chat page: wider desktop area, room for bottom composer & right panel */
    .stApp.franke-chat-active .block-container {{
        max-width: none;
        padding-right: calc(var(--franke-right-panel) + 1.5rem) !important;
        padding-bottom: 8.75rem !important;
    }}

    .stApp h1,
    .stApp h2,
    .stApp h3,
    .stApp p,
    .stApp label,
    .stApp .stCaption,
    .stApp [data-testid="stMarkdownContainer"] {{
        color: var(--franke-brown) !important;
    }}

    /* 2. Fixed top-left Franke branding & top-right chat actions */
    .st-key-site_header {{
        position: fixed;
        top: 0;
        left: 0;
        right: 0;
        z-index: 999;
        width: 100%;
        box-sizing: border-box;
        padding: 0.55rem 1.5rem;
        background-color: var(--franke-beige) !important;
        border-bottom: 1px solid rgba(73, 55, 47, 0.14);
    }}

    .st-key-site_header [data-testid="stHorizontalBlock"] {{
        align-items: center;
    }}

    .franke-brand-title {{
        margin: 0 auto !important;
        font-size: 1.35rem;
        font-weight: 700;
        line-height: 1.2;
        color: var(--franke-brown) !important;
    }}

    .franke-brand-emoji {{
        font-size: 1.4rem;
        line-height: 1;
    }}

    .st-key-site_header .stButton > button,
    .st-key-site_header .stLinkButton > a {{
        min-height: 2.35rem;
        padding: 0.35rem 0.9rem;
        border-radius: 999px !important;
        font-size: 0.9rem;
        font-weight: 600 !important;
        white-space: nowrap;
    }}

    /* 3. Centered solid white cards for Welcome, Login, and Register */
    .st-key-welcome_outer,
    .st-key-login_outer,
    .st-key-register_outer {{
        box-sizing: border-box;
        width: 100%;
        margin: 1.25rem auto 0;
        padding: 2rem 2.25rem;
        background-color: var(--franke-white) !important;
        border: 1px solid var(--franke-border) !important;
        border-radius: 20px !important;
        box-shadow: 0 6px 20px rgba(73, 55, 47, 0.1) !important;
    }}

    .st-key-welcome_outer {{
        max-width: 860px;
    }}

    .st-key-login_outer,
    .st-key-register_outer {{
        max-width: 560px;
    }}

    .st-key-welcome_actions {{
        box-sizing: border-box;
        padding: 1.2rem;
        background-color: var(--franke-panel) !important;
        border: 1px solid var(--franke-border) !important;
        border-radius: 16px !important;
    }}

    /* Keep form and inputs cleanly inside the white card */
    [data-testid="stForm"] {{
        background-color: transparent !important;
        border: none !important;
        padding: 0 !important;
        margin: 0 !important;
    }}

    .stTextInput > div > div > input,
    .stNumberInput > div > div > input {{
        background-color: var(--franke-white) !important;
        color: var(--franke-brown) !important;
        -webkit-text-fill-color: var(--franke-brown) !important;
        border: 1px solid var(--franke-border) !important;
        border-radius: 10px !important;
    }}

    .stTextInput input::placeholder,
    .stNumberInput input::placeholder {{
        color: #8F7C73 !important;
        -webkit-text-fill-color: #8F7C73 !important;
        opacity: 1;
    }}

    /* Buttons: dark brown primary & terracotta secondary */
    .stButton > button,
    .stFormSubmitButton > button,
    .stLinkButton > a {{
        min-height: 44px;
        border-radius: 999px !important;
        font-weight: 600 !important;
        opacity: 1 !important;
        background-color: var(--franke-brown) !important;
        color: var(--franke-white) !important;
        border: 1px solid var(--franke-brown) !important;
    }}

    .stButton > button p,
    .stFormSubmitButton > button p,
    .stLinkButton > a p,
    .stButton > button span,
    .stFormSubmitButton > button span,
    .stLinkButton > a span {{
        color: var(--franke-white) !important;
    }}

    .stButton > button:hover,
    .stFormSubmitButton > button:hover,
    .stLinkButton > a:hover,
    .stButton > button:focus,
    .stFormSubmitButton > button:focus,
    .stLinkButton > a:focus {{
        background-color: var(--franke-brown-hover) !important;
        border-color: var(--franke-brown-hover) !important;
        color: var(--franke-white) !important;
    }}

    .stButton > button:disabled,
    .stLinkButton > a[aria-disabled="true"] {{
        background-color: #B9A79D !important;
        border-color: #B9A79D !important;
        color: var(--franke-white) !important;
        opacity: 0.85 !important;
    }}

    .stButton > button[kind="secondary"],
    .stFormSubmitButton > button[kind="secondary"],
    [data-testid="stBaseButton-secondary"] {{
        background-color: var(--franke-terracotta) !important;
        color: var(--franke-brown) !important;
        border: 1px solid var(--franke-terracotta) !important;
    }}

    .stButton > button[kind="secondary"] p,
    .stFormSubmitButton > button[kind="secondary"] p,
    [data-testid="stBaseButton-secondary"] p {{
        color: var(--franke-brown) !important;
    }}

    .stButton > button[kind="secondary"]:hover,
    .stFormSubmitButton > button[kind="secondary"]:hover,
    [data-testid="stBaseButton-secondary"]:hover {{
        background-color: var(--franke-terracotta-hover) !important;
        border-color: var(--franke-terracotta-hover) !important;
        color: var(--franke-brown) !important;
    }}

    /* 4. Chat bubbles: Franke left (white), Student right (terracotta) */
    .franke-empty-chat {{
        margin: 1rem 0 1.5rem;
        padding: 1.5rem 1.75rem;
        background-color: var(--franke-white) !important;
        border: 1px solid var(--franke-border) !important;
        border-radius: 18px;
    }}

    [class*="st-key-message_"] {{
        width: 100%;
    }}

    [class*="st-key-message_assistant_"] [data-testid="stChatMessage"] {{
        background-color: var(--franke-white) !important;
        border: 1px solid var(--franke-border) !important;
        border-radius: 18px !important;
        padding: 0.85rem 1.1rem !important;
        margin: 0 auto 0.8rem 0 !important;
        max-width: 78%;
    }}

    [class*="st-key-message_user_"] [data-testid="stChatMessage"] {{
        background-color: var(--franke-terracotta) !important;
        border: 1px solid #C6937A !important;
        border-radius: 18px !important;
        padding: 0.85rem 1.1rem !important;
        margin: 0 0 0.8rem auto !important;
        max-width: 78%;
    }}

    [data-testid="stChatMessage"] p,
    [data-testid="stChatMessage"] li,
    [data-testid="stChatMessage"] span,
    [data-testid="stChatMessage"] code {{
        color: var(--franke-brown) !important;
    }}

    /* 5. Bottom-docked composer: stays at bottom & respects right-side panel */
    .st-key-message_composer {{
        position: fixed;
        bottom: 0;
        left: 0;
        right: var(--franke-right-panel);
        width: auto;
        z-index: 998;
        box-sizing: border-box;
        padding: 0.75rem 1.5rem 1rem;
        background-color: var(--franke-beige) !important;
        border-top: 1px solid rgba(73, 55, 47, 0.14);
    }}

    .st-key-message_composer [data-testid="stForm"] {{
        width: 100%;
        margin: 0 !important;
        padding: 0.7rem 0.85rem 0.35rem !important;
        background-color: var(--franke-white) !important;
        border: 1px solid var(--franke-border) !important;
        border-radius: 18px !important;
        box-shadow: 0 4px 16px rgba(73, 55, 47, 0.08);
    }}

    .st-key-message_composer [data-testid="stHorizontalBlock"] {{
        align-items: center;
        gap: 0.6rem;
    }}

    .st-key-message_composer .stTextInput > div > div > input {{
        min-height: 2.85rem;
        border-radius: 12px !important;
    }}

    .st-key-message_composer [data-baseweb="select"] > div {{
        min-height: 2.85rem;
        background-color: var(--franke-white) !important;
        color: var(--franke-brown) !important;
        border: 1px solid var(--franke-border) !important;
        border-radius: 12px !important;
    }}

    .st-key-message_composer [data-baseweb="select"] span,
    .st-key-message_composer [data-baseweb="select"] svg {{
        color: var(--franke-brown) !important;
        fill: var(--franke-brown) !important;
    }}

    [data-baseweb="popover"] ul,
    [data-baseweb="popover"] li {{
        background-color: var(--franke-white) !important;
        color: var(--franke-brown) !important;
    }}

    [data-baseweb="popover"] li:hover {{
        background-color: var(--franke-panel) !important;
    }}

    /* Send button: #49372F background with crisp white text */
    .st-key-message_composer .stFormSubmitButton > button {{
        min-width: 5.2rem;
        min-height: 2.85rem;
        border-radius: 12px !important;
        background-color: #49372F !important;
        color: #FFFFFF !important;
        border: 1px solid #49372F !important;
    }}

    .st-key-message_composer .stFormSubmitButton > button p,
    .st-key-message_composer .stFormSubmitButton > button span {{
        color: #FFFFFF !important;
    }}

    .st-key-message_composer .stFormSubmitButton > button:hover,
    .st-key-message_composer .stFormSubmitButton > button:focus {{
        background-color: #382923 !important;
        border-color: #382923 !important;
        color: #FFFFFF !important;
    }}

    .stAlert {{
        border-radius: 12px !important;
    }}

    @media (max-width: 900px) {{
        .block-container {{
            padding-top: 5.5rem !important;
            padding-left: 1rem !important;
            padding-right: 1rem !important;
        }}

        .stApp.franke-chat-active .block-container {{
            padding-right: 1rem !important;
            padding-bottom: 9.5rem !important;
        }}

        .st-key-site_header {{
            padding: 0.5rem 0.9rem;
        }}

        .st-key-welcome_outer,
        .st-key-login_outer,
        .st-key-register_outer {{
            padding: 1.35rem;
            margin-top: 0.75rem;
        }}

        [class*="st-key-message_assistant_"] [data-testid="stChatMessage"],
        [class*="st-key-message_user_"] [data-testid="stChatMessage"] {{
            max-width: 94%;
        }}

        .st-key-message_composer {{
            right: 0;
            width: 100%;
            padding: 0.65rem 0.9rem 0.85rem;
        }}

        .st-key-message_composer .stFormSubmitButton > button {{
            min-width: 100%;
        }}
    }}
    </style>
    """,
    unsafe_allow_html=True,
)


# ============================================================
# HEADER & MESSAGE RENDERERS
# ============================================================

def render_header(show_chat_actions=False):
    """Render the fixed Franke brand header across all pages."""

    with st.container(key="site_header"):
        if show_chat_actions:
            brand_col, spacer_col, github_col, logout_col = st.columns(
                [3.0, 5.2, 1.3, 1.3],
                vertical_alignment="center",
            )
        else:
            brand_col, spacer_col = st.columns(
                [4.0, 8.0],
                vertical_alignment="center",
            )

        with brand_col:
            icon_slot, name_slot = st.columns([0.45, 2.55], vertical_alignment="center")
            with icon_slot:
                if ICON_PATH.exists():
                    st.image(str(ICON_PATH), width=36)
                else:
                    st.markdown("<span class='franke-brand-emoji'>🔬</span>", unsafe_allow_html=True)
            with name_slot:
                st.markdown("<div class='franke-brand-title'>Franke</div>", unsafe_allow_html=True)

        with spacer_col:
            st.empty()

        if show_chat_actions:
            with github_col:
                if GITHUB_REPO_URL.startswith("https://"):
                    st.link_button(
                        "GitHub",
                        GITHUB_REPO_URL,
                        use_container_width=True,
                    )
                else:
                    st.button(
                        "GitHub",
                        disabled=True,
                        use_container_width=True,
                        key="header_github_disabled",
                        help="Set GITHUB_REPO_URL at the top of web_app.py to enable the repository link.",
                    )

            with logout_col:
                if st.button("Logout", use_container_width=True, key="header_logout"):
                    st.session_state.user_id = None
                    st.session_state.messages = []
                    st.session_state.franke_error = None
                    st.session_state.page = "welcome"
                    st.rerun()


def render_message(message, index):
    """Render one chat message with Franke on the left and the student on the right."""

    role = message.get("role", "assistant")
    content = message.get("content", "")

    if role not in {"user", "assistant"}:
        role = "assistant"

    container_key = f"message_{role}_{index}"
    avatar = (str(ICON_PATH) if ICON_PATH.exists() else "🔬") if role == "assistant" else "👤"

    with st.container(key=container_key):
        with st.chat_message(role, avatar=avatar):
            st.markdown(content)


# ============================================================
# SYNC BODY CLASS FOR PAGE-SPECIFIC LAYOUT
# ============================================================

if st.session_state.page == "chat":
    st.markdown(
        """
        <script>
        (function() {
            const appEl = window.parent.document.querySelector('.stApp') || document.querySelector('.stApp');
            if (appEl) {
                appEl.classList.add('franke-chat-active');
            }
        })();
        </script>
        """,
        unsafe_allow_html=True,
    )
else:
    st.markdown(
        """
        <script>
        (function() {
            const appEl = window.parent.document.querySelector('.stApp') || document.querySelector('.stApp');
            if (appEl) {
                appEl.classList.remove('franke-chat-active');
            }
        })();
        </script>
        """,
        unsafe_allow_html=True,
    )


# ============================================================
# SHARED HEADER
# ============================================================

render_header(show_chat_actions=(st.session_state.page == "chat"))


# ============================================================
# WELCOME PAGE
# ============================================================

if st.session_state.page == "welcome":

    with st.container(key="welcome_outer"):
        icon_col, text_col = st.columns(
            [1, 2.5],
            vertical_alignment="center",
        )

        with icon_col:
            if ICON_PATH.exists():
                st.image(str(ICON_PATH), width=140)
            else:
                st.markdown("## 🔬")

        with text_col:
            st.title("Franke")
            st.markdown(
                "Your best companion on your journey  \n"
                "into the world of semiconductors."
            )

        st.write("")

        with st.container(key="welcome_actions"):
            if st.button(
                "Login",
                type="primary",
                use_container_width=True,
                key="welcome_login",
            ):
                st.session_state.page = "login"
                st.rerun()

            if st.button(
                "Register",
                type="secondary",
                use_container_width=True,
                key="welcome_register",
            ):
                st.session_state.page = "register"
                st.rerun()


# ============================================================
# LOGIN PAGE
# ============================================================

elif st.session_state.page == "login":

    with st.container(key="login_outer"):
        st.title("Login")
        st.caption("Welcome back to Franke.")

        with st.form("login_form"):
            username = st.text_input("Username")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Login", use_container_width=True)

        if submitted:
            user_id = login_user(
                database,
                username.strip(),
                password,
            )

            if user_id:
                st.session_state.user_id = user_id
                st.session_state.messages = []
                st.session_state.page = "chat"
                st.rerun()
            else:
                st.error("Incorrect username or password.")

        if st.button("← Back", use_container_width=True, key="login_back"):
            st.session_state.page = "welcome"
            st.rerun()


# ============================================================
# REGISTER PAGE
# ============================================================

elif st.session_state.page == "register":

    with st.container(key="register_outer"):
        st.title("Create your account")
        st.caption("Start your learning journey.")

        with st.form("register_form"):
            username = st.text_input("Username")
            password = st.text_input("Password", type="password")
            confirm_password = st.text_input("Confirm password", type="password")
            submitted = st.form_submit_button("Create account", use_container_width=True)

        if submitted:
            clean_username = username.strip()

            if not clean_username or not password or not confirm_password:
                st.error("Please fill in all fields.")
            elif password != confirm_password:
                st.error("Passwords do not match.")
            else:
                user_id = register_user(
                    database,
                    clean_username,
                    password,
                )

                if user_id:
                    save_memory(database, DATABASE_FILE)
                    st.session_state.user_id = user_id
                    st.session_state.messages = []
                    st.session_state.page = "chat"
                    st.rerun()
                else:
                    st.error("Username may already be taken.")

        if st.button("← Back", use_container_width=True, key="register_back"):
            st.session_state.page = "welcome"
            st.rerun()


# ============================================================
# CHAT PAGE
# ============================================================

elif st.session_state.page == "chat":

    user_id = st.session_state.user_id
    memory = get_user_memory(database, user_id)

    if memory is None:
        st.error("Account not found. Please log in again.")
        st.session_state.user_id = None
        st.session_state.messages = []
        st.session_state.page = "welcome"
        st.rerun()

    st.caption("Your personal learning companion.")

    with st.container():
        if st.session_state.messages:
            for index, message in enumerate(st.session_state.messages):
                render_message(message, index)
        else:
            st.markdown(
                "<div class='franke-empty-chat'>"
                "<p style='margin:0 0 0.35rem 0; font-weight:600;'>No messages yet.</p>"
                "<p style='margin:0; font-size:0.95rem;'>"
                "Ask a semiconductor question below to start your session with Franke."
                "</p>"
                "</div>",
                unsafe_allow_html=True,
            )

    if st.session_state.franke_error:
        st.error(f"Franke error: {st.session_state.franke_error}")

    # Bottom-docked composer: text input on left, tool dropdown middle, send on right.
    with st.container(key="message_composer"):
        with st.form("message_form", clear_on_submit=True):
            input_col, tool_col, send_col = st.columns(
                [6.4, 2.1, 1.1],
                vertical_alignment="center",
            )

            with input_col:
                prompt = st.text_input(
                    "Message",
                    placeholder="Ask Franke something...",
                    label_visibility="collapsed",
                )

            with tool_col:
                selected_tool = st.selectbox(
                    "Tool selector",
                    options=TOOL_OPTIONS,
                    index=0,
                    label_visibility="collapsed",
                )

            with send_col:
                submitted = st.form_submit_button(
                    "Send",
                    use_container_width=True,
                )

    if submitted and prompt.strip():

        clean_prompt = prompt.strip()
        st.session_state.franke_error = None

        st.session_state.messages.append(
            {
                "role": "user",
                "content": clean_prompt,
            }
        )

        # "Generate Graph" and "Analyse Data" currently pass the selected intent
        # to learning_func(request_for_franke) until separate tool handlers exist.
        if selected_tool == "Automatic":
            request_for_franke = clean_prompt
        else:
            request_for_franke = (
                f"Student-selected intent: {selected_tool}\n"
                f"Student's request: {clean_prompt}"
            )

        with st.spinner("Franke is thinking..."):
            try:
                result = invoke_franke(
                    request_for_franke,
                    student_memory=memory,
                    conversation_history=st.session_state.messages[:-1],
                )

                if isinstance(result, dict):
                    answer = result.get("explanation", str(result))
                else:
                    answer = str(result)

                if not answer.strip():
                    answer = "I couldn't generate an explanation. Please try again."

            except Exception as error:
                answer = (
                    "An error occurred while generating a response. "
                    "Please try again later."
                )
                st.session_state.franke_error = (
                    f"{type(error).__name__}: {error}"
                )

        st.session_state.messages.append(
            {
                "role": "assistant",
                "content": answer,
            }
        )

        try:
            memory = process_message(memory, clean_prompt)
            save_memory(database, DATABASE_FILE)
        except Exception as error:
            st.warning(f"Memory update failed: {error}")

        st.rerun()

    elif submitted and not prompt.strip():
        st.warning("Please type a message before sending.")
        
