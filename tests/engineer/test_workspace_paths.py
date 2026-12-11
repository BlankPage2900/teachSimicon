import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

from engineering_data import upload_dataset
from engineering_executor import execute_task
from engineering_history import list_tasks
from engineering_projects import get_project, list_projects
from engineering_store import connect


class EngineeringWorkspaceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.environment = {
            "FRANKE_ACCOUNT_DB": str(root / "accounts.json"),
            "FRANKE_ENGINEERING_DB": str(root / "engineering.sqlite3"),
            "FRANKE_ENGINEERING_DATA_DIR": str(root / "uploads"),
        }
        self.enterContext(patch.dict(os.environ, self.environment))

    def assert_page_ok(self, app):
        self.assertEqual([item.message for item in app.exception], [])
        self.assertEqual([item.value for item in app.error], [])

    def click(self, app, label):
        next(button for button in app.button if button.label == label).click().run()
        self.assert_page_ok(app)

    def selectbox(self, app, label):
        return next(widget for widget in app.selectbox if widget.label == label)

    def test_workspace_prediction_and_learning_navigation(self):
        app_path = Path(__file__).resolve().parents[2] / "web_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        self.click(app, "Register")
        self.assertTrue(app.button(key="register_submit").disabled)
        self.click(app, "Terms & Conditions")
        self.click(app, "Close")
        self.assertFalse(app.checkbox(key="register_agreed").value)
        app.checkbox(key="register_agreed").check().run()
        self.assertFalse(app.button(key="register_submit").disabled)
        app.checkbox(key="register_agreed").uncheck().run()
        self.assertTrue(app.button(key="register_submit").disabled)
        app.checkbox(key="register_agreed").check().run()
        app.text_input(key="register_username").set_value("engineer-test").run()
        self.click(app, "Terms & Conditions")
        self.click(app, "Close")
        self.assertTrue(app.checkbox(key="register_agreed").value)
        self.assertEqual(app.text_input(key="register_username").value, "engineer-test")
        app.button(key="register_submit").click().run()
        self.assertEqual(app.error[0].value, "Please fill in all fields.")
        self.assertTrue(app.checkbox(key="register_agreed").value)
        for field, value in zip(app.text_input, ("engineer-test", "password123", "password123"), strict=True):
            field.set_value(value)
        self.click(app, "Create Account")
        user_id = app.session_state.user_id
        app.session_state[f"frank_saved_mode_{user_id}"] = "Learning Mode"
        self.click(app, "Account")
        self.click(app, "Logout")
        self.click(app, "Login")
        for field, value in zip(app.text_input, ("engineer-test", "password123"), strict=True):
            field.set_value(value)
        self.click(app, "Login")
        self.assertEqual(app.session_state.user_id, user_id)
        self.assertEqual(app.session_state.page, "chat")
        self.assertIn("Creator Mode", [button.label for button in app.button])
        self.assertTrue(app.chat_input)
        self.assertFalse(app.get("file_uploader"))
        self.click(app, "Collapse sidebar")
        self.assertTrue(app.session_state.blank_page_compact)
        self.click(app, "Expand")
        self.assertFalse(app.session_state.blank_page_compact)
        app.sidebar.radio[0].set_value("Fun Fact Magazine").run()
        self.assertEqual(app.session_state.page, "learning_magazine")
        self.assertIn("Fun Fact Magazine", [title.value for title in app.title])
        self.assertFalse(app.chat_input)
        self.click(app, "Back to Frank")
        self.assertTrue(app.chat_input)

        self.click(app, "Settings")
        self.click(app, "Open Miru")
        self.click(app, "Cancel")
        self.assertEqual(app.session_state.page, "settings")
        self.click(app, "Back")
        self.click(app, "Creator Mode")
        self.click(app, "Cancel")
        self.assertEqual(app.session_state.page, "chat")
        self.click(app, "Settings")
        self.click(app, "Open Miru")
        self.click(app, "Confirm")
        self.assertEqual(app.sidebar.radio[0].value, "Miru")
        app.sidebar.radio[0].set_value("Workspace").run()
        self.click(app, "Start a New Project")
        app.text_input[0].set_value("Semiconductor test")
        self.click(app, "Create Project")
        project_id = list_projects(user_id)[0]["project_id"]
        self.assertIn("Band-gap model run", [node.value for node in app.subheader])

        def show(page):
            self.click(app, f"Open {page}")

        show("Dataset")
        self.assertTrue(any("no saved datasets" in node.value for node in app.info))
        upload_dataset(user_id, project_id, "materials.csv", b"formula,gap\nAlN,4.9\nGaAs,1.52\n")
        app.run()
        self.assert_page_ok(app)
        self.assertEqual(app.dataframe[0].value["formula"].tolist(), ["AlN", "GaAs"])
        show("Prediction")
        self.selectbox(app, "Material").set_value("AlN").run()
        self.assert_page_ok(app)
        self.selectbox(app, "Valley").set_value("Gamma")
        self.click(app, "Predict")
        self.assertEqual(app.metric[0].value, "4.8407 eV")
        self.assertEqual(list_tasks(user_id, project_id=project_id)[0]["status"], "Completed")
        self.click(app, "View task details")
        self.assertIn("Task details", [title.value for title in app.title])
        self.click(app, "Back to workspace")
        show("Prediction")
        view = json.loads(get_project(user_id, project_id)["workspace_view_json"])
        self.assertEqual(view["open_pages"], ["Models", "Dataset", "Prediction"])
        show("Models")
        self.assertIn("Band-gap model run", [node.value for node in app.subheader])
        self.click(app, "Back to Learning Mode")
        self.assertEqual(app.session_state.page, "chat")
        self.click(app, "Creator Mode")
        self.click(app, "Confirm")
        self.click(app, "Don't Restore")
        self.assertNotIn("Band-gap model run", [node.value for node in app.subheader])
        with connect() as db:
            snapshot = db.execute("SELECT * FROM engineering_workspace_snapshots").fetchone()
            self.assertEqual(snapshot["active_project_id"], project_id)
            self.assertTrue(snapshot["last_closed_at"])
            self.assertEqual(snapshot["restorable"], 1)
        self.click(app, "Back to Learning Mode")
        self.click(app, "Creator Mode")
        self.click(app, "Confirm")
        self.click(app, "Restore")
        self.assertIn("Band-gap model run", [node.value for node in app.subheader])
        self.click(app, "Prediction")
        self.assertEqual(self.selectbox(app, "Material").value, "AlN")
        app.button(key=f"close_{project_id}_Prediction").click().run()
        self.assert_page_ok(app)
        self.assertEqual(json.loads(get_project(user_id, project_id)["workspace_view_json"])["open_pages"],
                         ["Models", "Dataset"])
        show("Prediction")
        self.assertEqual(self.selectbox(app, "Material").value, "AlN")

    def test_model_worker_continues_after_closing_tab_and_leaving_mode(self):
        entered = threading.Event()
        release = threading.Event()
        fingerprint = {"sha256": "test", "rows": 30, "features": ["x"]}

        def evaluate(*_args):
            entered.set()
            if not release.wait(20):
                raise TimeoutError("Test did not release the model worker")
            return {"rows_used": 30, "best_model": "Random Forest", "results": {"Random Forest": 0.2}}

        app = AppTest.from_string(
            "from engineering_mode import render_engineering_mode\nrender_engineering_mode('engineer')",
            default_timeout=20,
        ).run()
        app.sidebar.radio[0].set_value("Workspace").run()
        self.click(app, "Start a New Project")
        app.text_input[0].set_value("Background task test")
        self.click(app, "Create Project")
        project_id = list_projects("engineer")[0]["project_id"]
        with (
            patch("engineering_models._existing_model_data_fingerprint", return_value=fingerprint),
            patch("blankpage_shared.material_data.load_material_training_data", return_value=pd.DataFrame()),
            patch("engineer_predictor.evaluate_bandgap_models", side_effect=evaluate),
        ):
            try:
                self.click(app, "Confirm request and review parameters")
                self.click(app, "Confirm & Run")
                self.assertTrue(entered.wait(5))
                self.click(app, "Open Dataset")
                app.button(key=f"close_{project_id}_Models").click().run()
                self.assert_page_ok(app)
                self.click(app, "Beginner Friendly")
                self.assertEqual(list_tasks("engineer", project_id=project_id)[0]["status"], "Running")
            finally:
                release.set()
                for _ in range(100):
                    if list_tasks("engineer", project_id=project_id)[0]["status"] != "Running":
                        break
                    time.sleep(0.05)
        self.assertEqual(list_tasks("engineer", project_id=project_id)[0]["status"], "Completed")
        self.click(app, "Restore")
        self.click(app, "Open Models")
        self.assertIn("Model run results", [node.value for node in app.subheader])

    def test_project_dataset_version_trains_and_predicts(self):
        from engineering_models import get_model_run_history
        from engineering_projects import create_project
        from engineering_data import load_dataset, search_datasets

        project = create_project("engineer", "Selected data workflow")
        project_id = project["project_id"]
        rows = "temperature,gap\n" + "".join(f"{i},{5 - i / 100}\n" for i in range(40)) + "0,5.0\n"
        original = upload_dataset("engineer", project_id, "bandgap.csv", rows.encode())
        app = AppTest.from_string(
            "from engineering_mode import render_engineering_mode\nrender_engineering_mode('engineer')",
            default_timeout=30,
        ).run()
        app.sidebar.radio[0].set_value("Workspace").run()
        self.click(app, "Reopen")
        self.click(app, "Open Dataset")
        self.click(app, "Create version without duplicate rows")
        derived, source = search_datasets("engineer", project_id=project_id)
        self.assertEqual(source["dataset_id"], original["dataset_id"])
        self.assertEqual(derived["source_dataset_id"], original["dataset_id"])
        self.assertEqual(len(load_dataset("engineer", original["dataset_id"])), 41)
        self.assertEqual(len(load_dataset("engineer", derived["dataset_id"])), 40)

        self.selectbox(app, "Project file").set_value(source["dataset_id"])
        self.click(app, "Use project file")
        self.assertEqual(self.selectbox(app, "Saved dataset").value, source["dataset_id"])
        self.selectbox(app, "Project file").set_value(derived["dataset_id"])
        self.click(app, "Use project file")
        self.click(app, "Open Models")
        self.assertEqual(self.selectbox(app, "Project dataset").value, derived["dataset_id"])
        next(widget for widget in app.selectbox if widget.label == "Target column").set_value("gap").run()
        app.multiselect[0].set_value(["temperature"]).run()
        next(widget for widget in app.checkbox if widget.label == "Customize training parameters").check().run()
        next(widget for widget in app.number_input if widget.label == "Number of estimators").set_value(12)
        self.assert_page_ok(app)
        self.click(app, "Review training plan")
        self.click(app, "Confirm model selection")
        self.click(app, "Train project model")
        for _ in range(200):
            task = next(item for item in list_tasks("engineer", project_id=project_id)
                        if item["title"] == "Train project model")
            if task["status"] not in {"Pending", "Running"}:
                break
            time.sleep(0.05)
        self.assertEqual(task["status"], "Completed", task)
        app.run()
        self.assert_page_ok(app)
        run, = get_model_run_history("engineer", project_id=project_id)
        self.assertEqual(run["dataset_id"], derived["dataset_id"])
        self.assertEqual(run["configuration"]["features"], ["temperature"])
        self.assertEqual(run["configuration"]["parameters"]["n_estimators"], 12)
        self.assertIn("mae", run["result"]["metrics"])
        self.click(app, "Open Prediction")
        self.assertEqual(self.selectbox(app, "Prediction dataset").value, derived["dataset_id"])
        self.click(app, "Run dataset prediction")
        self.assertEqual(len(app.dataframe[0].value), 40)
        self.assertTrue(app.dataframe[0].value["Predicted gap"].between(4.6, 5.0).all())
        self.click(app, "Open Graphs")
        self.assertEqual(self.selectbox(app, "Graph dataset").value, derived["dataset_id"])
        self.selectbox(app, "Graph source").set_value("Latest prediction").run()
        self.click(app, "Generate and save graph")
        view = json.loads(get_project("engineer", project_id)["workspace_view_json"])
        path = Path(project["storage_path"]) / view["graph_settings"]["filename"]
        self.assertEqual(path.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        self.click(app, "Close Workspace")
        self.click(app, "Reopen")
        self.assertTrue(app.get("download_button"))

        other_project = create_project("engineer", "Separate project")
        excluded = execute_task(
            "engineer", "predict_dataset", project_id=other_project["project_id"],
            model_run_id=run["model_run_id"], dataset_id=derived["dataset_id"],
        )
        self.assertEqual(excluded["status"], "error")

    def test_varshni_executor_does_not_import_learning_or_matminer(self):
        subprocess.run([sys.executable, "-c", """
import sys
from engineering_executor import execute_task

result = execute_task("engineer", "predict_bandgap_varshni", formula="AlN", temperature=300, valley="Gamma")
assert result["status"] == "completed", result
assert abs(result["result"] - 4.8407) < 1e-9, result
for name in ("learning_predictor", "learning_analyzer", "learning_plotter", "learning_llm", "learning_profile", "matminer"):
    assert name not in sys.modules, name
"""], check=True)

    def test_engineering_graph_exports_png_in_private_artifacts(self):
        # Exercise the bundled data fallback without downloading Matminer data.
        with patch("blankpage_shared.material_lookup.load_material_training_data",
                   return_value=pd.DataFrame(columns=["formula"])):
            result = execute_task(
                "engineer", "plot_material", materials=["AlN"],
                x_property="Temperature_K", y_property="Band_Gap_eV",
                graph_type="scatter", title="AlN band gap",
            )
        self.assertEqual(result["status"], "completed", result)
        file_path = Path(result["result"]["file_path"])
        self.assertTrue(file_path.is_relative_to(self.environment["FRANKE_ENGINEERING_DATA_DIR"]))
        self.assertEqual(file_path.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
