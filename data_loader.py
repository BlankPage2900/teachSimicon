import pandas as pd
from matminer.datasets import load_dataset
import os
import tempfile

# Use Matminer's public dataset loader so a fresh deployment downloads the
# dataset into a writable cache instead of assuming the data file ships with the
# wheel. MATMINER_DATA can point to a persistent cache when the host provides one.
MATMINER_DATA_HOME = os.environ.get("MATMINER_DATA") or os.path.join(
    tempfile.gettempdir(), "teachsemicon_matminer"
)
electronic_df = load_dataset("boltztrap_mp", data_home=MATMINER_DATA_HOME)

def extract_structure_features(structure):
    if not isinstance(structure, dict):
        return pd.Series([None] * 5)

    lattice = structure["lattice"]
    sites = structure["sites"]

    return pd.Series([
        lattice["volume"],
        lattice["a"],
        lattice["b"],
        lattice["c"],
        len(sites)
    ])

electronic_df[
    ["volume", "a", "b", "c", "num_atoms"]
] = electronic_df["structure"].apply(extract_structure_features)

gap_df = load_dataset("expt_gap_kingsbury", data_home=MATMINER_DATA_HOME)

# Prepare the two datasets
electronic_df = electronic_df.copy()
gap_df = gap_df.copy()
num_cols = [
    "pf_n", "pf_p", "s_n", "s_p", "m_n", "m_p",
    "volume", "a", "b", "c", "num_atoms"
]
# merge data together
com_df = pd.merge(
    electronic_df,
    gap_df,
    on="formula",
    how="inner"
)
print(com_df.columns.tolist())
