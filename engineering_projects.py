"""Persistent project catalog for the Engineering Mode workspaces."""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timezone

from engineering_storage import project_storage_path
from engineering_store import connect


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _record(row) -> dict:
    return dict(row)


def create_project(user_id: str, name: str, *, description: str = "") -> dict:
    """Create a project record and its same-level local storage folder."""
    name = " ".join((name or "").split())
    description = (description or "").strip()
    if not user_id:
        raise PermissionError("Sign in before creating a Project.")
    if not name or len(name) > 100:
        raise ValueError("Project names must contain 1 to 100 characters.")
    if len(description) > 1000:
        raise ValueError("Project descriptions are limited to 1,000 characters.")

    project_id = "project_" + secrets.token_hex(12)
    now = _now()
    folder = project_storage_path(user_id, project_id)
    if folder.exists():
        raise FileExistsError("A storage folder already exists for this new Project ID.")
    folder.mkdir(parents=True, exist_ok=False)
    try:
        with connect() as db:
            duplicate = db.execute(
                "SELECT 1 FROM engineering_projects WHERE owner_user_id=? AND lower(name)=lower(?)",
                (user_id, name),
            ).fetchone()
            if duplicate:
                raise ValueError("A Project with this name already exists.")
            db.execute(
                """INSERT INTO engineering_projects
                   (project_id,owner_user_id,name,description,created_at,updated_at,last_opened_at)
                   VALUES (?,?,?,?,?,?,?)""",
                (project_id, user_id, name, description, now, now, now),
            )
            _record_history(db, user_id, project_id, "project_created", now)
            row = db.execute(
                "SELECT * FROM engineering_projects WHERE project_id=?", (project_id,)
            ).fetchone()
    except Exception:
        # The ID is newly generated and this folder was just created by us.
        try:
            folder.rmdir()
        except OSError:
            pass
        raise
    return _record(row) | {"storage_path": str(folder)}


def _record_history(db, user_id: str, project_id: str, action: str, timestamp: str) -> None:
    db.execute(
        """INSERT INTO engineering_unified_history
           (history_id,task_id,owner_user_id,project_id,module,history_type,
            actor_user_id,action,execution_status,approval_status,warning_level,
            dataset_ref,model_ref,output_ref,details_json,created_at)
           VALUES (?,?,?,?,'Central Franke Hub','working',?,?,NULL,NULL,'L0',NULL,NULL,NULL,'{}',?)""",
        ("history_" + secrets.token_hex(12), None, user_id, project_id, user_id, action, timestamp),
    )


def _register_legacy_dataset_projects(db, user_id: str) -> None:
    """Expose existing dataset project IDs without moving or rewriting their files."""
    rows = db.execute(
        """SELECT project_id,MIN(created_at) AS created_at
           FROM engineering_datasets WHERE owner_user_id=? GROUP BY project_id""",
        (user_id,),
    ).fetchall()
    for row in rows:
        project_id = str(row["project_id"] or "").strip()
        if not project_id:
            continue
        existing = db.execute(
            "SELECT 1 FROM engineering_projects WHERE owner_user_id=? AND project_id=?",
            (user_id, project_id),
        ).fetchone()
        duplicate_name = db.execute(
            "SELECT 1 FROM engineering_projects WHERE owner_user_id=? AND lower(name)=lower(?)",
            (user_id, project_id),
        ).fetchone()
        if existing or duplicate_name:
            continue
        timestamp = row["created_at"] or _now()
        try:
            project_storage_path(user_id, project_id, create=True)
        except (ValueError, OSError):
            # A legacy path that cannot be safely represented is left untouched.
            continue
        db.execute(
            """INSERT INTO engineering_projects
               (project_id,owner_user_id,name,description,created_at,updated_at)
               VALUES (?,?,?,'Imported from existing datasets',?,?)""",
            (project_id, user_id, project_id[:100], timestamp, timestamp),
        )


def list_projects(user_id: str) -> list[dict]:
    if not user_id:
        raise PermissionError("Sign in before listing Projects.")
    with connect() as db:
        _register_legacy_dataset_projects(db, user_id)
        rows = db.execute(
            """SELECT * FROM engineering_projects WHERE owner_user_id=?
               ORDER BY lower(name),created_at""",
            (user_id,),
        ).fetchall()
    return [_record(row) for row in rows]


def open_project(user_id: str, project_id: str) -> dict:
    if not user_id or not project_id:
        raise PermissionError("An authenticated Engineer and Project are required.")
    with connect() as db:
        row = db.execute(
            "SELECT * FROM engineering_projects WHERE project_id=? AND owner_user_id=?",
            (project_id, user_id),
        ).fetchone()
        if row is None:
            raise KeyError("Project was not found in this Engineer's workspace.")
        path = project_storage_path(user_id, project_id, create=True)
        now = _now()
        db.execute(
            "UPDATE engineering_projects SET last_opened_at=?,updated_at=? WHERE project_id=? AND owner_user_id=?",
            (now, now, project_id, user_id),
        )
        _record_history(db, user_id, project_id, "project_opened", now)
        updated = db.execute(
            "SELECT * FROM engineering_projects WHERE project_id=?", (project_id,)
        ).fetchone()
    return _record(updated) | {"storage_path": str(path)}


def get_project(user_id: str, project_id: str) -> dict:
    with connect() as db:
        row = db.execute(
            "SELECT * FROM engineering_projects WHERE project_id=? AND owner_user_id=?",
            (project_id, user_id),
        ).fetchone()
    if row is None:
        raise KeyError("Project was not found in this Engineer's workspace.")
    return _record(row) | {"storage_path": str(project_storage_path(user_id, project_id))}


def save_workspace_view(user_id: str, project_id: str, view: dict) -> None:
    """Save the foreground view for an owned project."""
    with connect() as db:
        updated = db.execute(
            """UPDATE engineering_projects SET workspace_view_json=?
               WHERE owner_user_id=? AND project_id=?""",
            (json.dumps(view), user_id, project_id),
        )
        if updated.rowcount != 1:
            raise KeyError("Project was not found in this Engineer's workspace.")
