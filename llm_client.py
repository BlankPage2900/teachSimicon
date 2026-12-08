from google import genai
from dotenv import load_dotenv
import os
from google.genai import types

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

# Expose the project tools to Gemini after credential configuration.
import searcher
import predictor
import plotter

tools_calling_lib = {
    "Find band-gap data for a material": searcher.finding_bandgap,

    "Find the crystal structure of a material": searcher.finding_structure,

    "Find other available details about a material": searcher.finding_material_details,

    "Predict the band gap at a given temperature using the Varshni equation": predictor.predict_bandgap_varshni,

    "Train and evaluate a machine learning model for band-gap prediction": predictor.predict_bandgap_ml,

    "Plot the relationship between two properties of selected semiconductor materials": plotter.plot_material
}


gemini_tools = list(tools_calling_lib.values())


def ask_llm(instructions, question):
    response = client.models.generate_content(
        model=model,
        contents=instructions + "\n" + question,
        config=types.GenerateContentConfig(
            tools=gemini_tools
        )
    )

    return response.text


