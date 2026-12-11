from pathlib import Path

import pandas as pd

from blankpage_shared.material_data import load_material_training_data


MATERIALS_CSV = Path(__file__).resolve().parents[1] / "materials.csv"


def find_material_rows(material_formula: str):
    """Find a formula in com_df first, then fall back to materials.csv."""

    formula = str(material_formula or "").strip().casefold()
    if not formula:
        return pd.DataFrame(), None

    com_df = load_material_training_data()
    com_formula = com_df["formula"].astype("string").str.strip().str.casefold()
    material = com_df.loc[com_formula == formula]
    if not material.empty:
        return material, "com_df"

    if not MATERIALS_CSV.exists():
        return pd.DataFrame(), None

    fallback_df = pd.read_csv(MATERIALS_CSV)
    if "Formula" not in fallback_df.columns:
        return pd.DataFrame(), "materials.csv"

    fallback_formula = (
        fallback_df["Formula"].astype("string").str.strip().str.casefold()
    )
    material = fallback_df.loc[fallback_formula == formula]
    return material, "materials.csv" if not material.empty else None


def _records_without_missing_values(material, columns):
    """Return selected rows as plain records, omitting blank CSV cells."""

    available_columns = [column for column in columns if column in material.columns]
    records = material[available_columns].drop_duplicates().to_dict("records")
    return [
        {key: value for key, value in record.items() if pd.notna(value)}
        for record in records
    ]


def finding_bandgap(material_formula: str):
    """Find band-gap data for a material formula.

    Matminer matches return experimental gap values. If there is no Matminer
    match, materials.csv records are returned with their temperature, model,
    and source so modeled values are not confused with measurements.
    """

    material, source = find_material_rows(material_formula)
    if material.empty:
        return []

    if source == "com_df":
        values = material.loc[material["expt_gap"].notna(), "expt_gap"]
        return values.tolist()

    return _records_without_missing_values(
        material,
        ["Formula", "Band_Gap_eV", "Temperature_K", "Valley", "Model", "Source"],
    )


def finding_structure(material_formula: str):
    """Find crystal-structure records for a material formula."""

    material, source = find_material_rows(material_formula)
    if material.empty:
        return []

    if source == "com_df":
        structures = material.loc[material["structure"].notna(), "structure"]
        return structures.astype(str).drop_duplicates().tolist()

    return _records_without_missing_values(
        material,
        ["Formula", "Crystal_Structure", "Valley", "Model", "Source"],
    )


def finding_material_details(material_formula: str):
    """Find other available material properties and their data source."""

    material, source = find_material_rows(material_formula)
    if material.empty:
        return {}

    if source == "materials.csv":
        return {
            "dataset": "materials.csv",
            "records": _records_without_missing_values(
                material,
                [
                    "Material",
                    "Formula",
                    "Crystal_Structure",
                    "Valley",
                    "Temperature_K",
                    "Band_Gap_eV",
                    "Model",
                    "Source",
                    "Notes",
                ],
            ),
        }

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
        "src",
    ]

    for column in columns:
        if column not in material.columns:
            continue
        available = material.loc[material[column].notna(), column]
        if not available.empty:
            details[column] = available.drop_duplicates().tolist()

    return details
