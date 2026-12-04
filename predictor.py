from sklearn.ensemble import RandomForestRegressor as RF
from sklearn.dummy import DummyRegressor
from sklearn.model_selection import train_test_split as tts
from sklearn.metrics import mean_absolute_error as mae
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from data_loader import com_df, num_cols, text_cols
from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent

varshin_df = pd.read_csv(BASE_DIR / "varshin_use.csv")
def predict_bandgap_varshni(
   formula : str ,
   temperature : float ,
   # let default be r 
   valley: str = "Gamma"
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

    select_rows = varshin_df[
    (varshin_df["Formula"] == formula) &
    (varshin_df["Valley"] == valley)
    ]

    # Varshni equation
    band_gap = select_rows['Eg_0_eV'].iloc[0] - ((select_rows['Alpha_eV_per_K'].iloc[0] * temperature**2) / (temperature + select_rows['Beta_K'].iloc[0]))
    #return band_gap


def predict_bandgap_ml():
    """
    Train and evaluate a Random Forest model to predict
    semiconductor experimental band-gap values.

    Args:
        com_df: Semiconductor material DataFrame.

    Returns:
        A dictionary containing:
        - rows_used: Number of rows used.
        - model_mae: Random Forest model MAE.
        - baseline_mae: DummyRegressor baseline MAE.
    """

    # Remove rows without a target value
    data = com_df.dropna(subset=["expt_gap"])

    X = data[num_cols]
    y = data["expt_gap"]

    # Separate train and validation data
    X_train, X_valid, y_train, y_valid = tts(
        X,
        y,
        test_size=0.3,
        random_state=0
    )

    # Build model pipeline
    model_i = Pipeline(steps=[
        ("imputer", SimpleImputer(strategy="median")),
        ("forest", RF(
            n_estimators=1000,
            random_state=4
        ))
    ])

    # Train model
    model_i.fit(X_train, y_train)

    # Evaluate model
    model_mae = mae(y_valid, model_i.predict(X_valid))

    # Baseline comparison
    baseline = DummyRegressor(strategy="mean")
    baseline.fit(X_train, y_train)

    baseline_mae = mae(y_valid, baseline.predict(X_valid))

    return {
        "rows_used": len(data),
        "model_mae": model_mae,
        "baseline_mae": baseline_mae
    }
