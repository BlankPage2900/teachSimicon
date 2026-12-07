
import streamlit as st
from talker import learning_func
from memorizer import (
    load_memory,
    save_memory,
    register_user,
    login_user,
    get_user_memory,
    process_message
)

st.set_page_config(
    page_title="Franke",
    page_icon="🔬",
    layout="wide"
)

# Database
DATABASE_FILE = "memory_test.json"
database = load_memory(DATABASE_FILE)

# Background styling
st.markdown("""
<style>
.stApp {
    background-color: #E8CDBB;
}

.block-container {
    max-width: 850px;
    padding-top: 3rem;
}

h1, h2, h3, p, label {
    color: #49372F;
}

.stChatMessage {
    background-color: #FFF9F4;
    border-radius: 15px;
}

.stChatInput textarea {
    background-color: #FFF9F4;
}

input {
    background-color: #FFF9F4 !important;
}
</style>
""", unsafe_allow_html=True)


# Franke title
st.markdown("""
<div style="
    position: fixed;
    top: 20px;
    left: 30px;
    font-size: 20px;
    font-weight: 600;
    color: #49372F;
    z-index: 999999;
">
    Franke
</div>
""", unsafe_allow_html=True)


# --------------------------------
# LOGIN / REGISTRATION
# --------------------------------

if "user_id" not in st.session_state:

    st.write("")
    st.write("")
    st.title("Welcome to Franke")
    st.caption("Your personal learning companion.")

    login_tab, register_tab = st.tabs([
        "Login",
        "Create account"
    ])

    # Login
    with login_tab:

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
                    st.rerun()

                else:
                    st.error("Incorrect username or password.")

    # Registration
    with register_tab:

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

                if not username.strip() or not password:
                    st.error("Please fill in all fields.")

                elif password != confirm_password:
                    st.error("Passwords do not match.")

                else:

                    user_id = register_user(
                        database,
                        username.strip(),
                        password
                    )

                    if user_id:

                        save_memory(
                            database,
                            DATABASE_FILE
                        )

                        st.session_state.user_id = user_id
                        st.session_state.messages = []

                        st.success("Account created!")
                        st.rerun()

    st.stop()


# --------------------------------
# LOGGED-IN USER
# --------------------------------

user_id = st.session_state.user_id
memory = get_user_memory(database, user_id)

if memory is None:
    st.error("Account not found. Please log in again.")
    del st.session_state.user_id
    st.rerun()

# Logout
col1, col2 = st.columns([5, 1])

with col1:
    st.title("Franke")

with col2:
    if st.button("Logout"):
        del st.session_state.user_id
        st.session_state.messages = []
        st.rerun()


# --------------------------------
# CHAT HISTORY
# --------------------------------

if "messages" not in st.session_state:
    st.session_state.messages = []

for message in st.session_state.messages:

    with st.chat_message(message["role"]):
        st.markdown(message["content"])


# --------------------------------
# CHAT INPUT
# --------------------------------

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

    # Update this student's memory
    try:
        memory = process_message(memory, prompt)
        save_memory(database, DATABASE_FILE)

    except Exception as e:
        st.warning(f"Memory update failed: {e}")
