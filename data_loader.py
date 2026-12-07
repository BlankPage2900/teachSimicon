
import pandas as pd
from matminer.datasets import load_dataset


# ==================================
# LOAD DATASETS
# ==================================

print("Loading Boltztrap dataset...")

electronic_df = load_dataset("boltztrap_mp")

print("Loading experimental band gap dataset...")

gap_df = load_dataset("expt_gap_kingsbury")


# ==================================
# EXTRACT STRUCTURE FEATURES
# ==================================

def extract_structure_features(structure):

    if structure is None:
        return pd.Series([None] * 5)

    try:

        # Handle decoded pymatgen Structure objects
        if not isinstance(structure, dict):

            return pd.Series([
                structure.volume,
                structure.lattice.a,
                structure.lattice.b,
                structure.lattice.c,
                len(structure)
            ])

        # Handle dictionary structures
        lattice = structure["lattice"]
        sites = structure["sites"]

        return pd.Series([
            lattice["volume"],
            lattice["a"],
            lattice["b"],
            lattice["c"],
            len(sites)
        ])

    except (KeyError, AttributeError, TypeError):
        return pd.Series([None] * 5)


# ==================================
# PREPARE DATASETS
# ==================================

electronic_df = electronic_df.copy()
gap_df = gap_df.copy()


# Extract structural properties
electronic_df[
    ["volume", "a", "b", "c", "num_atoms"]
] = electronic_df["structure"].apply(
    extract_structure_features
)


# ==================================
# MERGE DATASETS
# ==================================

com_df = pd.merge(
    electronic_df,
    gap_df,
    on="formula",
    how="inner"
)


# ==================================
# DATA INFORMATION
# ==================================

print("Dataset loading completed!")

print("Electronic dataset shape:", electronic_df.shape)
print("Gap dataset shape:", gap_df.shape)
print("Combined dataset shape:", com_df.shape)

print("Combined columns:")
print(com_df.columns.tolist())
