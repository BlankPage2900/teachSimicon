from pathlib import Path

from blankpage_shared.material_plot import render_material_plot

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
    title: str,
) -> dict[str, str]:
    """Plot into the existing Learning Mode graphs folder."""
    return render_material_plot(materials, x_property, y_property, graph_type, title, OUTPUT_DIR, show=True)


def plot_material_for_engineering(
    materials: list[str],
    x_property: str,
    y_property: str,
    graph_type: str,
    title: str,
    output_dir: str | Path,
) -> dict[str, str]:
    """Plot into a caller-provided, engineer-isolated artifact folder."""
    return render_material_plot(materials, x_property, y_property, graph_type, title, output_dir)
