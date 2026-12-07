
import streamlit as st

from memorizer import (
    load_memory,
    save_memory,
    register_user,
    login_user,
    get_user_memory,
    process_message
)


# ==================================
# PAGE CONFIGURATION
# ==================================

st.set_page_config(
    page_title="Franke",
    page_icon="🔬",
    layout="wide"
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

st.markdown("""
<style>

/* Main background */
.stApp,
[data-testid="stAppViewContainer"] {
    background-color: #E8CDBB !important;
}

/* Header */
[data-testid="stHeader"] {
    background-color: #E8CDBB !important;
}

/* Main content width */
.block-container {
    max-width: 850px;
    padding-top: 3rem;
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

/* Login and registration panels */
[data-testid="stVerticalBlockBorderWrapper"],
[data-testid="stForm"] {
    background-color: #FFF9F4 !important;
    border-radius: 18px;
    border-color: #FFF9F4 !important;
}

/* Input fields */
.stTextInput input {
    background-color: #FFFFFF !important;
    color: #49372F !important;
    border: 1px solid #D9C5B9 !important;
    border-radius: 8px;
}

/* Input placeholder */
.stTextInput input::placeholder {
    color: #9B8980 !important;
}

/* Buttons */
.stButton > button,
.stFormSubmitButton > button {
    border-radius: 50px;
    min-height: 45px;
    font-weight: 600;
}

/* Primary button */
.stButton > button[kind="primary"],
.stFormSubmitButton > button {
    background-color: #49372F !important;
    color: #FFFFFF !important;
    border: none !important;
}

/* Secondary button */
.stButton > button[kind="secondary"] {
    background-color: #D4A58E !important;
    color: #49372F !important;
    border: none !important;
}

/* Chat messages */
.stChatMessage {
    background-color: #FFF9F4 !important;
    border-radius: 15px;
}

/* Chat input */
.stChatInput textarea {
    background-color: #FFF9F4 !important;
    color: #49372F !important;
}

/* Error and warning text */
.stAlert {
    border-radius: 10px;
}

</style>
""", unsafe_allow_html=True)


# ==================================
# HELPER: DISPLAY ICON
# ==================================

def display_icon(width=110):

    col1, col2, col3 = st.columns([1, 2, 1])

    with col2:
        st.image(
            "assets/Icon.png",
            width=width
        )


# ==================================
# WELCOME PAGE
# ==================================

if st.session_state.page == "welcome":

    st.write("")
    st.write("")

    # Logo and introduction
    col1, col2, col3 = st.columns([1, 2.5, 1])

    with col2:

        icon_col, text_col = st.columns([1, 2.5])

        with icon_col:
            st.image(
                "assets/Icon.png",
                width=110
            )

        with text_col:

            st.write("")
            st.title("Franke")

            st.markdown(
                "Your best companion on your journey  \n"
                "into the world of semiconductors."
            )

    st.write("")
    st.write("")

    # Login and Register panel
    col1, col2, col3 = st.columns([1, 1.5, 1])

    with col2:

        with st.container(border=True):

            if st.button(
                "Login",
                use_container_width=True,
                type="primary"
            ):
                st.session_state.page = "login"
                st.rerun()

            if st.button(
                "Register",
                use_container_width=True,
                type="secondary"
            ):
                st.session_state.page = "register"
                st.rerun()


# ==================================
# LOGIN PAGE
# ==================================

elif st.session_state.page == "login":

    st.write("")
    display_icon(90)

    col1, col2, col3 = st.columns([1, 1.5, 1])

    with col2:

        with st.container(border=True):

            st.title("Login")
            st.caption("Welcome back to Franke.")

            with st.form("login_form"):

                username = st.text_input("Username")

                password = st.text_input(
                    "Password",
                    type="password"
                )

                submitted = st.form_submit_button(
                    "Login",
                    use_container_width=True
                )

                if submitted:

                    user_id = login_user(
                        database,
                        username.strip(),
                        password
                    )

                    if user_id:

                        st.session_state.user_id = user_id
                        st.session_state.messages = []
                        st.session_state.page = "chat"

                        st.rerun()

                    else:

                        st.error(
                            "Incorrect username or password."
                        )

            if st.button(
                "← Back",
                use_container_width=True
            ):
                st.session_state.page = "welcome"
                st.rerun()


# ==================================
# REGISTER PAGE
# ==================================

elif st.session_state.page == "register":

    st.write("")
    display_icon(90)

    col1, col2, col3 = st.columns([1, 1.5, 1])

    with col2:

        with st.container(border=True):

            st.title("Create your account")
            st.caption("Start your learning journey.")

            with st.form("register_form"):

                username = st.text_input("Username")

                password = st.text_input(
                    "Password",
                    type="password"
                )

                confirm_password = st.text_input(
                    "Confirm password",
                    type="password"
                )

                submitted = st.form_submit_button(
                    "Create account",
                    use_container_width=True
                )

                if submitted:

                    username = username.strip()

                    if not username or not password:

                        st.error(
                            "Please fill in all fields."
                        )

                    elif password != confirm_password:

                        st.error(
                            "Passwords do not match."
                        )

                    else:

                        user_id = register_user(
                            database,
                            username,
                            password
                        )

                        if user_id:

                            save_memory(
                                database,
                                DATABASE_FILE
                            )

                            st.session_state.user_id = user_id
                            st.session_state.messages = []
                            st.session_state.page = "chat"

                            st.rerun()

                        else:

                            st.error(
                                "Username may already be taken."
                            )

            if st.button(
                "← Back",
                use_container_width=True
            ):
                st.session_state.page = "welcome"
                st.rerun()


# ==================================
# CHAT PAGE
# ==================================

elif st.session_state.page == "chat":

    user_id = st.session_state.user_id

    memory = get_user_memory(
        database,
        user_id
    )

    if memory is None:

        st.error("Account not found.")

        st.session_state.user_id = None
        st.session_state.page = "welcome"

        st.rerun()

    # Header
    col1, col2 = st.columns([5, 1])

    with col1:
        st.title("Franke")

    with col2:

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

        st.session_state.messages.append({
            "role": "user",
            "content": prompt
        })

        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):

            with st.spinner("Franke is thinking..."):

                try:

                    # Load teaching system only when needed
                    from talker import learning_func

                    result = learning_func(prompt)

                    answer = result["explanation"]

                    st.markdown(answer)

                except Exception as e:

                    answer = f"An error occurred: {e}"
                    st.error(answer)

        st.session_state.messages.append({
            "role": "assistant",
            "content": answer
        })

        # Update student's memory
        try:

            memory = process_message(
                memory,
                prompt
            )

            save_memory(
                database,
                DATABASE_FILE
            )

        except Exception as e:

            st.warning(
                f"Memory update failed: {e}"
            )
