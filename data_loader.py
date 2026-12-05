from sklearn.impute import SimpleImputer 
import pandas as pd
from pathlib import Path
from matminer.datasets import load_dataset

# Use a writable folder on Streamlit Cloud
DATA_HOME = Path("/tmp/matminer_data")
DATA_HOME.mkdir(parents=True, exist_ok=True)

# Load the three datasets into the same folder
electronic_df = load_dataset(
    "boltztrap_mp",
    data_home=str(DATA_HOME)
)

temperature_df = load_dataset(
    "ucsb_thermoelectrics",
    data_home=str(DATA_HOME)
)

gap_df = load_dataset(
    "expt_gap_kingsbury",
    data_home=str(DATA_HOME)
)

#changing neme:composition in temp_df to formular
df_temp = temperature_df.rename(columns={"composition": "formula"})

#Trying to combine three of them
a = pd.merge(electronic_df,df_temp,on="formula",how="left")
com_df = pd.merge(a,gap_df,on="formula",how="left")

# Seperating the num data and text data
num_cols = ["pf_n", "pf_p", "s_n", "s_p", "m_n", "m_p"]
text_cols = com_df.select_dtypes(
    include=["object", "category", "string"]
)
num_imputer = SimpleImputer(strategy="median")


# com_df is just raw an dfresh fixxing missing values here result a huge nums of bugs(PS: COOL!)
print("Electronic:", electronic_df.shape)
print("Temperature:", temperature_df.shape)
print("Gap:", gap_df.shape)

print("Electronic duplicate formulas:",
      electronic_df["formula"].duplicated().sum())

print("Temperature duplicate formulas:",
      df_temp["formula"].duplicated().sum())

print("Gap duplicate formulas:",
      gap_df["formula"].duplicated().sum())
