# 空白BlankPage

一个平台，一片天空，一张白纸。

BlankPage is a student-built Streamlit project for learning about semiconductors and experimenting with materials data. It explores how an AI tutor can teach beginners and how an AI assistant can help engineers plan and review small, reproducible workflows.

## Main features

### Beginner Friendly · Frank

- **Conversation Mode** answers semiconductor questions and can use material lookup, band-gap calculations, and plotting tools.
- **Learning Mode** teaches 《半导体的世界》 in chat. Completing the prologue unlocks five chapters that can be studied in any order. Progress is saved per account.
- Learners can switch between conversations within a browser session and open the separate **Fun Fact Magazine** page from the sidebar.

### Creator Mode · Miru（ミルー）

- **Workspace** keeps one active project with Dataset, Models, Prediction, and Graphs tabs. Project files and saved views can be reused across the engineering tabs.
- **Engineering tools** inspect and version datasets, train regression models with validation metrics, run predictions using fitted models, and export charts as PNG. The bundled Varshni coefficients support offline band-gap calculations.
- **Task planning** lets Miru propose dataset inspection, saved-model prediction, prediction charts, and Varshni calculations. The engineer approves the plan before tools run. Execution checks dependencies and resource access. Plans support pausing, resuming, cancellation, and review before retry or revision. Model training is confirmed separately in Models.

## Architecture and project structure

Frank owns teaching and learning tool calls. Miru owns engineering planning and dispatch through an allowlist. Both modes share account authentication, the Gemini connection, and scientific utilities. Accounts use JSON with hashed passwords. Learning progress, engineering records, and worker checkpoints use SQLite. Uploaded files, trained models, and charts use app-local storage.

| Path | Purpose |
| --- | --- |
| [`web_app.py`](web_app.py) | Streamlit entry point, sign-in, and mode routing |
| [`learning_ui.py`](learning_ui.py), [`learning_teacher.py`](learning_teacher.py), [`learning_llm.py`](learning_llm.py) | Frank's chat UI, teaching behavior, and tool registration |
| [`learning_curriculum.py`](learning_curriculum.py), [`learning_memory.py`](learning_memory.py), [`learning_files.py`](learning_files.py) | Course outline, saved progress, and learning files |
| [`engineering_mode.py`](engineering_mode.py), [`engineer_workspace.py`](engineer_workspace.py) | Miru's interface and project Workspace |
| [`engineering_data.py`](engineering_data.py), [`engineering_models.py`](engineering_models.py), [`engineer_predictor.py`](engineer_predictor.py), [`engineer_graphs.py`](engineer_graphs.py) | Dataset, training, prediction, and chart logic |
| [`engineer_planning.py`](engineer_planning.py), [`engineering_executor.py`](engineering_executor.py), [`engineer_task_control.py`](engineer_task_control.py) | Plan validation, tool dispatch, and worker control |
| [`blankpage_shared/`](blankpage_shared/), [`engineering_store.py`](engineering_store.py) | Shared accounts, Gemini setup, scientific routines, and engineering SQLite storage |
| [`materials.csv`](materials.csv), [`varshin_use.csv`](varshin_use.csv), [`tests/`](tests/) | Bundled materials tables and regression tests |

## Technology stack

Python and Streamlit power the app. The Google Gen AI SDK connects to Gemini. pandas and NumPy handle data, Matplotlib produces charts, scikit-learn and XGBoost provide models, and Matminer supplies external datasets. Local configuration uses python-dotenv. The app uses Python's built-in SQLite and JSON support for storage. See [`requirements.txt`](requirements.txt) for dependencies.

## Run locally

Use Python 3.12. From the directory containing `web_app.py` and this README, create a virtual environment.

```sh
python -m venv .venv
```

Activate it with `source .venv/bin/activate` on macOS or Linux, or `.\.venv\Scripts\Activate.ps1` on Windows PowerShell.

```sh
python -m pip install -r requirements.txt
python -m streamlit run web_app.py
```

Set `GEMINI_API_KEY` before using Frank's chat or Miru's Gemini-backed planning. Matminer-backed tools may need network access on first use unless `MATMINER_DATA` points to a populated cache. Use CSV with the default dependencies; Excel uploads require optional `openpyxl`.

Run the regression suite from the same directory.

```sh
python -m unittest discover -s tests -v
```

## Secrets configuration

For local development, set `GEMINI_API_KEY` in your environment or an untracked `.env` file beside `web_app.py`. The Gemini client also accepts a local `.streamlit/secrets.toml` file. In Community Cloud, enter the following format under **Advanced settings → Secrets** and replace the placeholder there.

```toml
GEMINI_API_KEY = "replace-with-your-own-key"
```

Keep real keys, secret files, account JSON, databases, and private uploads out of Git. Optional storage overrides are `FRANKE_ACCOUNT_DB`, `FRANKE_ENGINEERING_DB`, and `FRANKE_ENGINEERING_DATA_DIR`. [Streamlit secrets guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)

## Streamlit Community Cloud deployment

1. Push the source, bundled CSV files, and `requirements.txt` to a GitHub repository accessible from your Community Cloud workspace.
2. Create an app and select the repository and branch. Set the entry point to `teachSemicon1/web_app.py` if the app is in that subdirectory, or `web_app.py` if it is at the repository root.
3. Select Python 3.12 in **Advanced settings**, add the Gemini secret, and deploy. Check the app logs if dependencies or external datasets fail to load.

Community Cloud starts from the Git repository root and can find `requirements.txt` beside the entry point. Relative account paths are resolved from the working directory. Community Cloud does not guarantee durable local storage, so use demo data and treat hosted accounts, uploads, progress, and task checkpoints as disposable. [Deployment guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy) · [File organization](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/file-organization) · [Storage limitations](https://docs.streamlit.io/develop/concepts/connections/connecting-to-data)

## Project status

The two modes, project tools, and approval-based Miru workflows are implemented. Pausing or cancelling a plan allows in-flight steps to finish before dispatch stops. If task checkpoints survive a restart, an engineer can resume an interrupted plan from saved step results. Interrupted standalone training requires a new run.

Entrance animations, cross-project file management, and durable hosted storage remain future work. Confirm the GitHub repository layout, deployment branch, and live app URL before sharing deployment links.

My Files and chat attachments are future expansion areas for Frank.
