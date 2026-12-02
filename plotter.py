import matplotlib.pyplot as plt
import math
import pandas as pd
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
materials_df = pd.read_csv(BASE_DIR / "materials.csv")

plotting_instructions = """
You are a semiconductor data visualisation assistant.

When a student requests a graph, identify the following information:

1. Materials: The semiconductor materials to be plotted.
2. X-axis property: The property for the horizontal axis.
3. Y-axis property: The property for the vertical axis.
4. Graph type: The requested type of graph.

Instructions:
- A maximum of four materials can be plotted at once.
- Each material must have its own subplot.
- Supported graph types are line, scatter, bar and pie.
- Use the exact property column names available in materials.csv.
- Do not invent material names or property names.
- If essential information is missing, ask the student for clarification before calling the function.

Title generation:
- Generate the graph title yourself based on the materials and properties.
- The title should clearly describe the relationship being displayed.
- Include the material name when appropriate.
- Do not ask the student to provide a title.

Function calling:
- Call plot_material with the arguments:
  materials, x_property, y_property, graph_type, title.
- Make sure all five arguments are provided correctly.

After plotting:
- Briefly explain what the graph shows.
- Use beginner-friendly language.
- Do not make scientific conclusions that are unsupported by the plotted data.
"""

def plot_material(materials, x_property, y_property, graph_type, title):

    num = len(materials)

    if num < 1 or num > 4:
        print("Please select between 1 and 4 materials.")
        return

    # Determine graph layout
    columns = 2 if num > 1 else 1
    rows = math.ceil(num / columns)

    fig, ax = plt.subplots(rows, columns, squeeze=False)

    # Plot each material separately
    for i, material in enumerate(materials):

        row = i // columns
        column = i % columns

        # Retrieve material data
        material_data = materials_df[
            materials_df["Name"] == material
        ]

        if material_data.empty:
            ax[row, column].set_title(f"{material} - Not found")
            continue

        # Keep matching X and Y values
        data = material_data[[x_property, y_property]].dropna()
        if data.empty:
            ax[row, column].set_title(f"{material} - No available data")
            continue
        x = data[x_property]
        y = data[y_property]

        # Select graph type 
        if graph_type == "line":
            ax[row, column].plot(x, y)

        elif graph_type == "scatter":
            ax[row, column].scatter(x, y)

        elif graph_type == "bar":
            ax[row, column].bar(x, y)

        elif graph_type == "pie":
            ax[row, column].pie(
                y, labels=x, autopct="%1.1f%%"
            )

        else:
            print("Unsupported graph type")
            plt.close(fig)
            return

        ax[row, column].set_xlabel(x_property)
        ax[row, column].set_ylabel(y_property)
        ax[row, column].set_title(f"{title}: {material}")

    # Throw unsure part away  
    for i in range(num, rows * columns):
        row = i // columns
        column = i % columns
        ax[row, column].set_visible(False)

    plt.tight_layout()
    plt.show()

