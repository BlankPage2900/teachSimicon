import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from engineer_planning import _save_output, draft_plan, retry_plan, start_plan
from engineering_data import upload_dataset
from engineering_history import get_task, list_history, list_tasks
from engineering_models import confirm_and_run_model, confirm_model_selection, prepare_model_selection
from engineering_permissions import get_permissions, save_permissions
from engineering_projects import create_project


FULL_PLAN = [
    {"operation": "inspect_dataset", "arguments": {}},
    {"operation": "predict_dataset", "arguments": {}},
    {"operation": "plot_prediction", "arguments": {}},
]
VARSHNI = {"operation": "predict_bandgap_varshni",
           "arguments": {"formula": "AlN", "temperature": 300, "valley": "Gamma"}}


class MiruPlanningTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.enterContext(patch.dict(os.environ, FRANKE_ENGINEERING_DB=str(root / "test.sqlite3"),
                                     FRANKE_ENGINEERING_DATA_DIR=str(root / "uploads")))
        self.user = "engineer"
        self.project = create_project(self.user, "Planner test")
        rows = "temperature,gap\n" + "".join(f"{i},{5 - i / 100}\n" for i in range(30))
        self.dataset_id = upload_dataset(
            self.user, self.project["project_id"], "private-material.csv", rows.encode(),
        )["dataset_id"]

    def _train(self):
        selection = prepare_model_selection(
            self.user, self.dataset_id, "gap", features=["temperature"], task="regression",
            engineering_objective="Predict the gap", model_id="random_forest", parameters={"n_estimators": 10},
        )
        confirmation_id = selection["confirmation_id"]
        summary = confirm_model_selection(self.user, confirmation_id)["summary"]
        return confirm_and_run_model(self.user, confirmation_id, summary=summary,
                                     confirm_and_run=True)["model_run_id"]

    def _terminal(self, task_id):
        for _ in range(200):
            status = get_task(task_id, self.user)["status"]
            if status not in {"Pending", "Running"}:
                return status
            time.sleep(0.05)
        self.fail("Plan did not finish within the test deadline.")

    def test_miru_chat_keeps_messages_across_workspace_navigation(self):
        settings = get_permissions(self.user)
        settings["authorized_external_tools"] = ["gemini_text"]
        save_permissions(self.user, settings)
        app = AppTest.from_string(
            "from engineering_mode import render_engineering_mode\nrender_engineering_mode('engineer')",
            default_timeout=25,
        ).run()
        next(button for button in app.button if button.label == "Get started").click().run()
        reply = "A good first step is to **check the units**."
        with patch("engineering_executor._call_external_tool", return_value={"text": reply}) as provider:
            app.chat_input[0].set_value("Where should I start?").run()
        self.assertTrue(provider.call_args.kwargs["conversational"])
        self.assertFalse(app.exception, list(app.exception))
        self.assertEqual([message.name for message in app.chat_message], ["You", "Miru"])
        self.assertIn(reply, [item.value for item in app.markdown])
        app.sidebar.radio[0].set_value("Workspace").run()
        self.assertFalse(app.chat_input)
        app.sidebar.radio[0].set_value("Miru").run()
        self.assertIn(reply, [item.value for item in app.markdown])

    def test_miru_ui_reviews_then_runs_real_tool_chain(self):
        model_run_id = self._train()
        project_id = self.project["project_id"]
        settings = get_permissions(self.user)
        settings["authorized_external_tools"] = ["gemini_text"]
        save_permissions(self.user, settings)
        app = AppTest.from_string(
            "from engineering_mode import render_engineering_mode\nrender_engineering_mode('engineer')",
            default_timeout=25,
        ).run()

        def click(label):
            next(button for button in app.button if button.label == label).click().run()
            self.assertFalse(app.exception, list(app.exception))
            self.assertFalse(app.error, list(app.error))

        click("Get started")
        next(widget for widget in app.radio if widget.label == "Miru mode").set_value("Task planning").run()
        app.selectbox[0].set_value(project_id).run()
        app.selectbox[1].set_value(self.dataset_id)
        app.selectbox[2].set_value(model_run_id)
        app.text_area[0].set_value("Inspect my selected data, predict, and graph the result.")
        with patch("engineer_planning._call_external_tool",
                   return_value={"text": json.dumps({"steps": FULL_PLAN})}) as planner:
            click("Draft task plan")
        self.assertFalse(list_tasks(self.user, project_id=project_id))
        prompt = planner.call_args.args[2]
        self.assertNotIn(self.dataset_id, prompt)
        self.assertNotIn(model_run_id, prompt)
        self.assertNotIn("private-material.csv", prompt)

        click("Approve and run plan")
        task_id = next(row["task_id"] for row in list_tasks(self.user, project_id=project_id)
                       if row["module"] == "Miru Plan")
        self.assertEqual(self._terminal(task_id), "Completed")
        app.run()
        self.assertFalse(app.exception, list(app.exception))
        self.assertEqual(len(app.get("download_button")), 2)
        folder = Path(self.project["storage_path"])
        self.assertEqual(len((folder / f"{task_id}.csv").read_text().splitlines()), 31)
        self.assertEqual((folder / f"{task_id}.png").read_bytes()[:8], b"\x89PNG\r\n\x1a\n")

    def test_rejects_unknown_tools_and_continues_independent_steps(self):
        project_id = self.project["project_id"]
        run_id = self._train()
        with patch("engineer_planning._call_external_tool", return_value={
            "text": json.dumps({"steps": [{"operation": "modify_original_data", "arguments": {}}]}),
        }):
            with self.assertRaisesRegex(ValueError, "unsupported"):
                draft_plan(self.user, project_id, "modify data", dataset_id=self.dataset_id, model_run_id=run_id)
        self.assertFalse(list_tasks(self.user, project_id=project_id))
        settings = get_permissions(self.user)
        settings["operations"]["inspect_dataset"] = "Prohibited"
        save_permissions(self.user, settings)
        with patch("engineer_planning._call_external_tool", return_value={
            "text": json.dumps({"steps": FULL_PLAN + [VARSHNI]}),
        }):
            plan = draft_plan(self.user, project_id, "Inspect, predict, and graph; calculate AlN Gamma at 300 K",
                              dataset_id=self.dataset_id, model_run_id=run_id)
        task_id = start_plan(self.user, plan)
        self.assertEqual(start_plan(self.user, plan), task_id)
        self.assertEqual(self._terminal(task_id), "Failed")
        records = list_history(self.user, project_id=project_id, task_id=task_id, history_type="working")
        by_operation = {record["details"]["operation"]: record for record in records}
        self.assertEqual(
            {operation: record["execution_status"] for operation, record in by_operation.items()},
            {"inspect_dataset": "Failed", "predict_dataset": "Blocked", "plot_prediction": "Blocked",
             "predict_bandgap_varshni": "Completed"},
        )
        self.assertAlmostEqual(by_operation["predict_bandgap_varshni"]["details"]["band_gap_ev"], 4.8407)

        settings["operations"].pop("inspect_dataset")
        save_permissions(self.user, settings)
        task_count = len(list_tasks(self.user, project_id=project_id))
        retry = retry_plan(self.user, task_id)
        self.assertEqual(retry["retry_of"], task_id)
        self.assertNotEqual(retry["id"], task_id)
        self.assertEqual(retry["steps"], plan["steps"])
        self.assertEqual(len(list_tasks(self.user, project_id=project_id)), task_count)
        retry_id = start_plan(self.user, retry)
        self.assertEqual(self._terminal(retry_id), "Completed")
        self.assertEqual(get_task(task_id, self.user)["status"], "Failed")
        self.assertEqual(list_history(self.user, project_id=project_id, task_id=task_id,
                                      history_type="working"), records)
        retry_file = Path(self.project["storage_path"]) / f"{retry_id}.csv"
        self.assertEqual(len(retry_file.read_text().splitlines()), 31)

    def test_result_is_not_published_if_atomic_replace_fails(self):
        folder = Path(self.project["storage_path"])
        filename = "miru_plan_123456789012345678901234.csv"
        with patch("engineer_planning.Path.replace", side_effect=OSError("Simulated write failure")):
            with self.assertRaisesRegex(OSError, "Simulated write failure"):
                _save_output(self.user, self.project["project_id"], filename, b"Input row,Prediction\n1,4.2\n")
        self.assertFalse((folder / filename).exists())
        self.assertEqual(list(folder.glob(".miru-*")), [])
