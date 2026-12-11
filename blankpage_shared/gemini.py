"""Configured Gemini connection without a mode-specific tool registry."""

from google import genai
from dotenv import load_dotenv
import os

load_dotenv()
api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    try:
        import streamlit as st

        api_key = st.secrets.get("GEMINI_API_KEY")
    except Exception:
        api_key = None

if not api_key:
    raise RuntimeError(
        "GEMINI_API_KEY is missing. Set it in the local .env file or "
        "in Streamlit Cloud App settings > Secrets."
    )

# Select Gemini model
model = "gemini-3.5-flash-lite"
# Connect to Gemini
client = genai.Client(api_key=api_key)
