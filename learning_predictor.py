"""Learning Mode's semiconductor prediction entry points."""

from blankpage_shared.bandgap import compare_bandgap_models, predict_bandgap_varshni, varshin_df
from blankpage_shared.material_data import BANDGAP_FEATURES, load_material_training_data


def predict_bandgap_ml():
    return compare_bandgap_models(load_material_training_data(), BANDGAP_FEATURES)
