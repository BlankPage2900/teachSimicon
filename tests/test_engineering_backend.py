"""Temporary-store tests for Engineering Mode backend functions."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class EngineeringBackendTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="franke_engineering_test_")
        self.root = Path(self.temp.name)
        self.old_env = dict(os.environ)
        os.environ["FRANKE_ENGINEERING_DB"] = str(self.root / "store.sqlite3")
        os.environ["FRANKE_ENGINEERING_DATA_DIR"] = str(self.root / "uploads")
        os.environ["FRANKE_ENGINEERING_BACKUP_DIR"] = str(self.root / "backups")
        os.environ["FRANKE_ACCOUNT_DB"] = str(self.root / "accounts.json")
        os.environ["FRANKE_PLATFORM_OWNER_ID"] = "owner-test"
        os.environ.pop("FRANKE_SMTP_HOST", None)
        os.environ.pop("FRANKE_PLATFORM_OWNER_EMAIL", None)
        os.environ.pop("FRANKE_SMTP_SENDER", None)
        os.environ.pop("FRANKE_OWNER_RECOVERY_KEY", None)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.old_env)
        self.temp.cleanup()

    def _csv(self, rows: int = 60) -> bytes:
        frame = pd.DataFrame({
            "temperature": list(range(rows)),
            "pressure": [float(index % 9) for index in range(rows)],
            "band_gap": [1.2 + index * 0.01 for index in range(rows)],
        })
        frame.loc[2, "pressure"] = None
        return frame.to_csv(index=False).encode("utf-8")

    def _upload(self, user_id="engineer-a"):
        from engineering_data import upload_dataset

        return upload_dataset(user_id, "project-1", "sample.csv", self._csv())

    def test_project_catalog_persists_and_preserves_existing_dataset_paths(self):
        from engineering_data import get_dataset, upload_dataset
        from engineering_projects import create_project, list_projects, open_project
        from engineering_storage import project_storage_path

        created = create_project("engineer-a", "Band Gap Study", description="Initial project")
        self.assertTrue(Path(created["storage_path"]).is_dir())
        reopened = open_project("engineer-a", created["project_id"])
        self.assertEqual(reopened["name"], "Band Gap Study")
        self.assertIsNotNone(reopened["last_opened_at"])
        self.assertEqual(list_projects("engineer-a")[0]["project_id"], created["project_id"])
        self.assertEqual(list_projects("engineer-b"), [])
        with self.assertRaises(ValueError):
            create_project("engineer-a", "band gap study")

        legacy = upload_dataset("engineer-a", "legacy-project-1", "legacy.csv", self._csv())
        imported = {row["project_id"]: row for row in list_projects("engineer-a")}
        self.assertIn("legacy-project-1", imported)
        legacy_path = Path(get_dataset("engineer-a", legacy["dataset_id"])["file_path"])
        self.assertTrue(legacy_path.is_file())
        self.assertEqual(
            project_storage_path("engineer-a", "legacy-project-1"),
            legacy_path.parent,
        )

    def test_unified_history_tasks_approvals_cancellation_and_audit(self):
        from engineering_history import (
            add_history_record,
            confirm_task_cancellation,
            create_task,
            decide_task_approval,
            list_history,
            list_history_access_audit,
            request_task_cancellation,
            start_task,
        )

        task = create_task("engineer-a", "project-1", "Central Franke Hub", "Inspect and train")
        task_id = task["task_id"]
        start_task(task_id, "engineer-a")
        add_history_record(
            "engineer-a", "project-1", "Dataset", "working", "inspect_dataset",
            task_id=task_id, dataset_ref="dataset-private-ref", details={"rows": 20},
        )
        with self.assertRaises(PermissionError):
            confirm_task_cancellation(task_id, "engineer-a", confirmed=True)
        self.assertTrue(request_task_cancellation(task_id, "engineer-a")["confirmation_required"])
        self.assertEqual(confirm_task_cancellation(task_id, "engineer-a", confirmed=False)["task"]["status"], "Running")
        cancelled = confirm_task_cancellation(task_id, "engineer-a", confirmed=True)
        self.assertEqual(cancelled["task"]["status"], "Task Not Complete")
        with self.assertRaises(ValueError):
            start_task(task_id, "engineer-a")

        owner_task = create_task(
            "engineer-a", "project-1", "Model", "Owner reviewed training",
            required_approval="system_owner",
        )
        with self.assertRaises(PermissionError):
            decide_task_approval(owner_task["task_id"], "engineer-a", approve=True)
        decided = decide_task_approval(owner_task["task_id"], "owner-test", approve=True, reason="Reviewed")
        self.assertEqual(decided["approval_decision"], "approved")

        user_history = list_history("engineer-a", project_id="project-1", access_level=1)
        self.assertTrue(any(record["task_id"] == task_id for record in user_history))
        owner_history = list_history(
            "owner-test", project_id="project-1", access_level=2,
            reason="Investigate test workflow",
        )
        self.assertTrue(owner_history)
        self.assertTrue(all(record["details"] == {} for record in owner_history))
        audit = list_history_access_audit("owner-test", reason="Review test audit trail")
        self.assertTrue(any(row["reason"] == "Investigate test workflow" for row in audit))

    def test_l3_warning_restricts_only_the_flagged_operation(self):
        from engineering_history import create_task, raise_task_warning
        from engineering_executor import execute_task

        task = create_task("engineer-a", "project-1", "Dataset", "Review suspicious upload")
        warning = raise_task_warning(
            task["task_id"], "system", level="L3", message="Suspicious dataset input",
            affected_operation="upload_dataset",
        )
        self.assertEqual(warning["status"], "Awaiting System Owner Approval")
        blocked = execute_task(
            "engineer-a", "upload_dataset", project_id="project-1",
            filename="sample.csv", content=self._csv(),
        )
        self.assertEqual(blocked["status"], "error")
        self.assertIn("temporarily restricted", blocked["error"])
        # The restriction is scoped to the named operation, not the whole account.
        allowed = execute_task("engineer-a", "permissions_get")
        self.assertEqual(allowed["status"], "completed")

    def test_dataset_isolation_processing_and_original_protection(self):
        from engineering_data import (
            get_dataset_history,
            inspect_dataset,
            load_dataset,
            modify_original_dataset,
            preprocess_dataset,
            search_datasets,
            upload_dataset,
        )
        from engineering_permissions import (
            PermissionDenied,
            get_permissions,
            request_approval,
            decide_approval,
            set_ai_original_modification,
            set_operation_permission,
        )
        from engineering_contributor import get_contributor_profile
        from engineering_executor import execute_task

        uploaded = self._upload()
        dataset_id = uploaded["dataset_id"]
        with self.assertRaises(ValueError):
            upload_dataset("engineer-a", "project-1", "bad.xls", b"not a supported dataset")
        with self.assertRaises(ValueError):
            upload_dataset("engineer-a", "project-1", "empty.csv", b"")
        self.assertEqual(inspect_dataset("engineer-a", dataset_id)["rows"], 60)
        self.assertEqual(search_datasets("engineer-b"), [])
        self.assertEqual(get_permissions("engineer-b")["authorized_external_tools"], [])
        self.assertEqual(get_contributor_profile("engineer-a")["accepted_datasets"], 1)
        self.assertEqual(
            execute_task("engineer-b", "external_text_assist", tool_name="gemini_text", prompt="test")["status"],
            "error",
        )
        with self.assertRaises(KeyError):
            load_dataset("engineer-b", dataset_id)

        before_hash = uploaded["sha256"]
        with self.assertRaises(PermissionDenied):
            preprocess_dataset("engineer-a", dataset_id, [{"type": "drop_missing"}])
        set_operation_permission("engineer-a", "preprocess_dataset", "Automatic")
        processed = preprocess_dataset("engineer-a", dataset_id, [{"type": "drop_missing"}])
        self.assertNotEqual(processed["dataset_id"], dataset_id)
        self.assertEqual(load_dataset("engineer-a", dataset_id).shape[0], 60)
        self.assertEqual(load_dataset("engineer-a", dataset_id).shape[1], 3)
        self.assertEqual(get_dataset_history("engineer-a", processed["dataset_id"])[0]["action"], "preprocess_copy")
        self.assertEqual(__import__("engineering_data").get_dataset("engineer-a", dataset_id)["content_hash"], before_hash)

        original_operations = [{"type": "drop_duplicates"}]
        set_operation_permission("engineer-a", "modify_original_data", "Automatic")
        with self.assertRaises(PermissionDenied):
            modify_original_dataset("engineer-a", dataset_id, original_operations, actor="ai")
        set_ai_original_modification("engineer-a", True)
        modified = modify_original_dataset("engineer-a", dataset_id, original_operations, actor="ai")
        self.assertTrue(Path(modified["backup_path"]).is_file())

        # Approval Required is tied to an immutable payload and only the owner decides.
        set_operation_permission("engineer-a", "modify_original_data", "Approval Required")
        new_ops = [{"type": "drop_missing", "columns": ["pressure"]}]
        approval = request_approval("engineer-a", "modify_original_data", {
            "dataset_id": dataset_id, "operations": new_ops,
        })
        with self.assertRaises(ValueError):
            request_approval("engineer-a", "modify_original_data", {}, expires_in_minutes=0)
        with self.assertRaises(PermissionDenied):
            decide_approval(approval, "Franke", approve=True)
        with self.assertRaises(PermissionDenied):
            decide_approval(approval, "engineer-b", approve=True)
        decide_approval(approval, "engineer-a", approve=True)
        with self.assertRaises(PermissionDenied):
            modify_original_dataset("engineer-a", dataset_id, original_operations, actor="engineer", approval_id=approval)
        modify_original_dataset("engineer-a", dataset_id, new_ops, actor="engineer", approval_id=approval)
        with self.assertRaises(PermissionDenied):
            modify_original_dataset("engineer-a", dataset_id, new_ops, actor="engineer", approval_id=approval)

    def test_private_memory_reuses_existing_account_store_and_stays_per_user(self):
        from blankpage_shared.accounts import create_user_memory, hash_password, save_memory
        from engineer_memory import (
            add_engineering_private_memory,
            delete_engineering_private_memory,
            list_engineering_private_memory,
        )

        accounts = {
            "users": {
                user_id: create_user_memory(user_id, user_id, hash_password("password123"))
                for user_id in ("engineer-a", "engineer-b")
            }
        }
        save_memory(accounts, os.environ["FRANKE_ACCOUNT_DB"])
        note = add_engineering_private_memory(
            "engineer-a", "Private wafer experiment notes", title="Wafer run", tags=["Si", "private"]
        )
        self.assertEqual(list_engineering_private_memory("engineer-b"), [])
        self.assertEqual(list_engineering_private_memory("engineer-a")[0]["memory_id"], note["memory_id"])
        persisted = json.loads(Path(os.environ["FRANKE_ACCOUNT_DB"]).read_text(encoding="utf-8"))
        self.assertEqual(len(persisted["users"]["engineer-a"]["engineering_private_memory"]), 1)
        self.assertEqual(persisted["users"]["engineer-b"]["engineering_private_memory"], [])
        self.assertTrue(delete_engineering_private_memory("engineer-a", note["memory_id"]))
        self.assertEqual(list_engineering_private_memory("engineer-a"), [])

    def test_model_selection_execution_and_confirmation_invalidation(self):
        from engineering_data import upload_dataset
        from engineering_models import (
            confirm_and_run_model,
            confirm_model_selection,
            get_model_run_history,
            prepare_model_selection,
        )
        from engineering_permissions import PermissionDenied

        uploaded = self._upload()
        selection = prepare_model_selection(
            "engineer-a", uploaded["dataset_id"], "band_gap",
            task="regression", engineering_objective="screen semiconductor materials",
            model_id="random_forest", parameters={"n_estimators": 10},
        )
        request_id = selection["confirmation_id"]
        summary = confirm_model_selection("engineer-a", request_id)["summary"]
        with self.assertRaises(PermissionDenied):
            confirm_and_run_model(
                "engineer-a", request_id, summary=summary, confirm_and_run=False,
            )
        changed = dict(summary)
        changed["parameters"] = dict(summary["parameters"]) | {"n_estimators": 11}
        with self.assertRaises(PermissionDenied):
            confirm_and_run_model(
                "engineer-a", request_id, summary=changed, confirm_and_run=True,
            )

        from engineering_data import modify_original_dataset
        from engineering_permissions import set_operation_permission
        set_operation_permission("engineer-a", "modify_original_data", "Automatic")
        selection = prepare_model_selection(
            "engineer-a", uploaded["dataset_id"], "band_gap",
            task="regression", engineering_objective="bind approval to dataset version",
            model_id="random_forest", parameters={"n_estimators": 10},
        )
        request_id = selection["confirmation_id"]
        summary = confirm_model_selection("engineer-a", request_id)["summary"]
        modify_original_dataset(
            "engineer-a", uploaded["dataset_id"],
            [{"type": "drop_missing", "columns": ["pressure"]}],
        )
        with self.assertRaises(PermissionDenied):
            confirm_and_run_model(
                "engineer-a", request_id, summary=summary, confirm_and_run=True,
            )

        selection = prepare_model_selection(
            "engineer-a", uploaded["dataset_id"], "band_gap",
            task="regression", engineering_objective="compare engineering trends",
            model_id="random_forest", parameters={"n_estimators": 10},
        )
        request_id = selection["confirmation_id"]
        summary = confirm_model_selection("engineer-a", request_id)["summary"]
        result = confirm_and_run_model(
            "engineer-a", request_id, summary=summary, confirm_and_run=True,
        )
        self.assertEqual(result["status"], "completed")
        self.assertIn("rmse", result["metrics"])
        self.assertIn("mean_target_baseline_mae", result["metrics"])
        self.assertEqual(len(get_model_run_history("engineer-a", uploaded["dataset_id"])), 1)
        with self.assertRaises(PermissionDenied):
            confirm_and_run_model(
                "engineer-a", request_id, summary=summary, confirm_and_run=True,
            )

    def test_knowledge_publication_and_learning_retrieval(self):
        from engineering_knowledge import (
            add_knowledge_entry,
            get_learning_fun_facts,
            review_knowledge_entry,
            search_knowledge,
        )

        private = add_knowledge_entry(
            "engineer-a", "Scientific Knowledge", "Private note", "Private text", "Lab notebook",
        )
        self.assertEqual(search_knowledge("engineer-b", query="Private"), [])
        self.assertEqual(search_knowledge("engineer-a", query="Private")[0]["entry_id"], private["entry_id"])

        pending = add_knowledge_entry(
            "engineer-a", "Fun Facts", "Semiconductor fact",
            "A semiconductor can have its conductivity changed by impurities.",
            "https://example.org/materials/semiconductor-fact", visibility="shared",
        )
        self.assertEqual(search_knowledge("engineer-b", query="Semiconductor fact"), [])
        with self.assertRaises(ValueError):
            review_knowledge_entry("owner-test", pending["entry_id"], approve=True)
        review_knowledge_entry(
            "owner-test", pending["entry_id"], approve=True,
            scientifically_credible=True, minor_appropriate=True,
        )
        public = search_knowledge("engineer-b", category="Fun Facts", query="Semiconductor fact", include_private=False)
        self.assertEqual(public[0]["entry_id"], pending["entry_id"])
        self.assertEqual(get_learning_fun_facts()[0]["source"], "https://example.org/materials/semiconductor-fact")

    def test_magazine_review_privacy_revision_and_contributor_counts(self):
        from engineering_contributor import (
            get_contribution_history,
            get_leaderboard,
            get_contributor_profile,
            set_contributor_profile,
        )
        from engineering_knowledge import add_knowledge_entry, review_knowledge_entry
        from engineering_magazine import (
            create_magazine,
            edit_magazine,
            get_magazine,
            get_revision_history,
            review_magazine,
            submit_magazine,
        )
        from engineering_permissions import PermissionDenied
        from engineering_contributor import record_accepted_contribution

        self._upload()
        magazine = create_magazine(
            "engineer-a", "Crystal Basics", "A crystal has a repeating structure.",
            {"font_face": "Georgia", "accent_color": "#B35A3C", "layout": "article"},
        )
        magazine_id = magazine["magazine_id"]
        with self.assertRaises(PermissionError):
            get_magazine(magazine_id, "engineer-b")
        with self.assertRaises(PermissionError):
            edit_magazine("engineer-b", magazine_id, title="Copied")
        with self.assertRaises(ValueError):
            record_accepted_contribution("engineer-a", "magazine", magazine_id)
        submit_magazine("engineer-a", magazine_id)
        with self.assertRaises(PermissionError):
            get_magazine(magazine_id, "engineer-b")
        review_magazine(
            "owner-test", magazine_id, approve=True,
            scientifically_credible=True, minor_appropriate=True,
        )
        self.assertEqual(get_magazine(magazine_id, "engineer-b")["status"], "published")
        self.assertEqual(len(get_revision_history(magazine_id, "engineer-b")), 1)

        knowledge = add_knowledge_entry(
            "engineer-a", "Material Knowledge", "Silicon", "Silicon is a semiconductor.",
            "https://example.org/silicon", visibility="shared",
        )
        review_knowledge_entry("owner-test", knowledge["entry_id"], approve=True)
        with self.assertRaises(PermissionError):
            get_contribution_history("engineer-a", requester_user_id="engineer-b")
        self.assertEqual(len(get_contribution_history("engineer-a", requester_user_id="engineer-a")), 3)
        self.assertEqual(get_leaderboard()["contributors"], [])
        with self.assertRaises(PermissionError):
            get_contributor_profile("engineer-a", requester_user_id="engineer-b")
        set_contributor_profile("engineer-a", display_name="Crystal Builder", listed_publicly=True)
        board = get_leaderboard()
        self.assertEqual(board["contributors"][0]["display_name"], "Crystal Builder")
        self.assertEqual(board["contributors"][0]["accepted_contributions"], 3)
        self.assertEqual(board["contributors"][0]["accepted_datasets"], 1)
        self.assertNotIn("user_id", board["contributors"][0])

    def test_emergency_alert_recovery_and_backup_restore(self):
        from blankpage_shared.accounts import create_user_memory, hash_password, save_memory, verify_password
        from engineering_emergency import (
            complete_account_recovery,
            create_backup,
            diagnostic_summary,
            issue_owner_recovery_token,
            issue_recovery_token,
            list_emergency_logs,
            record_system_abnormality,
            restore_backup,
            submit_emergency_report,
        )
        from engineering_store import connect

        account_user = create_user_memory("engineer-a", "a", hash_password("oldpassword"))
        save_memory({"users": {"engineer-a": account_user}}, os.environ["FRANKE_ACCOUNT_DB"])
        recovery = issue_recovery_token("owner-test", "engineer-a")
        self.assertTrue(complete_account_recovery("engineer-a", recovery, "newpassword123"))
        accounts = json.loads(Path(os.environ["FRANKE_ACCOUNT_DB"]).read_text(encoding="utf-8"))
        self.assertTrue(verify_password("newpassword123", accounts["users"]["engineer-a"]["password_hash"]))
        self.assertFalse(verify_password("oldpassword", accounts["users"]["engineer-a"]["password_hash"]))
        with self.assertRaises(PermissionError):
            complete_account_recovery("engineer-a", recovery, "anotherpassword")

        with self.assertRaises(RuntimeError):
            issue_owner_recovery_token("no-configured-key", "owner-test")
        os.environ["FRANKE_OWNER_RECOVERY_KEY"] = "test-only-recovery-key"
        owner_token = issue_owner_recovery_token("test-only-recovery-key", "owner-test")
        self.assertTrue(owner_token)

        event = record_system_abnormality("Test warning", details={"component": "unit"})
        report = submit_emergency_report("engineer-a", "Please check my workspace.")
        self.assertEqual(event["notification_status"], "not_configured")
        self.assertEqual(report["event_type"], "engineer_report")
        self.assertEqual(len(list_emergency_logs("owner-test")), 3)
        self.assertEqual(diagnostic_summary()["database_integrity"], "ok")

        data_root = Path(os.environ["FRANKE_ENGINEERING_DATA_DIR"])
        data_root.mkdir(parents=True, exist_ok=True)
        (data_root / "test.txt").write_text("before", encoding="utf-8")
        archive = create_backup("owner-test")
        (data_root / "test.txt").write_text("after", encoding="utf-8")
        Path(os.environ["FRANKE_ACCOUNT_DB"]).write_text('{"users": {}}', encoding="utf-8")
        with self.assertRaises(PermissionError):
            restore_backup("owner-test", archive, confirm_restore=False)
        restored = restore_backup("owner-test", archive, confirm_restore=True)
        self.assertEqual(restored["status"], "restored")
        self.assertEqual((data_root / "test.txt").read_text(encoding="utf-8"), "before")
        restored_accounts = json.loads(Path(os.environ["FRANKE_ACCOUNT_DB"]).read_text(encoding="utf-8"))
        self.assertIn("engineer-a", restored_accounts["users"])
        self.assertTrue(any(data_root.parent.glob("uploads.pre_restore_*")))


if __name__ == "__main__":
    unittest.main()
