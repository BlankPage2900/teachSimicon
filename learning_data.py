"""Compatibility exports for the Learning Mode material data loader."""

from blankpage_shared.material_data import (
    BANDGAP_FEATURES as num_cols,
    MATMINER_DATA_HOME,
    extract_structure_features,
    load_material_training_data,
)


def __getattr__(name):
    if name == "com_df":
        return load_material_training_data()
    raise AttributeError(name)
