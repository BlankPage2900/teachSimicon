
from sklearn.ensemble import (
    RandomForestRegressor ,
    HistGradientBoostingRegressor
)
from sklearn.neural_network import MLPRegressor
from sklearn.preprocessing import StandardScaler
from sklearn.dummy import DummyRegressor
from sklearn.model_selection import train_test_split as tts
from sklearn.metrics import mean_absolute_error as mae
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from data_loader import com_df, num_cols
from pathlib import Path
import pandas as pd
import math

BASE_DIR = Path(__file__).resolve().parent

varshin_df = pd.read_csv(BASE_DIR / "varshin_use.csv")
def predict_bandgap_varshni(
    formula: str,
    temperature: float,
    valley: str = "Gamma",
):
    """
    Predict the semiconductor band gap at a given
    temperature using the Varshni equation.

    Args:
        formula: Semiconductor chemical formula.
        temperature: Temperature in K.
        valley: Band structure valley. Defaults to Gamma.

    Returns:
        Predicted band gap in eV.
    """

    formula = formula.strip()
    valley = valley.strip()

    if not formula:
        raise ValueError("A material formula is required.")

    try:
        temperature = float(temperature)
    except (TypeError, ValueError) as error:
        raise ValueError("Temperature must be a number in kelvin.") from error

    if not math.isfinite(temperature) or temperature < 0:
        raise ValueError("Temperature must be a finite, non-negative value in kelvin.")

    select_rows = varshin_df[
        (varshin_df["formula"].str.casefold() == formula.casefold())
        & (varshin_df["Valley"].str.casefold() == valley.casefold())
    ]

    if select_rows.empty:
        raise ValueError(
            f"No Varshni parameters are available for {formula} at the {valley} valley."
        )

    row = select_rows.iloc[0]

    # Varshni equation
    band_gap = row["Eg_0_eV"] - (
        row["Alpha_eV_per_K"] * temperature**2
        / (temperature + row["Beta_K"])
    )
    return float(band_gap)



def predict_bandgap_ml():

    """
    Train and compare three regression models
    for semiconductor band-gap prediction.

    Models:
        1. Random Forest
        2. HistGradientBoosting
        3. MLP Neural Network

    Returns:
        Dictionary containing model evaluation results.
    """

    # Prepare dataset
    data = com_df.dropna(subset=["expt_gap"])

    X = data[num_cols]
    y = data["expt_gap"]

    # Split dataset
    X_train, X_valid, y_train, y_valid = tts(
        X, y,
        test_size=0.3,
        random_state=0
    )

    # Model 1: Random Forest
    def prediction_rf():

        model = Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("regressor", RandomForestRegressor(
                n_estimators=1000,
                random_state=4,
                n_jobs=-1
            ))
        ])

        model.fit(X_train, y_train)

        return mae(
            y_valid, model.predict(X_valid)
        )

    # Model 2: HistGradientBoosting
    def prediction_hgb():

        model = Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("regressor", HistGradientBoostingRegressor(
                max_iter=200,
                random_state=4
            ))
        ])

        model.fit(X_train, y_train)

        return mae(
            y_valid, model.predict(X_valid)
        )

    # Model 3: Neural Network
    def prediction_mlp():

        model = Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("regressor", MLPRegressor(
                hidden_layer_sizes=(128, 64),
                max_iter=1000,
                early_stopping=True,
                random_state=4
            ))
        ])

        model.fit(X_train, y_train)

        return mae(
            y_valid, model.predict(X_valid)
        )

    # Baseline
    baseline = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("regressor", DummyRegressor(strategy="mean"))
    ])

    baseline.fit(X_train, y_train)

    baseline_mae = mae(
        y_valid, baseline.predict(X_valid)
    )

    # Compare models
    results = {
        "Random Forest": prediction_rf(),
        "HistGradientBoosting": prediction_hgb(),
        "MLP Neural Network": prediction_mlp(),
        "Baseline": baseline_mae
    }

    return {
        "rows_used": len(data),
        "results": results,
        "best_model": min(
            results,
            key=lambda name: results[name]
            if name != "Baseline" else float("inf")
        )
    }
