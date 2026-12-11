"""Shared SQLite storage for Engineering Mode records.

Shared accounts use the account store. This database holds
Engineering Mode datasets and workflow records and can be moved by setting
FRANKE_ENGINEERING_DB.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


BASE_DIR = Path(__file__).resolve().parent

try:
    from dotenv import load_dotenv

    load_dotenv(BASE_DIR / ".env", override=False)
except Exception:
    # Environment variables may also be supplied by the deployment host.
    pass


def database_path() -> Path:
    return Path(
        os.environ.get("FRANKE_ENGINEERING_DB", str(BASE_DIR / "engineering.sqlite3"))
    ).expanduser().resolve()


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 30000")
    try:
        _ensure_schema(connection)
        with connection:
            yield connection
    finally:
        connection.close()


def _ensure_schema(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS engineering_permissions (
            user_id TEXT PRIMARY KEY,
            settings_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS engineering_creator_intro (
            user_id TEXT PRIMARY KEY
        );

        CREATE TABLE IF NOT EXISTS engineering_projects (
            project_id TEXT PRIMARY KEY,
            owner_user_id TEXT NOT NULL,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            last_opened_at TEXT,
            workspace_view_json TEXT NOT NULL DEFAULT '{}',
            UNIQUE(owner_user_id, name)
        );
        CREATE INDEX IF NOT EXISTS engineering_projects_owner_updated
            ON engineering_projects(owner_user_id, updated_at);
        CREATE UNIQUE INDEX IF NOT EXISTS engineering_projects_owner_name_ci
            ON engineering_projects(owner_user_id, lower(name));

        CREATE TABLE IF NOT EXISTS engineering_workspace_snapshots (
            owner_user_id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL UNIQUE,
            active_project_id TEXT NOT NULL REFERENCES engineering_projects(project_id),
            last_opened_at TEXT NOT NULL,
            last_closed_at TEXT,
            restorable INTEGER NOT NULL CHECK(restorable IN (0,1))
        );

        CREATE TABLE IF NOT EXISTS engineering_approvals (
            approval_id TEXT PRIMARY KEY,
            owner_user_id TEXT NOT NULL,
            operation TEXT NOT NULL,
            resource_type TEXT,
            resource_id TEXT,
            payload_hash TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected')),
            requester TEXT NOT NULL,
            decision_maker TEXT,
            reason TEXT,
            created_at TEXT NOT NULL,
            decided_at TEXT,
            expires_at TEXT NOT NULL,
            consumed_at TEXT
        );

        CREATE TABLE IF NOT EXISTS engineering_datasets (
            dataset_id TEXT PRIMARY KEY,
            owner_user_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            name TEXT NOT NULL,
            file_path TEXT NOT NULL,
            file_format TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            row_count INTEGER NOT NULL,
            column_count INTEGER NOT NULL,
            metadata_json TEXT NOT NULL,
            source_dataset_id TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(source_dataset_id) REFERENCES engineering_datasets(dataset_id)
        );
        CREATE INDEX IF NOT EXISTS engineering_datasets_owner_project
            ON engineering_datasets(owner_user_id, project_id, created_at);

        CREATE TABLE IF NOT EXISTS engineering_dataset_history (
            history_id TEXT PRIMARY KEY,
            owner_user_id TEXT NOT NULL,
            dataset_id TEXT NOT NULL,
            action TEXT NOT NULL,
            details_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(dataset_id) REFERENCES engineering_datasets(dataset_id)
        );

        CREATE TABLE IF NOT EXISTS engineering_knowledge (
            entry_id TEXT PRIMARY KEY,
            creator_user_id TEXT NOT NULL,
            category TEXT NOT NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            source TEXT NOT NULL,
            visibility TEXT NOT NULL CHECK(visibility IN ('private','shared')),
            status TEXT NOT NULL CHECK(status IN ('private','pending','approved','rejected')),
            reviewer_user_id TEXT,
            review_note TEXT,
            created_at TEXT NOT NULL,
            reviewed_at TEXT
        );
        CREATE INDEX IF NOT EXISTS engineering_knowledge_search
            ON engineering_knowledge(category, status, created_at);

        CREATE TABLE IF NOT EXISTS engineering_magazines (
            magazine_id TEXT PRIMARY KEY,
            creator_user_id TEXT NOT NULL,
            title TEXT NOT NULL,
            content_json TEXT NOT NULL,
            design_json TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('private','pending','revision','published','rejected')),
            revision INTEGER NOT NULL,
            reviewer_user_id TEXT,
            review_note TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            published_at TEXT
        );

        CREATE TABLE IF NOT EXISTS engineering_magazine_revisions (
            revision_id TEXT PRIMARY KEY,
            magazine_id TEXT NOT NULL,
            creator_user_id TEXT NOT NULL,
            revision INTEGER NOT NULL,
            title TEXT NOT NULL,
            content_json TEXT NOT NULL,
            design_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(magazine_id) REFERENCES engineering_magazines(magazine_id)
        );

        CREATE TABLE IF NOT EXISTS engineering_contributions (
            contribution_id TEXT PRIMARY KEY,
            creator_user_id TEXT NOT NULL,
            contribution_type TEXT NOT NULL,
            resource_id TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('accepted','withdrawn')),
            accepted_at TEXT NOT NULL,
            UNIQUE(contribution_type, resource_id)
        );
        CREATE INDEX IF NOT EXISTS engineering_contributions_creator
            ON engineering_contributions(creator_user_id, status, accepted_at);

        CREATE TABLE IF NOT EXISTS engineering_contributor_profiles (
            user_id TEXT PRIMARY KEY,
            display_name TEXT,
            listed_publicly INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS engineering_emergency_logs (
            event_id TEXT PRIMARY KEY,
            user_id TEXT,
            event_type TEXT NOT NULL,
            severity TEXT NOT NULL,
            message TEXT NOT NULL,
            details_json TEXT NOT NULL,
            notification_status TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS engineering_recovery_tokens (
            token_hash TEXT PRIMARY KEY,
            target_user_id TEXT NOT NULL,
            issued_by TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            used_at TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS engineering_model_confirmations (
            confirmation_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            dataset_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            payload_hash TEXT NOT NULL,
            state TEXT NOT NULL CHECK(state IN ('pending_selection','selection_confirmed','consumed','expired')),
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            consumed_at TEXT
        );

        CREATE TABLE IF NOT EXISTS engineering_model_runs (
            model_run_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            dataset_id TEXT NOT NULL,
            config_json TEXT NOT NULL,
            metrics_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(dataset_id) REFERENCES engineering_datasets(dataset_id)
        );

        CREATE TABLE IF NOT EXISTS engineering_operation_logs (
            operation_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            operation TEXT NOT NULL,
            resource_id TEXT,
            status TEXT NOT NULL,
            details_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS engineering_operation_logs_user
            ON engineering_operation_logs(user_id, created_at);

        CREATE TABLE IF NOT EXISTS engineering_tasks (
            task_id TEXT PRIMARY KEY,
            owner_user_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            module TEXT NOT NULL,
            title TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN (
                'Pending','Running','Completed','Failed','Awaiting Approval',
                'Awaiting System Owner Approval','Task Not Complete'
            )),
            required_approval TEXT NOT NULL DEFAULT 'none'
                CHECK(required_approval IN ('none','engineer','system_owner')),
            approval_status TEXT NOT NULL DEFAULT 'not_required',
            approval_decided_by TEXT,
            approval_decision TEXT,
            approval_timestamp TEXT,
            warning_level TEXT NOT NULL DEFAULT 'L0'
                CHECK(warning_level IN ('L0','L1','L2','L3')),
            warning_message TEXT,
            interruption_reason TEXT,
            interrupted_by TEXT,
            restricted_operation TEXT,
            created_at TEXT NOT NULL,
            started_at TEXT,
            updated_at TEXT NOT NULL,
            completed_at TEXT,
            cancelled_at TEXT,
            cancellation_requested_at TEXT
        );
        CREATE INDEX IF NOT EXISTS engineering_tasks_owner_project
            ON engineering_tasks(owner_user_id, project_id, updated_at);

        CREATE TABLE IF NOT EXISTS engineering_task_checkpoints (
            task_id TEXT PRIMARY KEY REFERENCES engineering_tasks(task_id),
            state TEXT NOT NULL,
            plan_json TEXT,
            steps_json TEXT NOT NULL DEFAULT '{}',
            runner TEXT,
            lease_until REAL
        );

        CREATE TABLE IF NOT EXISTS engineering_unified_history (
            history_id TEXT PRIMARY KEY,
            task_id TEXT,
            owner_user_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            module TEXT NOT NULL,
            history_type TEXT NOT NULL CHECK(history_type IN ('chatting','working','task')),
            actor_user_id TEXT NOT NULL,
            action TEXT NOT NULL,
            execution_status TEXT,
            approval_status TEXT,
            warning_level TEXT NOT NULL DEFAULT 'L0'
                CHECK(warning_level IN ('L0','L1','L2','L3')),
            dataset_ref TEXT,
            model_ref TEXT,
            output_ref TEXT,
            details_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(task_id) REFERENCES engineering_tasks(task_id)
        );
        CREATE INDEX IF NOT EXISTS engineering_unified_history_user_project
            ON engineering_unified_history(owner_user_id, project_id, created_at);
        CREATE INDEX IF NOT EXISTS engineering_unified_history_task
            ON engineering_unified_history(task_id, created_at);

        CREATE TABLE IF NOT EXISTS engineering_history_access_audit (
            audit_id TEXT PRIMARY KEY,
            accessing_user_id TEXT NOT NULL,
            access_level INTEGER NOT NULL CHECK(access_level IN (2,3)),
            reason TEXT NOT NULL,
            project_id TEXT,
            module TEXT,
            actions_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS engineering_operation_restrictions (
            restriction_id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL,
            owner_user_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            operation TEXT NOT NULL,
            reason TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
            created_at TEXT NOT NULL,
            resolved_at TEXT,
            resolved_by TEXT,
            resolution TEXT,
            FOREIGN KEY(task_id) REFERENCES engineering_tasks(task_id)
        );
        CREATE INDEX IF NOT EXISTS engineering_active_restrictions
            ON engineering_operation_restrictions(owner_user_id, operation, active);
        """
    )

    project_columns = {row["name"] for row in connection.execute("PRAGMA table_info(engineering_projects)")}
    if "workspace_view_json" not in project_columns:
        connection.execute("BEGIN IMMEDIATE")
        project_columns = {row["name"] for row in connection.execute("PRAGMA table_info(engineering_projects)")}
        if "workspace_view_json" not in project_columns:
            connection.execute(
                "ALTER TABLE engineering_projects ADD COLUMN workspace_view_json TEXT NOT NULL DEFAULT '{}'"
            )
        connection.commit()

    # Keep databases from an earlier Engineering Mode iteration usable.
    approval_columns = {
        row["name"] for row in connection.execute("PRAGMA table_info(engineering_approvals)")
    }
    if "expires_at" not in approval_columns:
        connection.execute(
            "ALTER TABLE engineering_approvals ADD COLUMN expires_at TEXT NOT NULL DEFAULT ''"
        )
        rows = connection.execute(
            "SELECT approval_id,created_at FROM engineering_approvals WHERE expires_at=''"
        ).fetchall()
        from datetime import datetime, timedelta

        for row in rows:
            try:
                expiry = (datetime.fromisoformat(row["created_at"]) + timedelta(minutes=30)).isoformat()
            except ValueError:
                expiry = "1970-01-01T00:00:00+00:00"
            connection.execute(
                "UPDATE engineering_approvals SET expires_at=? WHERE approval_id=?",
                (expiry, row["approval_id"]),
            )
    if "consumed_at" not in approval_columns:
        connection.execute("ALTER TABLE engineering_approvals ADD COLUMN consumed_at TEXT")

    task_columns = {row["name"] for row in connection.execute("PRAGMA table_info(engineering_tasks)")}
    if "cancellation_requested_at" not in task_columns:
        connection.execute("ALTER TABLE engineering_tasks ADD COLUMN cancellation_requested_at TEXT")
