
import matplotlib.pyplot as plt
import pandas as pd
import re
from pathlib import Path

from searcher import _find_material_rows

BASE_DIR = Path(__file__).resolve().parent

OUTPUT_DIR = BASE_DIR / "graphs"
OUTPUT_DIR.mkdir(exist_ok=True)

plotting_instructions = """
You are a semiconductor data visualisation assistant.

Your purpose is to analyse the properties of ONE semiconductor
material at a time.

When a student requests a graph, identify:

1. Material: The semiconductor material to analyse.
2. X-axis property: The horizontal axis property.
3. Y-axis property: The vertical axis property.
4. Graph type: The requested graph type.

Instructions:
- Only one material per plotting request.
- Supported graph types: line, scatter, bar and pie.
- Use exact column names from the dataset selected for the material:
  com_df or materials.csv.
- Do not invent material names or property names.
- Ask for clarification if essential information is missing.
- Generate a suitable graph title yourself.

Function calling:
- Call plot_material with all five arguments:
  materials, x_property, y_property, graph_type, title.
- materials must contain exactly one material name.

After plotting:
- Explain what the graph shows.
- Use beginner-friendly language.
- Do not invent scientific conclusions.
- Never claim a graph was generated if the function failed.
"""


def plot_material(
    materials: list[str],
    x_property: str,
    y_property: str,
    graph_type: str,
    title: str
) -> dict[str, str]:

    # 1. Validate material count
    if len(materials) != 1:
        return {
            "status": "error",
            "message": "Please select exactly one material."
        }

    material = materials[0].strip()

    # 2. Normalise graph type
    graph_type = graph_type.strip().lower()

    supported_types = ["line", "scatter", "bar", "pie"]

    if graph_type not in supported_types:
        return {
            "status": "error",
            "message": f"Unsupported graph type: {graph_type}"
        }

    # 3. Look in com_df first, then materials.csv if the formula is absent.
    material_data, data_source = _find_material_rows(material)

    if material_data.empty:
        return {
            "status": "error",
            "message": f"{material} was not found in com_df or materials.csv."
        }

    # 4. Validate properties against the dataset that supplied this material.
    if x_property not in material_data.columns:
        return {
            "status": "error",
            "message": f"X-axis property '{x_property}' is not available in {data_source}."
        }

    if y_property not in material_data.columns:
        return {
            "status": "error",
            "message": f"Y-axis property '{y_property}' is not available in {data_source}."
        }

    # 5. Clean data
    data = material_data[[x_property, y_property]].copy()

    data[x_property] = pd.to_numeric(
        data[x_property], errors="coerce"
    )

    data[y_property] = pd.to_numeric(
        data[y_property], errors="coerce"
    )

    data = data.dropna().sort_values(by=x_property)

    if data.empty:
        return {
            "status": "error",
            "message": "No valid numerical data is available for these properties."
        }

    # 6. Generate graph
    fig, ax = plt.subplots(figsize=(9, 6))

    x = data[x_property]
    y = data[y_property]

    if graph_type == "pie" and (y < 0).any():
        plt.close(fig)
        return {
            "status": "error",
            "message": "Pie charts require non-negative values. Choose another graph type for this data."
        }

    if graph_type == "pie" and y.sum() <= 0:
        plt.close(fig)
        return {
            "status": "error",
            "message": "Pie charts require values with a positive total. Choose another graph type for this data."
        }

    if graph_type == "line":
        ax.plot(x, y, marker="o")

    elif graph_type == "scatter":
        ax.scatter(x, y)

    elif graph_type == "bar":
        ax.bar(x, y)

    elif graph_type == "pie":
        ax.pie(
            y,
            labels=x,
            autopct="%1.1f%%"
        )

    if graph_type != "pie":
        ax.set_xlabel(x_property)
        ax.set_ylabel(y_property)
        ax.grid(True, alpha=0.3)

    ax.set_title(title)

    plt.tight_layout()

    # 7. Generate a descriptive filename
    safe_name = (
        f"{material}_{x_property}_vs_{y_property}_{graph_type}"
    )

    safe_name = re.sub(r'[<>:"/\\|?*\s]+', "_", safe_name)

    file_path = OUTPUT_DIR / f"{safe_name}.png"

    # 8. Save graph
    try:
        fig.savefig(file_path, dpi=300, bbox_inches="tight")

    except Exception as e:
        plt.close(fig)

        return {
            "status": "error",
            "message": f"Could not save graph: {type(e).__name__}: {e}"
        }

    plt.show()
    plt.close(fig)

    # 9. Return result
    return {
        "status": "success",
        "message": f"Graph generated successfully for {material} using {data_source}.",
        "file_path": str(file_path),
        "data_source": data_source,
        "material": material,
        "x_property": x_property,
        "y_property": y_property,
        "graph_type": graph_type,
        "data_points": str(len(data))
    }
