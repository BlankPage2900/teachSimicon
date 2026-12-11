from google.genai import types

import learning_analyzer
import learning_predictor
import learning_plotter

tools_calling_lib = {
    "Find band-gap data for a material": learning_analyzer.finding_bandgap,

    "Find the crystal structure of a material": learning_analyzer.finding_structure,

    "Find other available details about a material": learning_analyzer.finding_material_details,

    "Predict the band gap at a given temperature using the Varshni equation": learning_predictor.predict_bandgap_varshni,

    "Train and evaluate a machine learning model for band-gap prediction": learning_predictor.predict_bandgap_ml,

    "Plot the relationship between two properties of selected semiconductor materials": learning_plotter.plot_material
}


gemini_tools = list(tools_calling_lib.values())


def ask_llm(instructions, question, *, use_tools=True, json_output=False,
            graph_output_dir=None, graphs=None):
    from blankpage_shared.gemini import client, model

    tools = gemini_tools if use_tools else None
    if tools and graph_output_dir is not None and graphs is not None:
        from pathlib import Path
        from blankpage_shared.material_plot import render_material_plot

        def plot_material(materials: list[str], x_property: str, y_property: str,
                          graph_type: str, title: str) -> dict[str, str]:
            """Plot two material properties for a student using a supported chart type."""
            result = render_material_plot(materials, x_property, y_property, graph_type, title, graph_output_dir)
            if result["status"] == "success":
                filename = Path(result.pop("file_path")).name
                graphs.append(f"{graph_output_dir.name}/{filename}")
            return result

        tools = [plot_material if tool is learning_plotter.plot_material else tool for tool in tools]

    response = client.models.generate_content(
        model=model,
        contents=instructions + "\n" + question,
        config=types.GenerateContentConfig(
            tools=tools,
            response_mime_type="application/json" if json_output else None,
        )
    )

    if not isinstance(response.text, str) or not response.text.strip():
        raise RuntimeError("Frank did not receive a text response.")
    return response.text


