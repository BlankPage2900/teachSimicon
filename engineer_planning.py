"""Miru's bounded, Engineer-approved tool plans and background execution."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import secrets
import tempfile
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from threading import Thread

from engineer_task_control import LEASE_SECONDS, audit, checkpoint, read_control, register_approved_plan, settle

from engineering_data import get_dataset
from engineering_executor import _call_external_tool, execute_task
from engineering_history import get_task, list_history
from engineering_models import get_model_run_history
from engineering_permissions import PermissionDenied, get_permissions
from engineering_projects import get_project
from engineering_storage import project_storage_path


PLAN_MODULE = "Miru Plan"
TOOL_LABELS = {
    "inspect_dataset": "Inspect the selected dataset",
    "predict_dataset": "Run the selected model on the inspected dataset",
    "plot_prediction": "Generate a chart from the preceding prediction",
    "predict_bandgap_varshni": "Calculate a band gap using Varshni",
}
DEPENDENCIES = {"predict_dataset": "inspect_dataset", "plot_prediction": "predict_dataset"}
PLAN_ID = re.compile(r"miru_plan_[0-9a-f]{24}")


def draft_plan(user_id: str, project_id: str, goal: str, *, dataset_id: str | None,
               model_run_id: str | None) -> dict:
    get_project(user_id, project_id)
    goal = goal.strip()
    if not 1 <= len(goal) <= 1000:
        raise ValueError("Describe your goal in 1 to 1,000 characters.")
    instruction = """Draft a plan for the Engineer's goal. Return JSON only.
Return {"steps":[{"operation":"inspect_dataset","arguments":{}}]} using one to four distinct operations.
Available operations:
- inspect_dataset: arguments {}. Inspects the dataset the Engineer selects in the app.
- predict_dataset: arguments {}. Requires inspect_dataset first; uses the selected saved model.
- plot_prediction: arguments {}. Requires predict_dataset first.
- predict_bandgap_varshni: arguments {"formula":"AlN","temperature":300,"valley":"Gamma"}.
For Varshni, the Engineer must specify material formula, temperature in kelvin, and valley.
Use only operations that advance the stated goal. Do not choose files, model IDs, or values the
Engineer did not provide. No tool is executed at this stage. If the request is ambiguous or
requires unsupported tools, return {"clarification":"Ask the Engineer a concise question"}.

