"""Permission-checked allowlisted executor for Engineering Mode tasks."""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timezone

from engineering_store import connect


def _stamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def _log(user_id: str, operation: str, status: str, resource_id=None, details=None) -> None:
    with connect() as db:
        db.execute(
            """INSERT INTO engineering_operation_logs
               (operation_id,user_id,operation,resource_id,status,details_json,created_at)
               VALUES (?,?,?,?,?,?,?)""",
            (
                "operation_" + secrets.token_hex(12), user_id, operation, resource_id,
                status, json.dumps(details or {}, sort_keys=True, default=str), _stamp(),
            ),
        )


def record_operation(user_id: str, operation: str, status: str, details: dict | None = None) -> None:
    """Record a known in-process Engineering Mode operation for audit history."""
    if status not in {"completed", "failed", "cancelled"}:
        raise ValueError("status must be completed, failed, or cancelled.")
    _log(user_id, operation, status, details=details)


def available_external_tools(user_id: str) -> list[str]:
    """List configured and individually authorized external software only."""
    from engineering_permissions import get_permissions

    authorized = set(get_permissions(user_id)["authorized_external_tools"])
    existing = set()
    try:
        from blankpage_shared import gemini

        if getattr(gemini, "client", None) is not None:
            existing.add("gemini_text")
    except Exception:
        pass
    return sorted(authorized & existing)


def _call_external_tool(user_id: str, tool_name: str, prompt: str, *, json_output: bool = False,
                        conversational: bool = False) -> dict:
    from engineering_permissions import verify_external_tool_authorized

    verify_external_tool_authorized(user_id, tool_name)
    if tool_name not in available_external_tools(user_id):
        raise RuntimeError(f"External tool {tool_name!r} is not configured in this environment.")
    if tool_name == "gemini_text":
        if not prompt.strip() or len(prompt) > 8000:
            raise ValueError("External text request must contain 1 to 8,000 characters.")
        from blankpage_shared import gemini
        from google.genai import types

        style = (
            " In chat, answer the question directly in the engineer's language. Use a warm, plain-spoken tone. "
            "Explain technical details as a colleague would. Ask a brief follow-up only when it helps."
            if conversational else ""
        )
        response = gemini.client.models.generate_content(
            model=gemini.model,
            contents=(
                "You are Miru, BlankPage's Creator Mode engineering coordinator. "
                "Help plan semiconductor and materials work. Ask about missing requirements. "
                "Do not claim to have executed software or changed data. State uncertainty clearly."
                + style + "\n\n" + prompt.strip()
            ),
            config=types.GenerateContentConfig(response_mime_type="application/json" if json_output else None),
        )
        return {"tool": tool_name, "text": response.text or "", "status": "completed"}
    raise RuntimeError("No execution handler exists for this external tool.")


