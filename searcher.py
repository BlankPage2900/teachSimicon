import pandas as pd
from data_loader import com_df

# Search band gap
def finding_bandgap(material_formula: str):
    """
    Find the experimental band-gap values of a material
    using its chemical formula.

    Args:
        material_formula: Chemical formula of the material,
        such as Si or GaAs.

    Returns:
        All available experimental band-gap values (eV).
    """

    band_gap_eV = (
        (com_df["formula"] == material_formula) &
        (com_df["expt_gap"].notna())
    )

    return com_df.loc[band_gap_eV, "expt_gap"].tolist()


def finding_structure(material_formula: str):
    """
    Find the crystal structure of a material
    using its chemical formula.

    Args:
        material_formula: Chemical formula of the material,
        such as Si or GaAs.

    Returns:
        Available crystal structure records.
    """

    structure = (
        (com_df["formula"] == material_formula) &
        (com_df["structure"].notna())
    )

    return com_df.loc[structure, "structure"].astype(str).tolist()

# edited: add-on for user to search for more detail 
#         about materials 
def finding_material_details(material_formula: str):
    """
    Find other available information about a material
    using its chemical formula.

    Args:
        material_formula: Chemical formula of the material,
        such as Si or GaAs.

    Returns:
        A dictionary containing available material properties.
        Missing values are excluded.
    """

    material = com_df[
        com_df["formula"] == material_formula
    ]

    if material.empty:
        return {}

    details = {}

    columns = [
        "crystallinity",
        "synthesis",
        "spacegroup",
        "rho (ohm.cm)",
        "S [muV/K]",
        "PF [W/mK^2]",
        "zT",
        "kappa [W/mK]",
        "sigma [S/cm]",
        "T [K]",
        "src"
    ]

    for column in columns:
        available = material.loc[
            material[column].notna(), column
        ]

        if not available.empty:
            details[column] = available.tolist()

    return details
