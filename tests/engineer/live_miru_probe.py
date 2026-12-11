"""Explicit Gemini smoke test. Sends three synthetic engineering prompts."""

import os
import tempfile
from pathlib import Path

from engineer_planning import draft_plan
from engineering_data import upload_dataset
from engineering_history import list_tasks
from engineering_models import confirm_and_run_model, confirm_model_selection, prepare_model_selection
from engineering_permissions import authorize_external_tool
from engineering_projects import create_project


def main():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        os.environ.update(FRANKE_ENGINEERING_DB=str(root / "probe.sqlite"),
                          FRANKE_ENGINEERING_DATA_DIR=str(root / "uploads"))
        user = "synthetic-planning-verification"
        project_id = create_project(user, "Synthetic planning verification")["project_id"]
        authorize_external_tool(user, "gemini_text")
        first = draft_plan(
            user, project_id, "Calculate the band gap of AlN at 300 K in the Gamma valley using Varshni.",
            dataset_id=None, model_run_id=None,
        )
        assert first.get("steps") == [{
            "operation": "predict_bandgap_varshni",
            "arguments": {"formula": "AlN", "temperature": 300, "valley": "Gamma"},
        }], "Unexpected Varshni plan"
        print("PASS: Varshni plan preserves the material, temperature and valley.", flush=True)

        ambiguous = draft_plan(
            user, project_id, "Use the Varshni equation to calculate a band gap.", dataset_id=None, model_run_id=None,
        )
        assert ambiguous.get("clarification"), "Expected a request for missing Varshni parameters"
        print("PASS: Ambiguous goal produces a clarification.", flush=True)

        rows = "temperature,gap\n" + "".join(f"{i},{5 - i / 100}\n" for i in range(30))
        dataset_id = upload_dataset(user, project_id, "synthetic.csv", rows.encode())["dataset_id"]
        request = prepare_model_selection(user, dataset_id, "gap", features=["temperature"], task="regression",
                                          engineering_objective="Test fitting", model_id="random_forest",
                                          parameters={"n_estimators": 10})
        confirmation_id = request["confirmation_id"]
        summary = confirm_model_selection(user, confirmation_id)["summary"]
        run_id = confirm_and_run_model(user, confirmation_id, summary=summary, confirm_and_run=True)["model_run_id"]
        chain = draft_plan(
            user, project_id, "Inspect my selected dataset, predict using my selected model, then chart the predictions.",
            dataset_id=dataset_id, model_run_id=run_id,
        )
        assert [step["operation"] for step in chain.get("steps", [])] == [
            "inspect_dataset", "predict_dataset", "plot_prediction",
        ], "Unexpected dependency order"
        assert not list_tasks(user, project_id=project_id), "Drafting unexpectedly created a task"
        print("PASS: Multi-tool plan preserves dependency order and does not execute.", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("LIVE PROBE FAILED:", type(error).__name__, getattr(error, "code", None), flush=True)
        raise SystemExit(1) from None