def execute_task(user_id: str, operation: str, **params) -> dict:
    """Execute one known task, enforce the operation's permission, and log outcome.

    This function never interprets arbitrary shell code and never discovers or
    executes unconfigured programs. It returns a result object with status.
    """
    if not user_id:
        return {"status": "error", "error": "An authenticated engineer is required."}
    management_actions = {
        "project_create", "project_list", "project_open", "project_get",
        "task_create", "task_get", "task_list", "task_start", "task_complete",
        "task_fail", "task_approval_decide", "task_cancel_request",
        "task_cancel_confirm", "task_cancel_withdraw", "history_add", "history_list",
        "history_access_audit", "risk_raise",
        "restriction_resolve",
    }
    if operation in management_actions:
        try:
            result = _dispatch(user_id, operation, params)
            return {"status": "completed", "operation": operation, "result": result}
        except Exception as error:
            return {"status": "error", "operation": operation,
                    "error_type": type(error).__name__, "error": str(error)}

    from engineering_history import (
        add_history_record, assert_operation_not_restricted, await_task_approval,
        create_task, finish_task, get_task, start_task,
    )
    task_id = params.pop("task_id", None)
    project_id = str(params.get("project_id") or "default")
    module = _module_for_operation(operation)
    created_here = task_id is None
    task = None
    resource_id = params.get("dataset_id") or params.get("magazine_id") or params.get("entry_id")
    try:
        if created_here:
            task = create_task(user_id, project_id, module, operation.replace("_", " ").title())
            task_id = task["task_id"]
        else:
            task = get_task(task_id, user_id)
            if "project_id" in params and task["project_id"] != project_id:
                raise PermissionError("Task and operation must belong to the same Project.")
        assert_operation_not_restricted(user_id, operation, project_id=task["project_id"])
        if task["status"] == "Pending":
            start_task(task_id, user_id)
        elif task["status"] != "Running":
            raise PermissionError(f"Task cannot run while its status is {task['status']}.")
        result = _dispatch(user_id, operation, params)
        result_record = result if isinstance(result, dict) else {}
        dataset_ref = params.get("dataset_id") or result_record.get("dataset_id")
        model_ref = params.get("model_id") or params.get("model_run_id") or result_record.get("model_run_id")
        resource_id = resource_id or model_ref or dataset_ref or result_record.get("entry_id") or result_record.get("magazine_id")
        add_history_record(
            user_id, task["project_id"], module, "working", operation,
            task_id=task_id, execution_status="Completed",
            dataset_ref=dataset_ref,
            model_ref=model_ref,
            output_ref=str(resource_id) if resource_id else None,
            details={"result_type": type(result).__name__},
        )
        if created_here:
            finish_task(task_id, user_id, success=True)
        if operation != "confirm_and_run_model":
            _log(user_id, operation, "completed", resource_id,
                 {"result_type": type(result).__name__, "task_id": task_id})
        return {"status": "completed", "operation": operation,
                "task_id": task_id, "result": result}
    except Exception as error:
        try:
            if task_id and task:
                waiting = "requires an engineer approval" in str(error)
                owner_review = "temporarily restricted pending System Owner review" in str(error)
                add_history_record(
                    user_id, task["project_id"], module, "working", operation,
                    task_id=task_id,
                    execution_status=("Awaiting System Owner Approval" if owner_review else
                                      "Awaiting Approval" if waiting else "Failed"),
                    dataset_ref=params.get("dataset_id"),
                    details={"error_type": type(error).__name__},
                )
                if waiting or owner_review:
                    await_task_approval(task_id, user_id, system_owner=owner_review, reason=str(error))
                elif created_here or task.get("status") == "Running":
                    finish_task(task_id, user_id, success=False,
                                details={"error_type": type(error).__name__})
        except Exception:
            pass
        _log(user_id, operation, "failed", resource_id,
             {"error_type": type(error).__name__, "error": str(error)[:500], "task_id": task_id})
        return {"status": "error", "operation": operation, "task_id": task_id,
                "error_type": type(error).__name__, "error": str(error)}


def _module_for_operation(operation: str) -> str:
    if "dataset" in operation or operation.startswith(("upload_", "inspect_", "preprocess_")):
        return "Dataset"
    if "model" in operation or "bandgap" in operation:
        return "Model"
    if "magazine" in operation:
        return "Magazine"
    if "knowledge" in operation:
        return "Knowledge Store"
    if "memory" in operation or "research_note" in operation:
        return "Research Notes"
    if operation == "external_text_assist":
        return "Central Franke Hub"
    return "Engineering Tools"


