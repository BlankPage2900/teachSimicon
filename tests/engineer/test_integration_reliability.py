import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import engineer_planning as planning
from engineer_task_control import read_control
from engineering_data import modify_original_dataset, upload_dataset
from engineering_executor import execute_task
from engineering_history import confirm_task_cancellation, list_tasks, request_task_cancellation
from engineering_models import confirm_and_run_model, confirm_model_selection, prepare_model_selection
from engineering_permissions import get_permissions, save_permissions
from engineering_projects import create_project


CHAIN = [{"operation": tool, "arguments": {}} for tool in ("inspect_dataset", "predict_dataset", "plot_prediction")]


class IntegrationReliabilityTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.enterContext(patch.dict(os.environ, FRANKE_ENGINEERING_DB=str(root / "review.sqlite3"),
                                     FRANKE_ENGINEERING_DATA_DIR=str(root / "uploads")))
        self.user = "review-engineer"
        self.project = create_project(self.user, "Reliability review")
        self.project_id = self.project["project_id"]
        rows = "temperature,gap\n" + "".join(f"{i},{5 - i / 100}\n" for i in range(30))
        self.dataset = upload_dataset(self.user, self.project_id, "materials.csv", rows.encode())

    def _draft(self, steps, *, goal="Inspect, predict and plot the project data", model_run_id=None):
        with patch("engineer_planning._call_external_tool", return_value={"text": json.dumps({"steps": steps})}):
            return planning.draft_plan(self.user, self.project_id, goal,
                                       dataset_id=self.dataset["dataset_id"], model_run_id=model_run_id)

    def _model(self):
        request = prepare_model_selection(
            self.user, self.dataset["dataset_id"], "gap", features=["temperature"], task="regression",
            engineering_objective="Evaluate band gap", model_id="random_forest", parameters={"n_estimators": 10},
        )
        confirmation = request["confirmation_id"]
        summary = confirm_model_selection(self.user, confirmation)["summary"]
        return confirm_and_run_model(self.user, confirmation, summary=summary,
                                     confirm_and_run=True)["model_run_id"]

    def _wait(self, task_id, state):
        for _ in range(200):
            progress = read_control(self.user, task_id)
            if progress and progress["state"] == state:
                return progress
            time.sleep(0.05)
        self.fail(f"Expected {state}, got {progress}")

    def test_invented_parameters_and_unauthorized_provider_are_rejected(self):
        proposed = [{"operation": "predict_bandgap_varshni",
                     "arguments": {"formula": "AlN", "temperature": 300, "valley": "Gamma"}}]
        plan = self._draft(proposed, goal="Calculate a band gap using Varshni")
        self.assertIn("clarification", plan)
        self.assertFalse(list_tasks(self.user))
        with self.assertRaises(PermissionError):
            planning.draft_plan(self.user, self.project_id, "Calculate AlN at 300 K in the Gamma valley",
                                dataset_id=None, model_run_id=None)

    def test_revised_dataset_cannot_pass_an_approved_read(self):
        planned = self._draft(CHAIN[:1])
        settings = get_permissions(self.user)
        settings["operations"]["modify_original_data"] = "Automatic"
        save_permissions(self.user, settings)
        modify_original_dataset(self.user, self.dataset["dataset_id"],
                                [{"type": "select_columns", "columns": ["temperature"]}])
        with self.assertRaisesRegex(ValueError, "changed"):
            planning.start_plan(self.user, planned)
        result = execute_task(self.user, "inspect_dataset", project_id=self.project_id,
                              dataset_id=self.dataset["dataset_id"], expected_hash=planned["dataset_hash"])
        self.assertEqual(result["status"], "error")
        self.assertIn("changed", result["error"])

    def test_shared_reads_parallel_but_each_plan_owns_its_artifacts(self):
        model_id = self._model()
        plans = [self._draft(CHAIN, model_run_id=model_id) for _ in range(2)]
        gate = threading.Barrier(2, timeout=12)
        original = planning._run_step

        def inspect_claim(user, plan, step, inputs):
            control = read_control(user, plan["id"])
            if control["steps"][step["operation"]]["status"] != "Running":
                raise RuntimeError("Worker started before its claim was committed")
            if step["operation"] == "predict_dataset":
                gate.wait()
            return original(user, plan, step, inputs)

        self.assertFalse(planning._resource_conflict(plans[0], "inspect_dataset", "predict_dataset", {}))
        self.assertTrue(planning._resource_conflict(plans[0], "predict_dataset", "plot_prediction", {}))
        with patch("engineer_planning._run_step", side_effect=inspect_claim):
            task_ids = [planning.start_plan(self.user, plan) for plan in plans]
            for task_id in task_ids:
                self._wait(task_id, "Completed")
        folder = Path(self.project["storage_path"])
        self.assertEqual({path.name for path in folder.glob("miru_plan_*.csv")},
                         {f"{task_id}.csv" for task_id in task_ids})
        self.assertEqual({path.name for path in folder.glob("miru_plan_*.png")},
                         {f"{task_id}.png" for task_id in task_ids})

    def test_cancellation_drains_result_publication_and_blocks_downstream_chart(self):
        plan = self._draft(CHAIN, model_run_id=self._model())
        started, release = threading.Event(), threading.Event()
        original = planning._save_output

        def held_write(*args):
            started.set()
            if not release.wait(15):
                raise RuntimeError("Review test failed to release the result writer.")
            return original(*args)

        with patch("engineer_planning._save_output", side_effect=held_write):
            task_id = planning.start_plan(self.user, plan)
            try:
                self.assertTrue(started.wait(10))
                request_task_cancellation(task_id, self.user)
                result = confirm_task_cancellation(task_id, self.user, confirmed=True)
                self.assertFalse(result["cancelled"])
                self.assertNotIn("plot_prediction", self._wait(task_id, "Cancelling")["steps"])
            finally:
                release.set()
            control = self._wait(task_id, "Cancelled")
        self.assertEqual(control["steps"]["predict_dataset"]["status"], "Completed")
        self.assertNotIn("plot_prediction", control["steps"])
        self.assertTrue((Path(self.project["storage_path"]) / f"{task_id}.csv").exists())

    def test_runtime_permissions_gate_model_and_graph_steps(self):
        model_id = self._model()
        for operation, expected in (("predict_dataset", "Blocked"), ("plot_prediction", "Failed")):
            settings = get_permissions(self.user)
            settings["operations"] = {operation: "Prohibited"}
            save_permissions(self.user, settings)
            task_id = planning.start_plan(self.user, self._draft(CHAIN, model_run_id=model_id))
            steps = self._wait(task_id, "Failed")["steps"]
            self.assertEqual(steps[operation]["status"], "Failed")
            self.assertEqual(steps["plot_prediction"]["status"], expected)
            self.assertFalse((Path(self.project["storage_path"]) / f"{task_id}.png").exists())

    def test_graph_refuses_prediction_bytes_changed_after_publication(self):
        plan = self._draft(CHAIN, model_run_id=self._model())
        original = planning._save_output

        def changed_file(user_id, project_id, filename, payload):
            original(user_id, project_id, filename, payload)
            if filename.endswith(".csv"):
                (Path(self.project["storage_path"]) / filename).write_bytes(b"Input row,Prediction\n1,999\n")

        with patch("engineer_planning._save_output", side_effect=changed_file):
            task_id = planning.start_plan(self.user, plan)
            steps = self._wait(task_id, "Failed")["steps"]
        self.assertEqual(steps["predict_dataset"]["status"], "Completed")
        self.assertIn("changed after", steps["plot_prediction"]["details"]["reason"])
        self.assertFalse((Path(self.project["storage_path"]) / f"{task_id}.png").exists())
