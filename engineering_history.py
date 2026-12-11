"""Project-scoped Engineering Mode task and unified history records.

Large assets stay in their owning modules. Unified history stores references,
status and small operation details; it never copies dataset or model files.
"""

from __future__ import annotations

import json
import os
import secrets
from datetime import datetime, timezone

from engineering_store import connect


TASK_STATUSES = {
    "Pending", "Running", "Completed", "Failed", "Awaiting Approval",
    "Awaiting System Owner Approval", "Task Not Complete",
}
WARNING_LEVELS = {"L0", "L1", "L2", "L3"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_urlsafe(16)}"


def _owner_id() -> str | None:
    return os.environ.get("FRANKE_PLATFORM_OWNER_ID") or None


def _task_dict(row) -> dict:
    return dict(row)


def _history(
    db, *, owner_user_id: str, project_id: str, module: str, history_type: str,
    actor_user_id: str, action: str, task_id: str | None = None,
    execution_status: str | None = None, approval_status: str | None = None,
    warning_level: str = "L0", dataset_ref: str | None = None,
    model_ref: str | None = None, output_ref: str | None = None,
    details: dict | None = None,
) -> str:
    if history_type not in {"chatting", "working", "task"}:
        raise ValueError("history_type must be chatting, working, or task.")
    if warning_level not in WARNING_LEVELS:
        raise ValueError("warning_level must be L0, L1, L2, or L3.")
    history_id = _id("history")
    # Keep structured records small and metadata-only. The API stores asset IDs,
    # never the dataset/model/output contents themselves.
    details_json = json.dumps(details or {}, sort_keys=True, default=str)
    if len(details_json) > 8000:
        details_json = json.dumps({"truncated": True, "original_size": len(details_json)})
    db.execute(
        """INSERT INTO engineering_unified_history
           (history_id,task_id,owner_user_id,project_id,module,history_type,
            actor_user_id,action,execution_status,approval_status,warning_level,
            dataset_ref,model_ref,output_ref,details_json,created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (history_id, task_id, owner_user_id, project_id, module, history_type,
         actor_user_id, action[:200], execution_status, approval_status,
         warning_level, dataset_ref, model_ref, output_ref, details_json, _now()),
    )
    return history_id


def create_task(
    owner_user_id: str, project_id: str, module: str, title: str, *,
    required_approval: str = "none", actor_user_id: str | None = None,
    task_id: str | None = None,
) -> dict:
    if not owner_user_id or not project_id.strip() or not module.strip() or not title.strip():
        raise ValueError("An authenticated owner, project, module, and task title are required.")
    if required_approval not in {"none", "engineer", "system_owner"}:
        raise ValueError("required_approval must be none, engineer, or system_owner.")
    actor = actor_user_id or owner_user_id
    if actor != owner_user_id:
        raise PermissionError("Only the task owner can create a task in their project.")
    task_id = task_id or _id("task")
    now = _now()
    status = "Awaiting Approval" if required_approval == "engineer" else (
        "Awaiting System Owner Approval" if required_approval == "system_owner" else "Pending"
    )
    approval_status = "pending" if required_approval != "none" else "not_required"
    with connect() as db:
        db.execute(
            """INSERT INTO engineering_tasks
               (task_id,owner_user_id,project_id,module,title,status,required_approval,
                approval_status,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (task_id, owner_user_id, project_id.strip(), module.strip(), title.strip()[:300],
             status, required_approval, approval_status, now, now),
        )
        _history(db, owner_user_id=owner_user_id, project_id=project_id.strip(),
                 module=module.strip(), history_type="task", actor_user_id=actor,
                 task_id=task_id, action="task_created", execution_status=status,
                 approval_status=approval_status)
        row = db.execute("SELECT * FROM engineering_tasks WHERE task_id=?", (task_id,)).fetchone()
    return _task_dict(row)


def get_task(task_id: str, requester_user_id: str) -> dict:
    with connect() as db:
        row = db.execute("SELECT * FROM engineering_tasks WHERE task_id=?", (task_id,)).fetchone()
    if row is None:
        raise KeyError("Task was not found.")
    if row["owner_user_id"] != requester_user_id:
        raise PermissionError("This task belongs to another engineer.")
    return _task_dict(row)


def list_tasks(user_id: str, *, project_id: str | None = None, limit: int = 100) -> list[dict]:
    if not user_id:
        raise PermissionError("An authenticated engineer is required.")
    limit = max(1, min(int(limit), 500))
    sql = "SELECT * FROM engineering_tasks WHERE owner_user_id=?"
    args: list[object] = [user_id]
    if project_id:
        sql += " AND project_id=?"
        args.append(project_id)
    sql += " ORDER BY updated_at DESC LIMIT ?"
    args.append(limit)
    with connect() as db:
        rows = db.execute(sql, args).fetchall()
    return [_task_dict(row) for row in rows]


def start_task(task_id: str, actor_user_id: str) -> dict:
    return _set_status(task_id, actor_user_id, "Running")


def finish_task(task_id: str, actor_user_id: str, *, success: bool, details: dict | None = None) -> dict:
    status = "Completed" if success else "Failed"
    return _set_status(task_id, actor_user_id, status, details=details)


def await_task_approval(task_id: str, actor_user_id: str, *, system_owner: bool = False, reason: str = "") -> dict:
    """Keep a blocked operation pending approval without marking it failed."""
    status = "Awaiting System Owner Approval" if system_owner else "Awaiting Approval"
    required = "system_owner" if system_owner else "engineer"
    approval_status = "pending"
    with connect() as db:
        row = db.execute("SELECT * FROM engineering_tasks WHERE task_id=?", (task_id,)).fetchone()
        if row is None:
            raise KeyError("Task was not found.")
        if row["status"] in {"Completed", "Failed", "Task Not Complete"}:
            raise ValueError("A finished task cannot be moved back to approval.")
        if actor_user_id not in {row["owner_user_id"], _owner_id(), "system"}:
            raise PermissionError("Not authorized to update this task.")
        now = _now()
        db.execute(
            """UPDATE engineering_tasks SET status=?,required_approval=?,approval_status=?,
               approval_decided_by=NULL,approval_decision=NULL,approval_timestamp=NULL,
               updated_at=? WHERE task_id=?""",
            (status, required, approval_status, now, task_id),
        )
        _history(db, owner_user_id=row["owner_user_id"], project_id=row["project_id"],
                 module=row["module"], history_type="task", actor_user_id=actor_user_id,
                 task_id=task_id, action="task_waiting_for_approval", execution_status=status,
                 approval_status=approval_status, details={"reason": reason[:500]})
        updated = db.execute("SELECT * FROM engineering_tasks WHERE task_id=?", (task_id,)).fetchone()
    return _task_dict(updated)


def interrupt_task(task_id: str, component: str, reason: str) -> dict:
    """Record a system interruption separately from Engineer cancellation."""
    if not component.strip() or not reason.strip():
        raise ValueError("System component and interruption reason are required.")
    with connect() as db:
        row = db.execute("SELECT * FROM engineering_tasks WHERE task_id=?", (task_id,)).fetchone()
        if row is None:
            raise KeyError("Task was not found.")
        if row["status"] in {"Completed", "Failed", "Task Not Complete"}:
            raise ValueError("A finished task cannot be interrupted.")
        now = _now()
        db.execute(
            """UPDATE engineering_tasks SET status='Task Not Complete',interruption_reason=?,
               interrupted_by=?,completed_at=?,updated_at=? WHERE task_id=?""",
            (reason.strip()[:1000], component.strip()[:200], now, now, task_id),
        )
        _history(db, owner_user_id=row["owner_user_id"], project_id=row["project_id"],
                 module=row["module"], history_type="task", actor_user_id=component.strip()[:200],
                 task_id=task_id, action="system_interrupted_task",
                 execution_status="Task Not Complete", warning_level=row["warning_level"],
                 details={"reason": reason[:1000], "component": component[:200]})
        updated = db.execute("SELECT * FROM engineering_tasks WHERE task_id=?", (task_id,)).fetchone()
    return _task_dict(updated)


def _set_status(task_id: str, actor_user_id: str, status: str, *, details=None) -> dict:
    if status not in TASK_STATUSES:
        raise ValueError("Unsupported task status.")
    with connect() as db:
        row = db.execute("SELECT * FROM engineering_tasks WHERE task_id=?", (task_id,)).fetchone()
        if row is None:
            raise KeyError("Task was not found.")
        if actor_user_id != row["owner_user_id"] and actor_user_id != _owner_id():
            raise PermissionError("Only the task owner or configured System Owner can update this task.")
        if row["status"] in {"Completed", "Failed", "Task Not Complete"}:
            raise ValueError("This task is finished and cannot be resumed or changed.")
        if row["status"] in {"Awaiting Approval", "Awaiting System Owner Approval"}:
            raise PermissionError("Required approval is still pending.")
        if status == "Running" and row["status"] != "Pending":
            raise ValueError("Only a Pending task can be started.")
        if status in {"Completed", "Failed"} and row["status"] != "Running":
            raise ValueError("Only a Running task can be completed or failed.")
        if status == "Task Not Complete":
            raise PermissionError("Use the two-step cancellation or system interruption flow.")
        now = _now()
        started = now if status == "Running" and not row["started_at"] else row["started_at"]
        completed = now if status in {"Completed", "Failed"} else row["completed_at"]
        db.execute(
            "UPDATE engineering_tasks SET status=?,started_at=?,completed_at=?,updated_at=? WHERE task_id=?",
            (status, started, completed, now, task_id),
        )
        _history(db, owner_user_id=row["owner_user_id"], project_id=row["project_id"],
                 module=row["module"], history_type="task", actor_user_id=actor_user_id,
                 task_id=task_id, action=f"task_{status.casefold().replace(' ', '_')}",
                 execution_status=status, approval_status=row["approval_status"], details=details)
        updated = db.execute("SELECT * FROM engineering_tasks WHERE task_id=?", (task_id,)).fetchone()
    return _task_dict(updated)


def decide_task_approval(task_id: str, actor_user_id: str, *, approve: bool, reason: str = "") -> dict:
    owner_id = _owner_id()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM engineering_tasks WHERE task_id=?", (task_id,)).fetchone()
        if row is None:
            raise KeyError("Task was not found.")
        required = row["required_approval"]
        expected_status = "Awaiting System Owner Approval" if required == "system_owner" else "Awaiting Approval"
        if row["status"] != expected_status:
            raise ValueError("The task is not waiting for this approval.")
        if required == "engineer" and actor_user_id != row["owner_user_id"]:
            raise PermissionError("Only the Engineer may approve this task.")
        if required == "system_owner" and (not owner_id or actor_user_id != owner_id):
            raise PermissionError("System Owner approval is required and cannot be replaced by Engineer approval.")
        if required == "none" or row["approval_status"] != "pending":
            raise ValueError("This task has no pending approval.")
        now = _now()
        approval_status = "approved" if approve else "rejected"
        status = ("Pending" if approve else "Task Not Complete")
        db.execute(
            """UPDATE engineering_tasks SET status=?,approval_status=?,approval_decided_by=?,
               approval_decision=?,approval_timestamp=?,updated_at=?,completed_at=?,
               interruption_reason=?,interrupted_by=? WHERE task_id=?""",
            (status, approval_status, actor_user_id, "approved" if approve else "rejected", now, now,
             None if approve else now,
             None if approve else row["interruption_reason"],
             None if approve else row["interrupted_by"], task_id),
        )
        _history(db, owner_user_id=row["owner_user_id"], project_id=row["project_id"],
                 module=row["module"], history_type="task", actor_user_id=actor_user_id,
                 task_id=task_id, action="task_approval_decided", execution_status=status,
                 approval_status=approval_status, details={"reason": reason[:500]})
        return _task_dict(db.execute("SELECT * FROM engineering_tasks WHERE task_id=?", (task_id,)).fetchone())


def add_history_record(
    user_id: str, project_id: str, module: str, history_type: str, action: str, *,
    task_id: str | None = None, execution_status: str | None = None,
    approval_status: str | None = None, warning_level: str = "L0",
    dataset_ref: str | None = None, model_ref: str | None = None,
    output_ref: str | None = None, details: dict | None = None,
) -> str:
    if not user_id or not project_id.strip() or not module.strip() or not action.strip():
        raise ValueError("User, project, module, and action are required.")
    with connect() as db:
        if task_id:
            row = db.execute("SELECT owner_user_id,project_id FROM engineering_tasks WHERE task_id=?", (task_id,)).fetchone()
            if row is None or row["owner_user_id"] != user_id or row["project_id"] != project_id:
                raise PermissionError("Task reference is not available in this user's project.")
        return _history(
            db, owner_user_id=user_id, project_id=project_id, module=module,
            history_type=history_type, actor_user_id=user_id, action=action,
            task_id=task_id, execution_status=execution_status,
            approval_status=approval_status, warning_level=warning_level,
            dataset_ref=dataset_ref, model_ref=model_ref, output_ref=output_ref,
            details=details,
        )


def list_history(
    requester_user_id: str, *, project_id: str, module: str | None = None,
    history_type: str | None = None, access_level: int = 1, reason: str = "",
    limit: int = 200, task_id: str | None = None,
) -> list[dict]:
    if not requester_user_id or not project_id:
        raise PermissionError("A signed-in user and project scope are required.")
    if history_type not in {None, "chatting", "working", "task"}:
        raise ValueError("Unsupported history type.")
    limit = max(1, min(int(limit), 500))
    if access_level == 1:
        owner_user_id = requester_user_id
    elif access_level in {2, 3}:
        if requester_user_id != _owner_id():
            raise PermissionError("System Owner identity is required for audit history.")
        if not reason.strip():
            raise ValueError("A reason is required for privileged History access.")
        owner_user_id = None
    else:
        raise ValueError("History access_level must be 1, 2, or 3.")
    with connect() as db:
        if access_level > 1:
            db.execute(
                """INSERT INTO engineering_history_access_audit
                   (audit_id,accessing_user_id,access_level,reason,project_id,module,actions_json,created_at)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (_id("audit"), requester_user_id, access_level, reason.strip()[:1000],
                 project_id, module, json.dumps(["list_history", "read_metadata_only"]), _now()),
            )
        clauses = ["project_id=?"]
        args: list[object] = [project_id]
        if owner_user_id:
            clauses.append("owner_user_id=?")
            args.append(owner_user_id)
        if module:
            clauses.append("module=?")
            args.append(module)
        if history_type:
            clauses.append("history_type=?")
            args.append(history_type)
        if task_id:
            clauses.append("task_id=?")
            args.append(task_id)
        args.append(limit)
        rows = db.execute(
            "SELECT * FROM engineering_unified_history WHERE " + " AND ".join(clauses)
            + " ORDER BY created_at DESC LIMIT ?", args,
        ).fetchall()
    output = []
    for row in rows:
        record = dict(row)
        record["details"] = {} if access_level > 1 else json.loads(record.pop("details_json"))
        if access_level > 1:
            record.pop("details_json", None)
        else:
            record.pop("details_json", None)
        output.append(record)
    return output


def list_history_access_audit(owner_user_id: str, *, reason: str, limit: int = 200) -> list[dict]:
    if not _owner_id() or owner_user_id != _owner_id():
        raise PermissionError("Only the configured System Owner can view privileged History access logs.")
    if not reason.strip():
        raise ValueError("A reason is required to inspect History access logs.")
    now = _now()
    with connect() as db:
        db.execute(
            """INSERT INTO engineering_history_access_audit
               (audit_id,accessing_user_id,access_level,reason,project_id,module,actions_json,created_at)
               VALUES (?,?,2,?,NULL,NULL,?,?)""",
            (_id("audit"), owner_user_id, reason.strip()[:1000],
             json.dumps(["list_history_access_audit"]), now),
        )
        rows = db.execute(
            "SELECT * FROM engineering_history_access_audit ORDER BY created_at DESC LIMIT ?",
            (max(1, min(int(limit), 500)),),
        ).fetchall()
    return [dict(row) | {"actions": json.loads(row["actions_json"])} for row in rows]


def request_task_cancellation(task_id: str, user_id: str) -> dict:
    row = get_task(task_id, user_id)
    if row["status"] in {"Completed", "Failed", "Task Not Complete"}:
        raise ValueError("This task has already finished and cannot be resumed or cancelled.")
    add_history_record(user_id, row["project_id"], row["module"], "task",
                       "cancellation_confirmation_requested", task_id=task_id,
                       execution_status=row["status"])
    with connect() as db:
        db.execute("UPDATE engineering_tasks SET cancellation_requested_at=?,updated_at=? WHERE task_id=?",
                   (_now(), _now(), task_id))
    return {"task_id": task_id, "confirmation_required": True,
            "message": "Are you sure you want to cancel this task? This action cannot be undone."}


def withdraw_task_cancellation_request(task_id: str, user_id: str) -> dict:
    row = get_task(task_id, user_id)
    if not row["cancellation_requested_at"]:
        return row
    now = _now()
    with connect() as db:
        db.execute("UPDATE engineering_tasks SET cancellation_requested_at=NULL,updated_at=? WHERE task_id=?",
                   (now, task_id))
        _history(db, owner_user_id=user_id, project_id=row["project_id"], module=row["module"],
                 history_type="task", actor_user_id=user_id, task_id=task_id,
                 action="cancellation_confirmation_withdrawn", execution_status=row["status"])
    return get_task(task_id, user_id)


def confirm_task_cancellation(task_id: str, user_id: str, *, confirmed: bool) -> dict:
    if not confirmed:
        return {"task": get_task(task_id, user_id), "cancelled": False}
    row = get_task(task_id, user_id)
    if row["status"] in {"Completed", "Failed", "Task Not Complete"}:
        raise ValueError("This task has already finished and cannot be resumed or cancelled.")
    if not row["cancellation_requested_at"]:
        raise PermissionError("Request cancellation first, then confirm it as a separate step.")
    if row["module"] == "Miru Plan":
        from engineer_task_control import read_control, request_control

        if read_control(user_id, task_id) is not None:
            request_control(user_id, task_id, "cancel")
            task = get_task(task_id, user_id)
            return {"task": task, "cancelled": task["status"] == "Task Not Complete"}
    now = _now()
    with connect() as db:
        db.execute(
            "UPDATE engineering_tasks SET status='Task Not Complete',cancelled_at=?,completed_at=?,updated_at=? WHERE task_id=?",
            (now, now, now, task_id),
        )
        _history(db, owner_user_id=user_id, project_id=row["project_id"], module=row["module"],
                 history_type="task", actor_user_id=user_id, task_id=task_id,
                 action="engineer_confirmed_cancellation", execution_status="Task Not Complete")
    return {"task": get_task(task_id, user_id), "cancelled": True}


def raise_task_warning(
    task_id: str, actor_user_id: str, *, level: str, message: str,
    affected_operation: str | None = None, details: dict | None = None,
) -> dict:
    if level not in WARNING_LEVELS or not message.strip():
        raise ValueError("A valid L0-L3 level and message are required.")
    with connect() as db:
        row = db.execute("SELECT * FROM engineering_tasks WHERE task_id=?", (task_id,)).fetchone()
        if row is None:
            raise KeyError("Task was not found.")
        if actor_user_id not in {row["owner_user_id"], _owner_id(), "system"}:
            raise PermissionError("Not authorized to record a warning for this task.")
        status = row["status"]
        interruption = None
        required_approval = row["required_approval"]
        approval_status = row["approval_status"]
        terminal = status in {"Completed", "Failed", "Task Not Complete"}
        if level == "L2":
            if not terminal:
                status, interruption = "Awaiting Approval", message.strip()[:1000]
                required_approval, approval_status = "engineer", "pending"
        elif level == "L3":
            if not terminal:
                status, interruption = "Awaiting System Owner Approval", message.strip()[:1000]
                required_approval, approval_status = "system_owner", "pending"
        now = _now()
        db.execute(
            """UPDATE engineering_tasks SET warning_level=?,warning_message=?,status=?,
               required_approval=?,approval_status=?,approval_decided_by=NULL,
               approval_decision=NULL,approval_timestamp=NULL,
               interruption_reason=?,interrupted_by=?,restricted_operation=?,updated_at=? WHERE task_id=?""",
            (level, message.strip()[:1000], status, required_approval, approval_status, interruption,
             actor_user_id if interruption else row["interrupted_by"],
             affected_operation if level == "L3" else row["restricted_operation"], now, task_id),
        )
        if level == "L3" and affected_operation:
            db.execute(
                """INSERT INTO engineering_operation_restrictions
                   (restriction_id,task_id,owner_user_id,project_id,operation,reason,created_at)
                   VALUES (?,?,?,?,?,?,?)""",
                (_id("restriction"), task_id, row["owner_user_id"], row["project_id"],
                 affected_operation, message.strip()[:1000], now),
            )
        _history(db, owner_user_id=row["owner_user_id"], project_id=row["project_id"],
                 module=row["module"], history_type="working", actor_user_id=actor_user_id,
                 task_id=task_id, action="risk_warning_recorded", execution_status=status,
                 approval_status=row["approval_status"], warning_level=level,
                 details={**(details or {}), "message": message[:1000],
                          "affected_operation": affected_operation})
    if level == "L3":
        from engineering_emergency import record_system_abnormality

        record_system_abnormality(
            message.strip(), severity="critical",
            details={"task_id": task_id, "operation": affected_operation, **(details or {})},
        )
    return get_task(task_id, row["owner_user_id"])


def assert_operation_not_restricted(user_id: str, operation: str, *, project_id: str | None = None) -> None:
    with connect() as db:
        query = "SELECT restriction_id,reason FROM engineering_operation_restrictions WHERE owner_user_id=? AND operation=? AND active=1"
        args: list[object] = [user_id, operation]
        if project_id:
            query += " AND project_id=?"
            args.append(project_id)
        query += " LIMIT 1"
        row = db.execute(query, args).fetchone()
    if row:
        raise PermissionError(f"This operation is temporarily restricted pending System Owner review: {row['reason']}")


def resolve_operation_restriction(
    owner_user_id: str, restriction_id: str, *, reason: str, release: bool,
) -> dict:
    if not _owner_id() or owner_user_id != _owner_id():
        raise PermissionError("Only the configured System Owner may review this restriction.")
    if not reason.strip():
        raise ValueError("A review reason is required.")
    with connect() as db:
        row = db.execute("SELECT * FROM engineering_operation_restrictions WHERE restriction_id=? AND active=1", (restriction_id,)).fetchone()
        if row is None:
            raise KeyError("Active operation restriction was not found.")
        now = _now()
        if release:
            db.execute(
                """UPDATE engineering_operation_restrictions SET active=0,resolved_at=?,resolved_by=?,resolution=?
                   WHERE restriction_id=?""",
                (now, owner_user_id, reason.strip()[:1000], restriction_id),
            )
            db.execute(
                """UPDATE engineering_tasks SET status='Pending',approval_status='approved',
                   approval_decided_by=?,approval_decision='approved',approval_timestamp=?,
                   interruption_reason=NULL,interrupted_by=NULL,updated_at=?
                   WHERE task_id=? AND status='Awaiting System Owner Approval'""",
                (owner_user_id, now, now, row["task_id"]),
            )
        else:
            db.execute(
                """UPDATE engineering_operation_restrictions SET resolved_by=?,resolution=?
                   WHERE restriction_id=?""",
                (owner_user_id, reason.strip()[:1000], restriction_id),
            )
        _history(db, owner_user_id=row["owner_user_id"], project_id=row["project_id"],
                 module="Central Franke Hub", history_type="working", actor_user_id=owner_user_id,
                 task_id=row["task_id"], action="system_owner_reviewed_restriction",
                 execution_status="released" if release else "restriction_kept",
                 warning_level="L3", details={"reason": reason[:1000], "release": release})
    return {"restriction_id": restriction_id, "active": not release,
            "operation_released": bool(release), "reviewed_by": owner_user_id}
