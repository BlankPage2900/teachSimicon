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

from streamlit.testing.v1 import AppTest

import engineer_planning as planning
from engineer_task_control import read_control, register_worker, request_control
from engineering_data import upload_dataset
from engineering_history import create_task, get_task, list_history, start_task
from engineering_models import confirm_and_run_model, confirm_model_selection, prepare_model_selection
from engineering_permissions import get_permissions, save_permissions
from engineering_projects import create_project
from engineering_store import connect


INSPECT = {"operation": "inspect_dataset", "arguments": {}}
PREDICT = {"operation": "predict_dataset", "arguments": {}}
PLOT = {"operation": "plot_prediction", "arguments": {}}
VARSHNI = {"operation": "predict_bandgap_varshni",
           "arguments": {"formula": "AlN", "temperature": 300, "valley": "Gamma"}}


class TaskControlTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.enterContext(patch.dict(os.environ, FRANKE_ENGINEERING_DB=str(root / "control.sqlite3"),
                                     FRANKE_ENGINEERING_DATA_DIR=str(root / "uploads")))
        self.user = "engineer"
        self.project = create_project(self.user, "Task control")["project_id"]
        rows = "temperature,gap\n" + "".join(f"{i},{5 - i / 100}\n" for i in range(30))
        self.dataset = upload_dataset(self.user, self.project, "materials.csv", rows.encode())

    def plan(self, steps, *, model_run=None):
        with patch("engineer_planning._call_external_tool", return_value={"text": json.dumps({"steps": steps})}):
            return planning.draft_plan(self.user, self.project,
                                       "Inspect project data; calculate AlN at 300 K in the Gamma valley if planned.",
                                       dataset_id=self.dataset["dataset_id"], model_run_id=model_run)

    def wait_state(self, task_id, expected):
        for _ in range(200):
            observed = read_control(self.user, task_id)["state"]
            if observed == expected:
                return
            time.sleep(0.05)
        self.fail(f"Expected {expected}, got {observed}")

    def train_model(self):
        selection = prepare_model_selection(
            self.user, self.dataset["dataset_id"], "gap", features=["temperature"], task="regression",
            engineering_objective="Estimate band gap", model_id="random_forest", parameters={"n_estimators": 10},
        )
        confirmation = selection["confirmation_id"]
        summary = confirm_model_selection(self.user, confirmation)["summary"]
        return confirm_and_run_model(self.user, confirmation, summary=summary,
                                     confirm_and_run=True)["model_run_id"]

    def test_parallel_pause_resume_and_cancel_use_safe_boundaries(self):
        plan = self.plan([INSPECT, PREDICT, VARSHNI], model_run=self.train_model())
        inspect_entered, varshni_entered, release = threading.Event(), threading.Event(), threading.Event()
        original = planning._run_step
        for final_state in ("Completed", "Cancelled"):
            inspect_entered.clear()
            varshni_entered.clear()
            release.clear()
            calls = []

            def controlled(user, prepared, step, inputs):
                operation = step["operation"]
                calls.append(operation)
                if step == INSPECT:
                    inspect_entered.set()
                    self.assertTrue(release.wait(15))
                elif step == VARSHNI:
                    varshni_entered.set()
                    self.assertTrue(release.wait(15))
                return original(user, prepared, step, inputs)

            plan = plan | {"id": "miru_plan_" + ("1" if final_state == "Completed" else "2") * 24}
            with patch("engineer_planning._run_step", side_effect=controlled):
                task_id = planning.start_plan(self.user, plan)
                try:
                    self.assertTrue(inspect_entered.wait(5))
                    self.assertTrue(varshni_entered.wait(5))
                    request_control(self.user, task_id, "pause")
                    self.wait_state(task_id, "Pausing")
                    self.assertNotIn("predict_dataset", calls)
                finally:
                    release.set()
                self.wait_state(task_id, "Paused")
                self.assertNotIn("predict_dataset", calls)
                if final_state == "Completed":
                    planning.resume_plan(self.user, task_id)
                else:
                    request_control(self.user, task_id, "cancel")
                self.wait_state(task_id, final_state)
            self.assertEqual(calls.count("inspect_dataset"), 1)
            self.assertEqual(calls.count("predict_bandgap_varshni"), 1)
            self.assertEqual(calls.count("predict_dataset"), int(final_state == "Completed"))
            self.assertEqual(get_task(task_id, self.user)["status"],
                             "Completed" if final_state == "Completed" else "Task Not Complete")

    def test_ui_revision_needs_pause_consent_and_new_approval(self):
        plan = self.plan([INSPECT, PREDICT], model_run=self.train_model())
        entered, release = threading.Event(), threading.Event()
        original = planning._run_step

        def delayed(user, prepared, step, inputs):
            if step == INSPECT:
                entered.set()
                self.assertTrue(release.wait(25))
            return original(user, prepared, step, inputs)

        settings = get_permissions(self.user)
        settings["authorized_external_tools"] = ["gemini_text"]
        save_permissions(self.user, settings)
        with patch("engineer_planning._run_step", side_effect=delayed):
            task_id = planning.start_plan(self.user, plan)
            try:
                self.assertTrue(entered.wait(5))
                app = AppTest.from_string(
                    "from engineer_plan_ui import render_task_planning\n"
                    "render_task_planning('engineer', 'test', authorized=True)", default_timeout=15,
                ).run()
                app.selectbox[0].set_value(self.project).run()

                def click(label):
                    next(button for button in app.button if button.label == label).click().run()
                    self.assertFalse(app.exception, list(app.exception))
                    self.assertFalse(app.error, list(app.error))

                click("Request plan changes")
                self.wait_state(task_id, "Running")
                click("Keep original plan running")
                self.wait_state(task_id, "Running")
                click("Request plan changes")
                click("Allow pause for revision")
                self.wait_state(task_id, "Pausing for revision")
            finally:
                release.set()
            self.wait_state(task_id, "Revision ready")
        app.run()
        next(item for item in app.text_area if item.label == "Changes to pending steps").set_value("Add a chart.")
        with patch("engineer_planning._call_external_tool",
                   return_value={"text": json.dumps({"steps": [INSPECT, PREDICT, PLOT]})}):
            click("Draft revised plan")
        self.assertEqual(read_control(self.user, task_id)["plan"]["steps"], [INSPECT, PREDICT])
        click("Approve revised plan and resume")
        self.wait_state(task_id, "Completed")
        self.assertEqual(read_control(self.user, task_id)["plan"]["steps"], [INSPECT, PREDICT, PLOT])
        history = list_history(self.user, project_id=self.project, task_id=task_id)
        self.assertIn("miru_revision_approved", [row["action"] for row in history])
        self.assertEqual([row["details"].get("operation") for row in history].count("inspect_dataset"), 1)

    def test_new_process_recovers_checkpoints_without_repeating_committed_work(self):
        plan = self.plan([INSPECT, VARSHNI])
        task_id = plan["id"]
        create_task(self.user, self.project, planning.PLAN_MODULE, "Restart verification", task_id=task_id)
        start_task(task_id, self.user)
        register_worker(task_id, "stopped-process", plan)
        with connect() as db:
            db.execute("UPDATE engineering_task_checkpoints SET lease_until=0,steps_json=? WHERE task_id=?",
                       (json.dumps({"inspect_dataset": {"status": "Completed", "details": self.dataset},
                                    "predict_bandgap_varshni": {"status": "Running", "details": {}}}), task_id))
        child = subprocess.run([sys.executable, "-c",
                                "import sys; from engineer_task_control import read_control; "
                                "print(read_control('engineer', sys.argv[1])['state'])", task_id],
                               check=True, capture_output=True, text=True)
        self.assertEqual(child.stdout.strip(), "Interrupted")
        self.assertEqual(read_control(self.user, task_id)["steps"]["inspect_dataset"]["status"], "Completed")
        with patch("engineer_planning._run_step", wraps=planning._run_step) as worker:
            planning.resume_plan(self.user, task_id)
            self.wait_state(task_id, "Completed")
            self.assertEqual([call.args[2] for call in worker.call_args_list], [VARSHNI])

        standalone = create_task(self.user, self.project, "Model", "Standalone training")["task_id"]
        start_task(standalone, self.user)
        register_worker(standalone, "stopped-training")
        with connect() as db:
            db.execute("UPDATE engineering_task_checkpoints SET lease_until=0 WHERE task_id=?", (standalone,))
        self.assertEqual(read_control(self.user, standalone)["state"], "Interrupted")
        self.assertEqual(get_task(standalone, self.user)["status"], "Task Not Complete")
