from google import genai
from dotenv import load_dotenv
import os
from google.genai import types

# this part is where i import all the func form my file 
import searcher 
import predictor
import teacher
import plotter


load_dotenv()
api_key = os.getenv("GEMINI_API_KEY")
# Select Gemini model
model = "gemini-3.6-flash"
# Connect to Gemini
client = genai.Client(api_key=api_key)
tools_calling_lib = {
    "Find the experimental band gap of a material": searcher.finding_bandgap,

    "Find the crystal structure of a material": searcher.finding_structure,

    "Find other available details about a material": searcher.finding_material_details,

    #"Predict the band gap at a given temperature using the Varshni equation": predictor.predict_bandgap_varshni,

    # "Train and evaluate a machine learning model for band-gap prediction": predictor.predict_bandgap_ml,

    # "Plot the relationship between two properties of selected semiconductor materials": plotter.plot_material
}

teaching_lib = {
    "Explain a semiconductor topic in beginner-friendly language": teacher.learning_func,

    "Generate questions to check the student's understanding": teacher.understanding_check_func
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


