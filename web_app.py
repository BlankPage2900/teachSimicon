import streamlit as st

from memorizer import (
    load_memory,
    save_memory,
    register_user,
    login_user,
    get_user_memory,
    process_message,
)


# ==================================
# PAGE CONFIGURATION
# ==================================

st.set_page_config(
    page_title="Franke",
    page_icon="🔬",
    layout="wide",
)

DATABASE_FILE = "memory_test.json"


# ==================================
# SESSION STATE
# ==================================

if "page" not in st.session_state:
    st.session_state.page = "welcome"

if "messages" not in st.session_state:
    st.session_state.messages = []

if "user_id" not in st.session_state:
    st.session_state.user_id = None


# ==================================
# DATABASE
# ==================================

database = load_memory(DATABASE_FILE)


# ==================================
# CUSTOM DESIGN
# ==================================

st.markdown(
    """
    <style>
    /* Page background */
    .stApp,
    [data-testid="stAppViewContainer"],
    [data-testid="stHeader"] {
        background-color: #E8CDBB !important;
    }

    /* Main content width and spacing */
    .block-container {
        max-width: 850px;
        padding-top: 3rem;
        padding-bottom: 3rem;
    }

    /* General text */
    .stApp h1,
    .stApp h2,
    .stApp h3,
    .stApp p,
    .stApp label,
    .stApp .stCaption {
        color: #49372F !important;
    }

    /*
       Streamlit places the keyed container INSIDE its border wrapper.
       :has() selects that outer wrapper, so the background and border
       are applied to the visible rectangle itself.
    */

    /* Large outer white rectangle around icon, title, tagline and buttons */
    [data-testid="stVerticalBlockBorderWrapper"]:has(.st-key-welcome_outer) {
        background: #FFFFFF !important;
        background-color: #FFFFFF !important;
        border: 2px solid #FFFFFF !important;
        border-radius: 24px !important;
        padding: 2rem !important;
        box-shadow: 0 4px 16px rgba(73, 55, 47, 0.08) !important;
    }

    /* Smaller warm-beige rectangle behind Login and Register */
    [data-testid="stVerticalBlockBorderWrapper"]:has(.st-key-welcome_inner) {
        background: #F3E5DC !important;
        background-color: #F3E5DC !important;
        border: 2px solid #E8D5C9 !important;
        border-radius: 18px !important;
        padding: 1.25rem !important;
        box-shadow: none !important;
    }

    /* Fallback selectors for Streamlit versions with a different wrapper structure */
    .st-key-welcome_outer {
        background-color: #FFFFFF !important;
        border-radius: 24px !important;
    }

    .st-key-welcome_inner {
        background-color: #F3E5DC !important;
        border-radius: 18px !important;
    }

    /* Login and registration forms */
    [data-testid="stForm"],
    [data-testid="stVerticalBlockBorderWrapper"] {
        border-radius: 16px;
    }

    /* Input fields */
    .stTextInput input {
        background-color: #FFFFFF !important;
        color: #49372F !important;
        border: 1px solid #D9C5B9 !important;
        border-radius: 8px !important;
    }

    .stTextInput input::placeholder {
        color: #9B8980 !important;
    }

    /* Shared button shape */
    .stButton > button,
    .stFormSubmitButton > button,
    [data-testid="stBaseButton-primary"],
    [data-testid="stBaseButton-secondary"] {
        border-radius: 50px !important;
        min-height: 45px !important;
        font-weight: 600 !important;
        opacity: 1 !important;
    }

    /* Primary buttons: dark brown background, white text */
    .stButton > button[kind="primary"],
    .stFormSubmitButton > button,
    [data-testid="stBaseButton-primary"] {
        background-color: #49372F !important;
        color: #FFFFFF !important;
        border: 1px solid #49372F !important;
    }

    .stButton > button[kind="primary"] *,
    .stFormSubmitButton > button *,
    [data-testid="stBaseButton-primary"] * {
        color: #FFFFFF !important;
    }

    /* Secondary buttons: terracotta background, dark brown text */
    .stButton > button[kind="secondary"],
    [data-testid="stBaseButton-secondary"] {
        background-color: #D4A58E !important;
        color: #49372F !important;
        border: 1px solid #D4A58E !important;
    }

    .stButton > button[kind="secondary"] *,
    [data-testid="stBaseButton-secondary"] * {
        color: #49372F !important;
    }

    /* Keep button colours stable when hovered or focused */
    .stButton > button[kind="primary"]:hover,
    .stFormSubmitButton > button:hover,
    [data-testid="stBaseButton-primary"]:hover {
        background-color: #3D2D27 !important;
        color: #FFFFFF !important;
        border-color: #3D2D27 !important;
    }

    .stButton > button[kind="secondary"]:hover,
    [data-testid="stBaseButton-secondary"]:hover {
        background-color: #C9957C !important;
        color: #49372F !important;
        border-color: #C9957C !important;
    }

    /* Chat messages and chat input */
    .stChatMessage {
        background-color: #FFF9F4 !important;
        border-radius: 15px !important;
    }

    .stChatInput textarea {
        background-color: #FFF9F4 !important;
        color: #49372F !important;
    }

    .stAlert {
        border-radius: 10px !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ==================================
# HELPER: DISPLAY ICON
# ==================================

def display_icon(width=90):
    icon_col, empty_col = st.columns([1, 3])
    with icon_col:
        st.image("assets/Icon.png", width=width)


# ==================================
# WELCOME PAGE
# ==================================

if st.session_state.page == "welcome":

    st.write("")
    st.write("")

    # Keep the complete welcome design inside one large white rectangle.
    outer_left, outer_center, outer_right = st.columns([1, 3, 1])

    with outer_center:
        with st.container(border=True, key="welcome_outer"):

            # Icon on the LEFT; Franke and its tagline on the RIGHT.
            icon_col, text_col = st.columns([1, 2.5], vertical_alignment="center")

            with icon_col:
                st.image("assets/Icon.png", width=145)

            with text_col:
                st.title("Franke")
                st.markdown(
                    "Your best companion on your journey  \n"
                    "into the world of semiconductors."
                )

            st.write("")

            # A differently coloured inner rectangle behind both buttons.
            with st.container(border=True, key="welcome_inner"):
                if st.button(
                    "Login",
                    use_container_width=True,
                    type="primary",
                    key="welcome_login",
                ):
                    st.session_state.page = "login"
                    st.rerun()

                if st.button(
                    "Register",
                    use_container_width=True,
                    type="secondary",
                    key="welcome_register",
                ):
                    st.session_state.page = "register"
                    st.rerun()


# ==================================
# LOGIN PAGE
# ==================================

elif st.session_state.page == "login":

    st.write("")
    display_icon(90)

    left_col, center_col, right_col = st.columns([1, 1.5, 1])

    with center_col:
        with st.container(border=True):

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


# ==================================
# REGISTER PAGE
# ==================================

elif st.session_state.page == "register":

    st.write("")
    display_icon(90)

    left_col, center_col, right_col = st.columns([1, 1.5, 1])

    with center_col:
        with st.container(border=True):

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

                    if not username or not password:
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


# ==================================
# CHAT PAGE
# ==================================

elif st.session_state.page == "chat":

    user_id = st.session_state.user_id
    memory = get_user_memory(database, user_id)

    if memory is None:
        st.error("Account not found.")
        st.session_state.user_id = None
        st.session_state.page = "welcome"
        st.rerun()

    # Header
    header_col, logout_col = st.columns([5, 1])

    with header_col:
        st.title("Franke")

    with logout_col:
        if st.button("Logout"):
            st.session_state.user_id = None
            st.session_state.messages = []
            st.session_state.page = "welcome"
            st.rerun()

    st.caption("Your personal learning companion.")

    # Display chat history
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    # Chat input
    if prompt := st.chat_input("Ask Franke something..."):

        st.session_state.messages.append(
            {
                "role": "user",
                "content": prompt,
            }
        )

        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            with st.spinner("Franke is thinking..."):
                try:
                    # Import the teaching system only when a message is sent.
                    from talker import learning_func

                    result = learning_func(prompt)
                    answer = result["explanation"]
                    st.markdown(answer)

                except Exception as e:
                    answer = f"An error occurred: {e}"
                    st.error(answer)

        st.session_state.messages.append(
            {
                "role": "assistant",
                "content": answer,
            }
        )

        # Update this student's memory.
        try:
            memory = process_message(memory, prompt)
            save_memory(database, DATABASE_FILE)

        except Exception as e:
            st.warning(f"Memory update failed: {e}")
