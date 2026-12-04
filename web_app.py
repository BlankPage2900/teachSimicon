
import streamlit as st
from talker import learning_func

st.set_page_config(
    page_title="Franke",
    page_icon="🔬",
    layout="wide"
)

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

h1, p, label {
    color: #49372F;
}

.stChatMessage {
    background-color: #FFF9F4;
    border-radius: 15px;
}

.stChatInput textarea {
    background-color: #FFF9F4;
}
</style>
""", unsafe_allow_html=True)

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

# Chat history
if "messages" not in st.session_state:
    st.session_state.messages = []

# Display previous messages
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
