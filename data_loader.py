
from sklearn.impute import SimpleImputer 
import pandas as pd
from matminer.datasets import load_dataset
from matminer.utils.io import load_dataframe_from_json
import matminer.datasets.dataset_retrieval as d
import os

d._dataset_dict = d._load_dataset_dict()
metadata = d._dataset_dict["boltztrap_mp"]

file_path = os.path.join(
    d._get_data_home(None),
    "boltztrap_mp." + metadata["file_type"]
)

electronic_df = load_dataframe_from_json(file_path, decode=False)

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

gap_df = load_dataset("expt_gap_kingsbury")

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