def _dispatch(user_id: str, operation: str, p: dict):
    if operation == "project_create":
        from engineering_projects import create_project
        return create_project(user_id, p["name"], description=p.get("description", ""))

    if operation == "project_list":
        from engineering_projects import list_projects
        return list_projects(user_id)

    if operation == "project_open":
        from engineering_projects import open_project
        return open_project(user_id, p["project_id"])

    if operation == "project_get":
        from engineering_projects import get_project
        return get_project(user_id, p["project_id"])

    if operation == "task_create":
        from engineering_history import create_task
        return create_task(user_id, p["project_id"], p["module"], p["title"],
                           required_approval=p.get("required_approval", "none"))

    if operation == "task_get":
        from engineering_history import get_task
        return get_task(p["task_id"], user_id)

    if operation == "task_list":
        from engineering_history import list_tasks
        return list_tasks(user_id, project_id=p.get("project_id"), limit=p.get("limit", 100))

    if operation == "task_start":
        from engineering_history import start_task
        return start_task(p["task_id"], user_id)

    if operation in {"task_complete", "task_fail"}:
        from engineering_history import finish_task
        return finish_task(p["task_id"], user_id, success=operation == "task_complete",
                           details=p.get("details"))

    if operation == "task_approval_decide":
        from engineering_history import decide_task_approval
        return decide_task_approval(p["task_id"], user_id, approve=p["approve"],
                                    reason=p.get("reason", ""))

    if operation == "task_cancel_request":
        from engineering_history import request_task_cancellation
        return request_task_cancellation(p["task_id"], user_id)

    if operation == "task_cancel_confirm":
        from engineering_history import confirm_task_cancellation
        return confirm_task_cancellation(p["task_id"], user_id, confirmed=p.get("confirmed") is True)

    if operation == "task_cancel_withdraw":
        from engineering_history import withdraw_task_cancellation_request
        return withdraw_task_cancellation_request(p["task_id"], user_id)

    if operation == "history_add":
        from engineering_history import add_history_record
        history_id = add_history_record(
            user_id, p["project_id"], p["module"], p["history_type"], p["action"],
            task_id=p.get("task_id"), execution_status=p.get("execution_status"),
            approval_status=p.get("approval_status"), warning_level=p.get("warning_level", "L0"),
            dataset_ref=p.get("dataset_ref"), model_ref=p.get("model_ref"),
            output_ref=p.get("output_ref"), details=p.get("details"),
        )
        return {"history_id": history_id}

    if operation == "history_list":
        from engineering_history import list_history
        return list_history(
            user_id, project_id=p["project_id"], module=p.get("module"),
            history_type=p.get("history_type"), access_level=p.get("access_level", 1),
            reason=p.get("reason", ""), limit=p.get("limit", 200),
        )

    if operation == "history_access_audit":
        from engineering_history import list_history_access_audit
        return list_history_access_audit(user_id, reason=p["reason"], limit=p.get("limit", 200))

    if operation == "risk_raise":
        from engineering_history import raise_task_warning
        return raise_task_warning(
            p["task_id"], user_id, level=p["level"], message=p["message"],
            affected_operation=p.get("affected_operation"), details=p.get("details"),
        )

    if operation == "restriction_resolve":
        from engineering_history import resolve_operation_restriction
        return resolve_operation_restriction(
            user_id, p["restriction_id"], reason=p["reason"], release=p["release"] is True,
        )

    if operation == "permissions_get":
        from engineering_permissions import get_permissions

        return get_permissions(user_id)

    if operation == "private_memory_add":
        from engineer_memory import add_engineering_private_memory

        return add_engineering_private_memory(
            user_id, p["content"], title=p.get("title", ""), tags=p.get("tags"),
        )

    if operation == "private_memory_list":
        from engineer_memory import list_engineering_private_memory

        return list_engineering_private_memory(user_id)

    if operation == "private_memory_delete":
        from engineer_memory import delete_engineering_private_memory

        return {"deleted": delete_engineering_private_memory(user_id, p["memory_id"])}

    if operation == "permissions_set":
        from engineering_permissions import save_permissions

        return save_permissions(user_id, p["settings"])

    if operation == "operation_permission_set":
        from engineering_permissions import set_operation_permission

        return set_operation_permission(user_id, p["operation"], p["level"])

    if operation == "ai_original_modification_set":
        from engineering_permissions import set_ai_original_modification

        return set_ai_original_modification(user_id, p["allowed"])

    if operation == "external_tool_authorize":
        from engineering_permissions import authorize_external_tool

        if p["authorized"]:
            # A name is not sufficient; it must have a real environment handler.
            if p["tool_name"] != "gemini_text":
                raise ValueError("Only external tools with an implemented and configured handler can be authorized.")
            # Ensure the key/client is actually available before recording consent.
            if p["tool_name"] == "gemini_text":
                from blankpage_shared import gemini
                if not getattr(gemini, "client", None):
                    raise RuntimeError("Gemini is not configured in this environment.")
        return authorize_external_tool(user_id, p["tool_name"], bool(p["authorized"]))

    if operation == "approval_request":
        from engineering_permissions import request_approval

        return {"approval_id": request_approval(
            user_id, p["operation"], p["payload"], resource_type=p.get("resource_type"),
            resource_id=p.get("resource_id"), requester=p.get("requester", "Miru"),
        )}

    if operation == "approval_decide":
        from engineering_permissions import decide_approval

        return decide_approval(
            p["approval_id"], user_id, approve=p["approve"], reason=p.get("reason", ""),
        )

    if operation == "upload_dataset":
        from engineering_data import upload_dataset

        return upload_dataset(user_id, p["project_id"], p["filename"], p["content"])

    if operation == "inspect_dataset":
        from engineering_data import inspect_dataset

        return inspect_dataset(user_id, p["dataset_id"], expected_hash=p.get("expected_hash"))

    if operation == "search_datasets":
        from engineering_data import search_datasets

        return search_datasets(user_id, p.get("query", ""), project_id=p.get("project_id"))

    if operation == "preprocess_dataset":
        from engineering_data import preprocess_dataset

        return preprocess_dataset(
            user_id, p["dataset_id"], p["operations"], approval_id=p.get("approval_id"),
        )

    if operation == "modify_original_data":
        from engineering_data import modify_original_dataset

        return modify_original_dataset(
            user_id, p["dataset_id"], p["operations"], actor=p.get("actor", "engineer"),
            approval_id=p.get("approval_id"),
        )

    if operation == "recommend_model":
        from engineering_models import recommend_models

        return recommend_models(
            user_id, p["dataset_id"], p["target_column"], task=p["task"],
            engineering_objective=p["engineering_objective"],
        )

    if operation == "prepare_model_selection":
        from engineering_models import prepare_model_selection

        return prepare_model_selection(
            user_id, p["dataset_id"], p["target_column"], task=p["task"],
            engineering_objective=p["engineering_objective"],
            model_id=p.get("model_id", "recommend"), parameters=p.get("parameters"),
            features=p.get("features"),
        )

    if operation == "confirm_model_selection":
        from engineering_models import confirm_model_selection

        return confirm_model_selection(user_id, p["confirmation_id"])

    if operation == "confirm_and_run_model":
        from engineering_models import confirm_and_run_model

        return confirm_and_run_model(
            user_id, p["confirmation_id"], summary=p["summary"],
            confirm_and_run=p.get("confirm_and_run") is True,
        )

    if operation == "model_run_history":
        from engineering_models import get_model_run_history

        return get_model_run_history(user_id, p.get("dataset_id"))

    if operation == "knowledge_add":
        from engineering_knowledge import add_knowledge_entry

        return add_knowledge_entry(
            user_id, p["category"], p["title"], p["content"], p["source"],
            visibility=p.get("visibility", "private"),
        )

    if operation == "knowledge_search":
        from engineering_knowledge import search_knowledge

        return search_knowledge(
            user_id, category=p.get("category"), query=p.get("query", ""),
            include_private=p.get("include_private", True),
        )

    if operation == "knowledge_get":
        from engineering_knowledge import get_knowledge_entry

        return get_knowledge_entry(user_id, p["entry_id"])

    if operation == "knowledge_edit":
        from engineering_knowledge import edit_knowledge_entry

        return edit_knowledge_entry(
            user_id, p["entry_id"], title=p.get("title"), content=p.get("content"), source=p.get("source"),
        )

    if operation == "knowledge_review":
        from engineering_knowledge import review_knowledge_entry

        return review_knowledge_entry(
            user_id, p["entry_id"], approve=p["approve"], note=p.get("note", ""),
            scientifically_credible=p.get("scientifically_credible", False),
            minor_appropriate=p.get("minor_appropriate", False),
        )

    if operation == "magazine_create":
        from engineering_magazine import create_magazine

        return create_magazine(user_id, p["title"], p["content"], p.get("design"))

    if operation == "magazine_edit":
        from engineering_magazine import edit_magazine

        return edit_magazine(
            user_id, p["magazine_id"], title=p.get("title"), content=p.get("content"),
            design=p.get("design"),
        )

    if operation == "magazine_submit":
        from engineering_magazine import submit_magazine

        return submit_magazine(user_id, p["magazine_id"])

    if operation == "magazine_review":
        from engineering_magazine import review_magazine

        return review_magazine(
            user_id, p["magazine_id"], approve=p["approve"],
            scientifically_credible=p.get("scientifically_credible", False),
            minor_appropriate=p.get("minor_appropriate", False), note=p.get("note", ""),
        )

    if operation == "magazine_review_queue":
        from engineering_magazine import list_review_queue

        return list_review_queue(user_id)

    if operation == "magazine_list":
        from engineering_magazine import list_magazines

        return list_magazines(user_id, include_published=p.get("include_published", True))

    if operation == "magazine_view":
        from engineering_magazine import get_magazine

        return get_magazine(p["magazine_id"], user_id)

    if operation == "magazine_revisions":
        from engineering_magazine import get_revision_history

        return get_revision_history(p["magazine_id"], user_id)

    if operation == "contributor_profile":
        from engineering_contributor import get_contributor_profile

        return get_contributor_profile(
            p.get("contributor_user_id", user_id), requester_user_id=user_id,
        )

    if operation == "contributor_profile_set":
        from engineering_contributor import set_contributor_profile

        return set_contributor_profile(
            user_id, display_name=p.get("display_name"),
            listed_publicly=p.get("listed_publicly", False),
        )

    if operation == "contribution_history":
        from engineering_contributor import get_contribution_history

        return get_contribution_history(p.get("contributor_user_id", user_id), requester_user_id=user_id)

    if operation == "leaderboard":
        from engineering_contributor import get_leaderboard

        return get_leaderboard(p.get("metric", "accepted_contributions"))

    if operation == "emergency_report":
        from engineering_emergency import submit_emergency_report

        return submit_emergency_report(user_id, p["message"], severity=p.get("severity", "warning"), details=p.get("details"))

    if operation == "emergency_abnormality":
        from engineering_emergency import record_system_abnormality

        return record_system_abnormality(p["message"], severity=p.get("severity", "warning"), details=p.get("details"))

    if operation == "diagnostics":
        from engineering_emergency import diagnostic_summary

        return diagnostic_summary()

    if operation == "emergency_logs":
        from engineering_emergency import list_emergency_logs

        return list_emergency_logs(user_id, limit=p.get("limit", 100))

    if operation == "backup_create":
        from engineering_emergency import create_backup

        return create_backup(user_id, p.get("destination"))

    if operation == "backup_restore":
        from engineering_emergency import restore_backup

        return restore_backup(user_id, p["archive_path"], confirm_restore=p.get("confirm_restore") is True)

    if operation == "recovery_token_issue":
        from engineering_emergency import issue_recovery_token

        return {"recovery_token": issue_recovery_token(user_id, p["target_user_id"])}

    if operation == "owner_recovery_token_issue":
        from engineering_emergency import issue_owner_recovery_token

        return {"recovery_token": issue_owner_recovery_token(p["recovery_key"], p["target_user_id"])}

    if operation == "account_recovery_complete":
        from engineering_emergency import complete_account_recovery

        return {"recovered": complete_account_recovery(
            p["target_user_id"], p["recovery_token"], p["new_password"]
        )}

    if operation == "external_text_assist":
        return _call_external_tool(user_id, p["tool_name"], p["prompt"])

    if operation == "predict_bandgap_varshni":
        from engineer_predictor import predict_bandgap_varshni

        return predict_bandgap_varshni(p["formula"], p["temperature"], p.get("valley", "Gamma"))

    if operation == "predict_dataset":
        from engineer_predictor import predict_dataset

        return predict_dataset(user_id, p["project_id"], p["model_run_id"], p["dataset_id"],
                               expected_hash=p.get("expected_hash"))

    if operation in {"finding_bandgap", "finding_structure", "finding_material_details"}:
        from blankpage_shared import material_lookup

        lookup = {
            "finding_bandgap": material_lookup.finding_bandgap,
            "finding_structure": material_lookup.finding_structure,
            "finding_material_details": material_lookup.finding_material_details,
        }
        return lookup[operation](p.get("material_formula", p.get("formula", "")))

    if operation == "plot_material":
        from engineer_graphs import plot_material

        return plot_material(
            user_id, p["materials"], p["x_property"], p["y_property"],
            p["graph_type"], p["title"],
        )

    raise ValueError(f"Unsupported Engineering Mode operation: {operation!r}.")


def get_operation_history(user_id: str, *, limit: int = 100) -> list[dict]:
    if not user_id:
        raise PermissionError("An authenticated engineer is required.")
    limit = max(1, min(int(limit), 500))
    with connect() as db:
        rows = db.execute(
            "SELECT * FROM engineering_operation_logs WHERE user_id=? ORDER BY created_at DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
    return [dict(row) | {"details": json.loads(row["details_json"])} for row in rows]
