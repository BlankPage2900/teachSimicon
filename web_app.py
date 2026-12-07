from pathlib import Path

import streamlit as st

from memorizer import (
    get_user_memory,
    load_memory,
    login_user,
    process_message,
    register_user,
    save_memory,
)


# ============================================================
# PAGE CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="Franke",
    page_icon="🔬",
    layout="wide",
)

DATABASE_FILE = "memory_test.json"

# Add the actual Franke repository URL here before deployment.
# Example: GITHUB_REPO_URL = "https://github.com/your-account/your-repository"
GITHUB_REPO_URL = ""

ICON_PATH = Path("assets") / "Icon.png"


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

st.markdown(
    """
    <style>
    :root {
        --franke-beige: #E8CDBB;
        --franke-white: #FFFFFF;
        --franke-panel: #F3E5DC;
        --franke-brown: #49372F;
        --franke-terracotta: #D4A58E;
        --franke-border: #E8D5C9;
    }

    /* Main page background */
    .stApp,
    [data-testid="stAppViewContainer"],
    [data-testid="stHeader"] {
        background-color: var(--franke-beige) !important;
    }

    /* Leave room for the fixed brand header */
    .block-container {
        max-width: 1200px;
        padding-top: 6.5rem;
        padding-bottom: 2.5rem;
    }

    /* General text */
    .stApp h1,
    .stApp h2,
    .stApp h3,
    .stApp p,
    .stApp label,
    .stApp .stCaption {
        color: var(--franke-brown);
    }

    /* --------------------------------------------------------
       FIXED BRAND HEADER
       -------------------------------------------------------- */

    .st-key-site_header {
        position: fixed;
        top: 0;
        left: 0;
        right: 0;
        z-index: 999;
        width: 100%;
        box-sizing: border-box;
        padding: 0.55rem 2rem;
        background: var(--franke-beige);
        border-bottom: 1px solid rgba(73, 55, 47, 0.12);
    }

    .st-key-site_header [data-testid="stHorizontalBlock"] {
        align-items: center;
    }

    .st-key-site_header [data-testid="stImage"] {
        margin-bottom: 0;
    }

    .st-key-site_header h3 {
        margin: 0;
        padding: 0;
        color: var(--franke-brown) !important;
    }

    .st-key-site_header .stButton > button,
    .st-key-site_header .stLinkButton > a {
        min-height: 2.4rem;
        border-radius: 999px;
        font-weight: 600;
    }

    /* --------------------------------------------------------
       WELCOME PAGE CARDS
       -------------------------------------------------------- */

    [data-testid="stVerticalBlockBorderWrapper"]:has(.st-key-welcome_outer) {
        background: var(--franke-white) !important;
        border: 2px solid var(--franke-white) !important;
        border-radius: 24px !important;
        padding: 2rem !important;
        box-shadow: 0 4px 16px rgba(73, 55, 47, 0.08) !important;
    }

    [data-testid="stVerticalBlockBorderWrapper"]:has(.st-key-welcome_inner) {
        background: var(--franke-panel) !important;
        border: 2px solid var(--franke-border) !important;
        border-radius: 18px !important;
        padding: 1.25rem !important;
        box-shadow: none !important;
    }

    .st-key-welcome_outer {
        background: var(--franke-white) !important;
        border-radius: 24px !important;
    }

    .st-key-welcome_inner {
        background: var(--franke-panel) !important;
        border-radius: 18px !important;
    }

    /* --------------------------------------------------------
       LOGIN AND REGISTER CARDS
       -------------------------------------------------------- */

    [data-testid="stVerticalBlockBorderWrapper"]:has(.st-key-login_outer),
    [data-testid="stVerticalBlockBorderWrapper"]:has(.st-key-register_outer) {
        background: var(--franke-white) !important;
        border: 2px solid var(--franke-white) !important;
        border-radius: 24px !important;
        padding: 2rem !important;
        box-shadow: 0 4px 16px rgba(73, 55, 47, 0.08) !important;
    }

    /* Forms must not create a second panel inside the white card */
    [data-testid="stForm"] {
        background: transparent !important;
        border: none !important;
        padding: 0 !important;
    }

    /* Input fields */
    .stTextInput input {
        background: var(--franke-white) !important;
        color: var(--franke-brown) !important;
        border: 1px solid #D9C5B9 !important;
        border-radius: 9px !important;
    }

    .stTextInput input::placeholder {
        color: #9B8980 !important;
    }

    /* Buttons */
    .stButton > button,
    .stFormSubmitButton > button,
    .stLinkButton > a {
        min-height: 44px;
        border-radius: 999px !important;
        font-weight: 600 !important;
        opacity: 1 !important;
    }

    .stButton > button[kind="primary"],
    .stFormSubmitButton > button,
    [data-testid="stBaseButton-primary"] {
        background: var(--franke-brown) !important;
        color: var(--franke-white) !important;
        border: 1px solid var(--franke-brown) !important;
    }

    .stButton > button[kind="secondary"],
    [data-testid="stBaseButton-secondary"] {
        background: var(--franke-terracotta) !important;
        color: var(--franke-brown) !important;
        border: 1px solid var(--franke-terracotta) !important;
    }

    .stButton > button[kind="primary"]:hover,
    .stFormSubmitButton > button:hover {
        background: #3D2D27 !important;
        border-color: #3D2D27 !important;
        color: var(--franke-white) !important;
    }

    .stButton > button[kind="secondary"]:hover {
        background: #C9957C !important;
        border-color: #C9957C !important;
        color: var(--franke-brown) !important;
    }

    /* --------------------------------------------------------
       CHAT MESSAGE BUBBLES
       -------------------------------------------------------- */

    [data-testid="stChatMessage"] {
        border-radius: 18px !important;
        padding: 0.8rem 1rem !important;
        margin-bottom: 0.7rem !important;
        max-width: 86%;
    }

    /* Franke on the left */
    [class*="st-key-message_assistant_"] [data-testid="stChatMessage"] {
        margin-right: auto !important;
        margin-left: 0 !important;
        background: var(--franke-white) !important;
    }

    /* Student on the right */
    [class*="st-key-message_user_"] [data-testid="stChatMessage"] {
        margin-left: auto !important;
        margin-right: 0 !important;
        background: var(--franke-terracotta) !important;
        flex-direction: row-reverse !important;
    }

    /* Make text readable inside both bubble types */
    [data-testid="stChatMessage"] p,
    [data-testid="stChatMessage"] li {
        color: var(--franke-brown) !important;
    }

    /* Composer */
    .st-key-message_composer {
        background: var(--franke-white);
        border: 1px solid var(--franke-border);
        border-radius: 18px;
        padding: 0.65rem 0.8rem 0.2rem;
        box-shadow: 0 3px 12px rgba(73, 55, 47, 0.06);
    }

    .st-key-message_composer [data-testid="stHorizontalBlock"] {
        align-items: end;
    }

    .st-key-message_composer .stTextInput input,
    .st-key-message_composer [data-baseweb="select"] > div {
        border-radius: 12px !important;
        min-height: 2.7rem;
    }

    .st-key-message_composer .stTextInput input {
        border: 1px solid var(--franke-border) !important;
    }

    .st-key-message_composer .stFormSubmitButton button {
        min-width: 2.8rem;
        min-height: 2.7rem;
        border-radius: 12px !important;
    }

    /* Alerts */
    .stAlert {
        border-radius: 12px !important;
    }

    /* Responsive adjustments */
    @media (max-width: 700px) {
        .block-container {
            padding-top: 5.5rem;
            padding-left: 1rem;
            padding-right: 1rem;
        }

        .st-key-site_header {
            padding-left: 0.8rem;
            padding-right: 0.8rem;
        }

        [data-testid="stChatMessage"] {
            max-width: 96%;
        }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ============================================================
# HEADER
# ============================================================

def render_header(show_chat_actions=False):
    """Render the fixed Franke brand header on every page."""

    with st.container(key="site_header"):
        brand_col, spacer_col, github_col, logout_col = st.columns(
            [3.2, 5.0, 1.2, 1.2],
            vertical_alignment="center",
        )

        with brand_col:
            icon_col, name_col = st.columns([0.55, 2.4], vertical_alignment="center")

            with icon_col:
                if ICON_PATH.exists():
                    st.image(str(ICON_PATH), width=38)
                else:
                    st.markdown("🔬")

            with name_col:
                st.markdown(
                    "<h3 style='margin:0; padding-top:4px;'>Franke</h3>",
                    unsafe_allow_html=True,
                )

        with spacer_col:
            st.write("")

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
                        help="Add the Franke repository URL to GITHUB_REPO_URL.",
                    )

            with logout_col:
                if st.button("Logout", use_container_width=True):
                    st.session_state.user_id = None
                    st.session_state.messages = []
                    st.session_state.page = "welcome"
                    st.rerun()


# ============================================================
# MESSAGE DISPLAY
# ============================================================

def render_message(message, index):
    """Render one chat message with the correct avatar and alignment."""

    role = message.get("role", "assistant")
    content = message.get("content", "")

    if role not in {"user", "assistant"}:
        role = "assistant"

    container_key = f"message_{role}_{index}"

    with st.container(key=container_key):
        if role == "assistant":
            avatar = str(ICON_PATH) if ICON_PATH.exists() else "🔬"
        else:
            avatar = "👤"

        with st.chat_message(role, avatar=avatar):
            st.markdown(content)


# ============================================================
# HEADER IS SHARED BY ALL PAGES
# ============================================================

render_header(show_chat_actions=(st.session_state.page == "chat"))


# ============================================================
# WELCOME PAGE
# ============================================================

if st.session_state.page == "welcome":

    st.write("")
    st.write("")

    left_col, center_col, right_col = st.columns([1, 3, 1])

    with center_col:
        with st.container(border=True, key="welcome_outer"):

            icon_col, text_col = st.columns(
                [1, 2.5],
                vertical_alignment="center",
            )

            with icon_col:
                if ICON_PATH.exists():
                    st.image(str(ICON_PATH), width=145)
                else:
                    st.markdown("## 🔬")

            with text_col:
                st.title("Franke")
                st.markdown(
                    "Your best companion on your journey  \n"
                    "into the world of semiconductors."
                )

            st.write("")

            with st.container(border=True, key="welcome_inner"):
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

    st.write("")
    left_col, center_col, right_col = st.columns([1, 1.5, 1])

    with center_col:
        with st.container(border=True, key="login_outer"):
            st.title("Login")
            st.caption("Welcome back to Franke.")

            with st.form("login_form"):
                username = st.text_input("Username")
                password = st.text_input("Password", type="password")

                submitted = st.form_submit_button(
                    "Login",
                    use_container_width=True,
                )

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

            if st.button("← Back", use_container_width=True):
                st.session_state.page = "welcome"
                st.rerun()


# ============================================================
# REGISTER PAGE
# ============================================================

elif st.session_state.page == "register":

    st.write("")
    left_col, center_col, right_col = st.columns([1, 1.5, 1])

    with center_col:
        with st.container(border=True, key="register_outer"):
            st.title("Create your account")
            st.caption("Start your learning journey.")

            with st.form("register_form"):
                username = st.text_input("Username")
                password = st.text_input("Password", type="password")
                confirm_password = st.text_input(
                    "Confirm password",
                    type="password",
                )

                submitted = st.form_submit_button(
                    "Create account",
                    use_container_width=True,
                )

            if submitted:
                username = username.strip()

                if not username or not password or not confirm_password:
                    st.error("Please fill in all fields.")

                elif password != confirm_password:
                    st.error("Passwords do not match.")

                else:
                    user_id = register_user(
                        database,
                        username,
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

            if st.button("← Back", use_container_width=True):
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

    # Existing conversation
    for index, message in enumerate(st.session_state.messages):
        render_message(message, index)

    # The dropdown is a UI-level intent selector.
    # "Generate Graph" and "Analyse Data" are currently intent labels:
    # their dedicated function routing must be connected in talker.py
    # before they can trigger separate scientific tools.
    with st.container(key="message_composer"):
        with st.form("message_form", clear_on_submit=True):
            input_col, tool_col, send_col = st.columns(
                [6.4, 2.0, 0.8],
                vertical_alignment="bottom",
            )

            with input_col:
                prompt = st.text_input(
                    "Message",
                    placeholder="Ask Franke something...",
                    label_visibility="collapsed",
                )

            with tool_col:
                selected_tool = st.selectbox(
                    "Choose a tool",
                    options=[
                        "Automatic",
                        "Generate Graph",
                        "Analyse Data",
                    ],
                    index=0,
                    label_visibility="collapsed",
                )

            with send_col:
                submitted = st.form_submit_button(
                    "➤",
                    use_container_width=True,
                )

    if submitted and prompt.strip():

        clean_prompt = prompt.strip()

        # Keep the student's original message for memory extraction.
        st.session_state.messages.append(
            {
                "role": "user",
                "content": clean_prompt,
            }
        )

        # Tell the existing teaching function which response intent
        # the student selected. Dedicated graph/data execution is a
        # separate integration task and is not falsely simulated here.
        if selected_tool == "Automatic":
            request_for_franke = clean_prompt
        else:
            request_for_franke = (
                f"Student-selected intent: {selected_tool}\n"
                f"Student's request: {clean_prompt}"
            )

        with st.spinner("Franke is thinking..."):
            try:
                # Keep the scientific/LLM modules lazy-loaded so login
                # and registration do not load the full teaching system.
                from talker import learning_func

                result = learning_func(request_for_franke)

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
                st.error(f"Franke error: {error}")

        st.session_state.messages.append(
            {
                "role": "assistant",
                "content": answer,
            }
        )

        # Update only the student's original message in their memory.
        try:
            memory = process_message(memory, clean_prompt)
            save_memory(database, DATABASE_FILE)
        except Exception as error:
            st.warning(f"Memory update failed: {error}")

        st.rerun()

    elif submitted and not prompt.strip():
        st.warning("Please type a message before sending.")