Engineer goal:
"""
    response = _call_external_tool(user_id, "gemini_text", instruction + goal, json_output=True)
    try:
        proposal = json.loads(response["text"])
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("Miru returned an unreadable plan. Try describing the goal again.") from error
    if isinstance(proposal, dict) and set(proposal) == {"clarification"}:
        question = proposal["clarification"]
        if isinstance(question, str) and question.strip():
            return {"clarification": question[:500]}
    if not isinstance(proposal, dict) or set(proposal) != {"steps"}:
        raise ValueError("Miru returned an unsupported plan.")
    plan = {
        "id": "miru_plan_" + secrets.token_hex(12), "project_id": project_id, "goal": goal,
        "dataset_id": dataset_id, "model_run_id": model_run_id, "steps": proposal["steps"],
    }
    _validate_plan(user_id, plan)
    for step in plan["steps"]:
        if step["operation"] == "predict_bandgap_varshni" and not _explicit_varshni_inputs(goal, step["arguments"]):
            return {"clarification": "Please specify the material formula, numeric temperature in kelvin, and valley."}
    if any(step["operation"] == "inspect_dataset" for step in plan["steps"]):
        plan["dataset_hash"] = get_dataset(user_id, dataset_id)["content_hash"]
    return plan


def _explicit_varshni_inputs(goal: str, arguments: dict) -> bool:
    def mentions(value: str) -> bool:
        return bool(re.search(rf"(?<![A-Za-z0-9]){re.escape(value.strip())}(?![A-Za-z0-9])",
                              goal, flags=re.IGNORECASE))

    valley = arguments["valley"]
    greek = {"gamma": "Γ", "delta": "Δ"}
    temperatures = [
        float(value) for value in re.findall(
            r"(?<![A-Za-z0-9.])([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*(?:kelvin|开尔文|K)(?![A-Za-z])",
            goal, flags=re.IGNORECASE,
        )
    ]
    valley_named = mentions(valley) or (valley.casefold() in greek and mentions(greek[valley.casefold()]))
    return mentions(arguments["formula"]) and valley_named and arguments["temperature"] in temperatures


def _validate_plan(user_id: str, plan: dict) -> None:
    if not PLAN_ID.fullmatch(plan["id"]):
        raise ValueError("The plan ID is invalid.")
    get_project(user_id, plan["project_id"])
    steps = plan["steps"]
    if not isinstance(steps, list) or not 1 <= len(steps) <= len(TOOL_LABELS):
        raise ValueError("A plan must contain one to four supported steps.")
    seen = set()
    for step in steps:
        if not isinstance(step, dict) or set(step) != {"operation", "arguments"}:
            raise ValueError("Every step must identify a supported operation and its arguments.")
        operation, arguments = step["operation"], step["arguments"]
        if not isinstance(operation, str) or operation not in TOOL_LABELS or operation in seen:
            raise ValueError("Miru proposed an unsupported or repeated operation.")
        if DEPENDENCIES.get(operation) and DEPENDENCIES[operation] not in seen:
            raise ValueError(f"{TOOL_LABELS[operation]} requires {TOOL_LABELS[DEPENDENCIES[operation]]} first.")
        if not isinstance(arguments, dict):
            raise ValueError("Tool arguments must be a JSON object.")
        if operation == "predict_bandgap_varshni":
            if set(arguments) != {"formula", "valley", "temperature"}:
                raise ValueError("Specify the material formula, temperature in kelvin, and valley for Varshni.")
            formula, valley, temperature = arguments["formula"], arguments["valley"], arguments["temperature"]
            if (not isinstance(formula, str) or not 1 <= len(formula.strip()) <= 32
                    or not isinstance(valley, str) or not 1 <= len(valley.strip()) <= 32
                    or type(temperature) not in {int, float} or not 0 <= temperature <= 1e308
                    or not math.isfinite(temperature)):
                raise ValueError("The Varshni inputs are invalid.")
        elif arguments:
            raise ValueError("Select the dataset and model using the project controls.")
        seen.add(operation)
    if "inspect_dataset" in seen:
        if not plan["dataset_id"]:
            raise ValueError("Choose the project dataset to inspect or predict.")
        dataset = get_dataset(user_id, plan["dataset_id"])
        if dataset["project_id"] != plan["project_id"]:
            raise PermissionDenied("The dataset must belong to the selected project.")
        if plan.get("dataset_hash", dataset["content_hash"]) != dataset["content_hash"]:
            raise ValueError("The selected dataset changed. Draft and review a new plan.")
    if "predict_dataset" in seen:
        run_id = plan["model_run_id"]
        runs = get_model_run_history(user_id, project_id=plan["project_id"], run_id=run_id) if run_id else []
        if not runs or not runs[0]["configuration"].get("artifact_sha256"):
            raise ValueError("Choose a trained model from the selected project.")


def start_plan(user_id: str, plan: dict) -> str:
    """Record explicit confirmation and start the exact reviewed plan once."""
    _validate_plan(user_id, plan)
    task_id = plan["id"]
    runner = secrets.token_hex(12)
    if register_approved_plan(user_id, plan, runner, PLAN_MODULE):
        _launch_worker(user_id, task_id, runner)
    return task_id


def retry_plan(user_id: str, task_id: str) -> dict:
    """Prepare a fresh draft from a failed approval without starting any tools."""
    task = get_task(task_id, user_id)
    if task["module"] != PLAN_MODULE or task["status"] != "Failed":
        raise ValueError("Only a failed Miru plan can be retried.")
    records = list_history(user_id, project_id=task["project_id"], task_id=task_id, history_type="task")
    control = read_control(user_id, task_id)
    confirmed = control["plan"] if control else next(
        (row["details"] for row in records if row["action"] == "miru_plan_confirmed"), None,
    )
    if not confirmed:
        raise ValueError("The original approved plan is unavailable.")
    plan = confirmed | {"id": "miru_plan_" + secrets.token_hex(12), "retry_of": task_id}
    plan.pop("output_attempt", None)
    _validate_plan(user_id, plan)
    return plan


def _save_output(user_id: str, project_id: str, filename: str, payload: bytes) -> None:
    """Publish a complete artifact before recording it as a step output."""
    folder = project_storage_path(user_id, project_id)
    with tempfile.NamedTemporaryFile(dir=folder, prefix=".miru-", delete=False) as output:
        path = Path(output.name)
    try:
        path.write_bytes(payload)
        path.replace(folder / filename)
    finally:
        path.unlink(missing_ok=True)


def _launch_worker(user_id: str, task_id: str, runner: str) -> None:
    try:
        Thread(target=_run_plan, args=(user_id, task_id, runner), name=task_id, daemon=True).start()
    except Exception as error:
        with checkpoint(task_id, user_id) as (db, row):
            if row and row["runner"] == runner:
                settle(db, row, "Failed", details={"error_type": type(error).__name__})
        raise


def resume_plan(user_id: str, task_id: str, *, revised_plan: dict | None = None) -> None:
    if revised_plan is not None:
        _validate_plan(user_id, revised_plan)
    runner = secrets.token_hex(12)
    with checkpoint(task_id, user_id) as (db, row):
        if row is None or row["task_status"] != "Running" or row["state"] not in {
            "Paused", "Revision ready", "Interrupted",
        } or row["plan_json"] is None:
            raise ValueError("This plan is not ready to resume.")
        plan = json.loads(row["plan_json"])
        steps = json.loads(row["steps_json"])
        if revised_plan is not None:
            if row["state"] != "Revision ready":
                raise ValueError("Pause for revision and obtain approval before applying changes.")
            _check_revision(plan, revised_plan, steps)
            plan = revised_plan
            audit(db, row, "miru_revision_approved", "Running", plan)
        if row["state"] == "Interrupted":
            steps = {operation: result for operation, result in steps.items() if result["status"] != "Running"}
            plan["output_attempt"] = runner
        db.execute(
            """UPDATE engineering_task_checkpoints SET state='Running', plan_json=?, steps_json=?,
               runner=?, lease_until=? WHERE task_id=?""",
            (json.dumps(plan), json.dumps(steps), runner, time.time() + LEASE_SECONDS, task_id),
        )
        audit(db, row, "miru_plan_resumed", "Running")
    _launch_worker(user_id, task_id, runner)


def _check_revision(original: dict, revised: dict, checkpoints: dict) -> None:
    if {key: value for key, value in original.items() if key != "steps"} != {
        key: value for key, value in revised.items() if key != "steps"
    }:
        raise ValueError("A revision must keep the original goal and project inputs.")
    started = [step for step in original["steps"] if step["operation"] in checkpoints]
    if [step for step in revised["steps"] if step["operation"] in checkpoints] != started:
        raise ValueError("A revision must preserve every started or resolved step and its arguments.")


def draft_revision(user_id: str, task_id: str, changes: str) -> dict:
    control = read_control(user_id, task_id)
    if not control or control["state"] != "Revision ready":
        raise ValueError("Ask the Engineer to pause the plan before drafting changes.")
    original = control["plan"]
    instructions = (
        f"Keep this original goal unchanged: {original['goal']}\n"
        f"Full original steps: {json.dumps(original['steps'])}\n"
        f"Preserve these started or resolved operations and arguments: {list(control['steps'])}\n"
        f"Engineer requests these changes to future steps: {changes.strip()}"
    )
    proposal = draft_plan(user_id, original["project_id"], instructions,
                          dataset_id=original["dataset_id"], model_run_id=original["model_run_id"])
    if "clarification" in proposal:
        return proposal
    revised = original | {"steps": proposal["steps"]}
    _validate_plan(user_id, revised)
    _check_revision(original, revised, control["steps"])
    return revised


def _run_plan(user_id: str, task_id: str, runner: str) -> None:
    futures = {}
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            while True:
                launches = []
                with checkpoint(task_id, user_id) as (db, row):
                    if not row or row["runner"] != runner or row["task_status"] != "Running":
                        return
                    plan = json.loads(row["plan_json"])
                    steps = json.loads(row["steps_json"])
                    for operation, future in list(futures.items()):
                        if future.done():
                            del futures[operation]
                            status, details = future.result()
                            steps[operation] = {"status": status, "details": details}
                            audit(db, row, "miru_plan_step", status, {"operation": operation, **details},
                                  history_type="working")
                    if row["state"] == "Running":
                        launches = _claim_ready(db, row, plan, steps, set(futures))
                    db.execute(
                        "UPDATE engineering_task_checkpoints SET steps_json=?,lease_until=? WHERE task_id=?",
                        (json.dumps(steps), time.time() + LEASE_SECONDS, task_id),
                    )
                    if not futures and not launches:
                        if row["state"] == "Cancelling":
                            settle(db, row, "Cancelled")
                        elif row["state"] in {"Pausing", "Pausing for revision"}:
                            target = "Paused" if row["state"] == "Pausing" else "Revision ready"
                            db.execute("""UPDATE engineering_task_checkpoints SET state=?,runner=NULL,
                                       lease_until=NULL WHERE task_id=?""", (target, task_id))
                            audit(db, row, "miru_plan_paused", target)
                        else:
                            completed = sum(result["status"] == "Completed" for result in steps.values())
                            total = len(plan["steps"])
                            settle(db, row, "Completed" if completed == total else "Failed",
                                   details={"completed": completed, "total": total})
                        return
                for step, previous in launches:
                    futures[step["operation"]] = pool.submit(_execute_step, user_id, plan, step, previous, runner)
                wait(tuple(futures.values()), timeout=0.5, return_when=FIRST_COMPLETED)
    except Exception as error:
        with checkpoint(task_id, user_id) as (db, row):
            if row and row["runner"] == runner and row["task_status"] == "Running":
                settle(db, row, "Failed", details={"error_type": type(error).__name__})


def _claim_ready(db, row, plan, steps, active) -> list:
    launches = []
    for step in plan["steps"]:
        operation = step["operation"]
        if operation in steps:
            continue
        prerequisite = DEPENDENCIES.get(operation)
        previous = steps.get(prerequisite)
        if prerequisite and (not previous or previous["status"] == "Running"):
            continue
        if previous and previous["status"] != "Completed":
            details = {"reason": f"Requires a successful {TOOL_LABELS[prerequisite]} step."}
            steps[operation] = {"status": "Blocked", "details": details}
            audit(db, row, "miru_plan_step", "Blocked", {"operation": operation, **details},
                  history_type="working")
        elif len(active) < 2 and not any(_resource_conflict(plan, operation, other, steps) for other in active):
            steps[operation] = {"status": "Running", "details": {}}
            launches.append((step, previous))
            active.add(operation)
    return launches


def _step_resources(plan: dict, operation: str, steps: dict) -> tuple[set, set]:
    dataset = ("dataset", plan["dataset_id"])
    model = ("model", plan["model_run_id"])
    csv_file = ("artifact", _output_name(plan, "csv"))
    if operation == "inspect_dataset":
        return {dataset}, set()
    if operation == "predict_dataset":
        return {dataset, model}, {csv_file}
    if operation == "plot_prediction":
        source = steps.get("predict_dataset", {}).get("details", {}).get("filename", csv_file[1])
        return {("artifact", source)}, {("artifact", _output_name(plan, "png"))}
    if operation == "predict_bandgap_varshni":
        return {("catalog", "varshni")}, set()
    raise ValueError("The tool has no resource access declaration.")


def _resource_conflict(plan: dict, first: str, second: str, steps: dict) -> bool:
    first_reads, first_writes = _step_resources(plan, first, steps)
    second_reads, second_writes = _step_resources(plan, second, steps)
    return bool(first_writes & (second_reads | second_writes) or second_writes & first_reads)


def _execute_step(user_id, plan, step, previous, runner) -> tuple[str, dict]:
    try:
        with checkpoint(plan["id"], user_id) as (_, row):
            if not row or row["runner"] != runner or row["task_status"] != "Running":
                return "Failed", {"reason": "The step no longer has a valid worker claim."}
        inputs = {}
        if previous:
            prerequisite = DEPENDENCIES[step["operation"]]
            details = previous["details"]
            if prerequisite == "predict_dataset":
                import pandas as pd

                path = project_storage_path(user_id, plan["project_id"]) / details["filename"]
                payload = path.read_bytes()
                digest = details.get("artifact_sha256")
                if digest and hashlib.sha256(payload).hexdigest() != digest:
                    raise ValueError("The saved prediction artifact changed after it was published.")
                inputs[prerequisite] = {"predictions": pd.read_csv(io.BytesIO(payload))["Prediction"].tolist(),
                                        "target": details["target"]}
            else:
                inputs[prerequisite] = details
        _, details = _run_step(user_id, plan, step, inputs)
    except Exception as error:
        return "Failed", {"reason": str(error)[:500]}
    return "Completed", details


def _output_name(plan: dict, extension: str) -> str:
    attempt = f"_{plan['output_attempt']}" if plan.get("output_attempt") else ""
    return f"{plan['id']}{attempt}.{extension}"


def _run_step(user_id: str, plan: dict, step: dict, outputs: dict) -> tuple[dict, dict]:
    operation, project_id = step["operation"], plan["project_id"]
    params = dict(step["arguments"])
    if get_permissions(user_id)["operations"].get(operation) == "Prohibited":
        raise PermissionDenied(f"{TOOL_LABELS[operation]} is prohibited by your permissions.")
    if operation == "inspect_dataset":
        params.update(dataset_id=plan["dataset_id"], expected_hash=plan["dataset_hash"])
    elif operation == "predict_dataset":
        params.update(dataset_id=outputs["inspect_dataset"]["dataset_id"], model_run_id=plan["model_run_id"],
                      expected_hash=plan["dataset_hash"])
    elif operation == "plot_prediction":
        return _save_prediction_chart(user_id, plan, outputs["predict_dataset"])

    response = execute_task(user_id, operation, project_id=project_id, **params)
    if response["status"] != "completed":
        raise RuntimeError(response.get("error", "The operation failed."))
    result = response["result"]
    details = {"tool_task_id": response["task_id"]}
    if operation == "inspect_dataset":
        details.update(dataset_id=result["dataset_id"], rows=result["rows"], columns=result["columns_count"])
    elif operation == "predict_dataset":
        filename = _output_name(plan, "csv")
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(["Input row", "Prediction"])
        writer.writerows(enumerate(result["predictions"], start=1))
        payload = output.getvalue().encode("utf-8")
        _save_output(user_id, project_id, filename, payload)
        details.update(filename=filename, rows=len(result["predictions"]), dataset_id=result["dataset_id"],
                       model_run_id=result["model_run_id"], target=result["target"],
                       artifact_sha256=hashlib.sha256(payload).hexdigest())
    else:
        details.update(step["arguments"], band_gap_ev=result)
    return result, details


def _save_prediction_chart(user_id: str, plan: dict, prediction: dict) -> tuple[dict, dict]:
    import pandas as pd
    from engineer_graphs import _plot_frame
    from engineering_history import assert_operation_not_restricted

    if get_permissions(user_id)["operations"].get("plot_prediction") == "Prohibited":
        raise PermissionDenied("Prediction chart generation is prohibited by your permissions.")
    assert_operation_not_restricted(user_id, "plot_prediction", project_id=plan["project_id"])
    values = prediction["predictions"]
    if not pd.api.types.is_numeric_dtype(pd.Series(values)):
        raise ValueError("Prediction charts require numeric outputs.")
    frame = pd.DataFrame({"Input row": range(1, len(values) + 1), "Prediction": values})
    filename = _output_name(plan, "png")
    figure = _plot_frame(frame, "Input row", "Prediction", "Line", f"Predicted {prediction['target']}")
    output = io.BytesIO()
    figure.savefig(output, format="png", dpi=160)
    _save_output(user_id, plan["project_id"], filename, output.getvalue())
    return {}, {"filename": filename, "rows": len(values)}
