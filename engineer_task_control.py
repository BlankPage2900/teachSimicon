"""Persistent checkpoints and cooperative controls for engineering workers."""

import json
import secrets
import time
from contextlib import contextmanager
from threading import Event, Thread

from engineering_history import _history, _now
from engineering_store import connect


LEASE_SECONDS = 20
ACTIVE_WORKER_STATES = {"Running", "Pausing", "Pausing for revision", "Cancelling"}


@contextmanager
def checkpoint(task_id: str, user_id: str):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            """SELECT c.*, t.owner_user_id, t.project_id, t.module, t.status AS task_status
               FROM engineering_task_checkpoints c JOIN engineering_tasks t USING(task_id)
               WHERE c.task_id=? AND t.owner_user_id=?""", (task_id, user_id),
        ).fetchone()
        yield db, row


def register_worker(task_id: str, runner: str, plan: dict | None = None) -> None:
    with connect() as db:
        db.execute(
            """INSERT INTO engineering_task_checkpoints(task_id,state,plan_json,runner,lease_until)
               VALUES (?,'Running',?,?,?)""",
            (task_id, json.dumps(plan) if plan is not None else None, runner, time.time() + LEASE_SECONDS),
        )


def register_approved_plan(user_id: str, plan: dict, runner: str, module: str) -> bool:
    """Create the task, approval history and worker lease in one commit."""
    now = _now()
    task_id = plan["id"]
    with connect() as db:
        created = db.execute(
            """INSERT INTO engineering_tasks(task_id,owner_user_id,project_id,module,title,status,
               created_at,started_at,updated_at) VALUES (?,?,?,?,?,'Running',?,?,?)
               ON CONFLICT(task_id) DO NOTHING""",
            (task_id, user_id, plan["project_id"], module, plan["goal"][:300], now, now, now),
        )
        if created.rowcount != 1:
            task = db.execute("SELECT owner_user_id,project_id,module FROM engineering_tasks WHERE task_id=?",
                              (task_id,)).fetchone()
            if tuple(task) != (user_id, plan["project_id"], module):
                raise ValueError("This plan ID is already in use.")
            return False
        db.execute(
            """INSERT INTO engineering_task_checkpoints(task_id,state,plan_json,runner,lease_until)
               VALUES (?,'Running',?,?,?)""",
            (task_id, json.dumps(plan), runner, time.time() + LEASE_SECONDS),
        )
        row = {"owner_user_id": user_id, "project_id": plan["project_id"], "module": module, "task_id": task_id}
        audit(db, row, "task_created", "Pending")
        audit(db, row, "miru_plan_confirmed", "Running", plan)
        audit(db, row, "task_running", "Running")
        return True


def audit(db, row, action: str, status: str, details: dict | None = None, *, history_type="task") -> None:
    _history(db, owner_user_id=row["owner_user_id"], project_id=row["project_id"],
             module=row["module"], history_type=history_type, actor_user_id=row["owner_user_id"],
             task_id=row["task_id"], action=action, execution_status=status, details=details)


def settle(db, row, state: str, *, details: dict | None = None) -> None:
    status = "Task Not Complete" if state in {"Cancelled", "Interrupted"} else state
    now = _now()
    db.execute(
        "UPDATE engineering_task_checkpoints SET state=?,runner=NULL,lease_until=NULL WHERE task_id=?",
        (state, row["task_id"]),
    )
    db.execute(
        """UPDATE engineering_tasks SET status=?,updated_at=?,completed_at=?,
           cancelled_at=CASE WHEN ?='Cancelled' THEN ? ELSE cancelled_at END
           WHERE task_id=? AND status='Running'""", (status, now, now, state, now, row["task_id"]),
    )
    action = {"Cancelled": "engineer_confirmed_cancellation",
              "Interrupted": "system_interrupted_task"}.get(state, f"task_{state.lower()}")
    audit(db, row, action, status, details)


def _recover_expired(db, row) -> bool:
    if row["task_status"] != "Running" or row["state"] not in ACTIVE_WORKER_STATES:
        return False
    if row["lease_until"] and row["lease_until"] > time.time():
        return False
    if row["state"] == "Cancelling":
        settle(db, row, "Cancelled", details={"reason": "The worker stopped before cancellation settled."})
    elif row["plan_json"] is None:
        settle(db, row, "Interrupted", details={"reason": "The training worker stopped; start a new run."})
    else:
        db.execute(
            "UPDATE engineering_task_checkpoints SET state='Interrupted',runner=NULL,lease_until=NULL WHERE task_id=?",
            (row["task_id"],),
        )
        audit(db, row, "miru_worker_interrupted", "Interrupted",
              {"reason": "Worker lease expired. Finished steps remain available."})
    return True


def read_control(user_id: str, task_id: str) -> dict | None:
    with checkpoint(task_id, user_id) as (db, row):
        if row is None:
            return None
        if _recover_expired(db, row):
            updated = db.execute("SELECT state FROM engineering_task_checkpoints WHERE task_id=?", (task_id,)).fetchone()
            state = updated["state"]
        else:
            state = row["state"] if row["task_status"] == "Running" else row["task_status"]
            if row["state"] in {"Cancelled", "Interrupted"}:
                state = row["state"]
        return {"state": state, "plan": json.loads(row["plan_json"]) if row["plan_json"] else None,
                "steps": json.loads(row["steps_json"])}


def request_control(user_id: str, task_id: str, action: str) -> None:
    """Apply an explicit, owned-plan control without interrupting an in-flight tool."""
    with checkpoint(task_id, user_id) as (db, row):
        if row is None or row["plan_json"] is None or row["task_status"] != "Running":
            raise ValueError("This plan is no longer active.")
        state = row["state"]
        if action == "pause" and state == "Running":
            target = "Pausing"
        elif action == "pause_for_revision" and state == "Running":
            target = "Pausing for revision"
        elif action == "cancel" and state in {"Paused", "Revision ready", "Interrupted"}:
            settle(db, row, "Cancelled")
            return
        elif action == "cancel" and state in {"Running", "Pausing", "Pausing for revision"}:
            target = "Cancelling"
        else:
            raise ValueError("This action is unavailable in the current plan state.")
        db.execute("UPDATE engineering_task_checkpoints SET state=? WHERE task_id=?", (target, task_id))
        audit(db, row, f"miru_{action}_requested", target)


@contextmanager
def _training_heartbeat(user_id: str, task_id: str, runner: str):
    """Refresh a standalone training lease while the estimator runs."""
    stop = Event()

    def renew() -> None:
        while not stop.wait(LEASE_SECONDS / 4):
            with checkpoint(task_id, user_id) as (db, row):
                if row is None or row["runner"] != runner or row["task_status"] != "Running":
                    return
                db.execute("UPDATE engineering_task_checkpoints SET lease_until=? WHERE task_id=?",
                           (time.time() + LEASE_SECONDS, task_id))

    thread = Thread(target=renew, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()


def start_training_worker(user_id: str, task_id: str, target, *args) -> None:
    runner = secrets.token_hex(12)
    register_worker(task_id, runner)

    def run() -> None:
        try:
            with _training_heartbeat(user_id, task_id, runner):
                target(*args)
        except Exception as error:
            with checkpoint(task_id, user_id) as (db, row):
                if row and row["runner"] == runner and row["task_status"] == "Running":
                    settle(db, row, "Failed", details={"error_type": type(error).__name__})

    Thread(target=run, name=task_id, daemon=True).start()
