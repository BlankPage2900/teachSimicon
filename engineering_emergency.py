"""Lightweight emergency logs, alerts, account recovery and backups."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import smtplib
import sqlite3
import sys
import tempfile
import zipfile
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path, PurePosixPath

from engineering_store import connect, database_path


BASE_DIR = Path(__file__).resolve().parent


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(value: datetime | None = None) -> str:
    return (value or _now()).isoformat()


def _owner_id() -> str | None:
    return os.environ.get("FRANKE_PLATFORM_OWNER_ID") or None


def _notify_owner(event: dict) -> str:
    """Send an email only when an SMTP notification channel is configured."""
    host = os.environ.get("FRANKE_SMTP_HOST")
    recipient = os.environ.get("FRANKE_PLATFORM_OWNER_EMAIL")
    sender = os.environ.get("FRANKE_SMTP_SENDER")
    if not all((host, recipient, sender)):
        return "not_configured"
    try:
        port = int(os.environ.get("FRANKE_SMTP_PORT", "587"))
        message = EmailMessage()
        message["Subject"] = f"Miru Engineering alert: {event['severity']}"
        message["From"] = sender
        message["To"] = recipient
        message.set_content(
            f"Event: {event['event_type']}\n"
            f"Severity: {event['severity']}\n"
            f"Message: {event['message']}\n"
            f"Event ID: {event['event_id']}\n"
        )
        with smtplib.SMTP(host, port, timeout=10) as server:
            server.starttls()
            username = os.environ.get("FRANKE_SMTP_USERNAME")
            password = os.environ.get("FRANKE_SMTP_PASSWORD")
            if username and password:
                server.login(username, password)
            server.send_message(message)
        return "sent"
    except Exception:
        return "failed"


def _record_event(
    event_type: str,
    severity: str,
    message: str,
    *,
    user_id: str | None = None,
    details: dict | None = None,
    notify_owner: bool = True,
) -> dict:
    if severity not in {"info", "warning", "critical"}:
        raise ValueError("severity must be info, warning, or critical.")
    if not message.strip():
        raise ValueError("A brief event message is required.")
    event = {
        "event_id": "emergency_" + secrets.token_hex(12),
        "user_id": user_id,
        "event_type": event_type,
        "severity": severity,
        "message": message.strip()[:1000],
        "details": details or {},
        "created_at": _stamp(),
    }
    status = _notify_owner(event) if notify_owner else "not_requested"
    with connect() as db:
        db.execute(
            """INSERT INTO engineering_emergency_logs
               (event_id,user_id,event_type,severity,message,details_json,notification_status,created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (
                event["event_id"], user_id, event_type, severity, event["message"],
                json.dumps(event["details"], sort_keys=True, default=str), status, event["created_at"],
            ),
        )
    event["notification_status"] = status
    return event


def record_system_abnormality(
    message: str,
    *,
    severity: str = "warning",
    details: dict | None = None,
) -> dict:
    return _record_event("system_abnormality", severity, message, details=details)


def submit_emergency_report(
    user_id: str,
    message: str,
    *,
    severity: str = "warning",
    details: dict | None = None,
) -> dict:
    if not user_id:
        raise PermissionError("An authenticated engineer user_id is required.")
    return _record_event("engineer_report", severity, message, user_id=user_id, details=details)


def list_emergency_logs(owner_user_id: str, *, limit: int = 100) -> list[dict]:
    if not _owner_id() or owner_user_id != _owner_id():
        raise PermissionError("Only the configured Platform Owner can view system emergency logs.")
    limit = max(1, min(int(limit), 500))
    with connect() as db:
        rows = db.execute(
            "SELECT * FROM engineering_emergency_logs ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(row) | {"details": json.loads(row["details_json"])} for row in rows]


def diagnostic_summary() -> dict:
    """Return basic, non-secret diagnostics useful in an owner alert."""
    path = database_path()
    db_exists = path.exists()
    db_check = "not_created"
    if db_exists:
        try:
            with connect() as db:
                db_check = db.execute("PRAGMA quick_check").fetchone()[0]
        except Exception:
            db_check = "unavailable"
    return {
        "python_version": sys.version.split()[0],
        "platform": sys.platform,
        "database_exists": db_exists,
        "database_integrity": db_check,
        "smtp_configured": bool(os.environ.get("FRANKE_SMTP_HOST") and os.environ.get("FRANKE_PLATFORM_OWNER_EMAIL")),
        "checked_at": _stamp(),
    }


def issue_recovery_token(
    owner_user_id: str,
    target_user_id: str,
    *,
    lifetime_minutes: int = 30,
) -> str:
    if not _owner_id() or owner_user_id != _owner_id():
        raise PermissionError("Only the configured Platform Owner can issue recovery tokens.")
    if not target_user_id:
        raise ValueError("Target account ID is required.")
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = _now()
    with connect() as db:
        db.execute(
            """INSERT INTO engineering_recovery_tokens
               (token_hash,target_user_id,issued_by,expires_at,created_at)
               VALUES (?,?,?,?,?)""",
            (digest, target_user_id, owner_user_id, _stamp(now + timedelta(minutes=lifetime_minutes)), _stamp(now)),
        )
    # The caller must deliver this one-time token out of band to the account owner.
    return token


def issue_owner_recovery_token(recovery_key: str, target_user_id: str) -> str:
    """Offline-key path for recovering the Platform Owner account itself."""
    configured_key = os.environ.get("FRANKE_OWNER_RECOVERY_KEY")
    owner_id = _owner_id()
    if not configured_key:
        raise RuntimeError("Set FRANKE_OWNER_RECOVERY_KEY through a secure deployment secret first.")
    if not secrets.compare_digest(str(recovery_key), configured_key):
        raise PermissionError("Offline owner recovery key is invalid.")
    if not owner_id or target_user_id != owner_id:
        raise PermissionError("This recovery path is only for the configured Platform Owner account.")
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = _now()
    with connect() as db:
        db.execute(
            """INSERT INTO engineering_recovery_tokens
               (token_hash,target_user_id,issued_by,expires_at,created_at)
               VALUES (?,?,?,?,?)""",
            (digest, target_user_id, "offline_owner_key", _stamp(now + timedelta(minutes=30)), _stamp(now)),
        )
    return token


def complete_account_recovery(target_user_id: str, token: str, new_password: str) -> bool:
    if not target_user_id or not token:
        raise ValueError("Account ID and recovery token are required.")
    if len(new_password) < 8:
        raise ValueError("Choose a password with at least 8 characters.")
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = _now()
    with connect() as db:
        recovery = db.execute(
            """SELECT * FROM engineering_recovery_tokens
               WHERE token_hash=? AND target_user_id=? AND used_at IS NULL""",
            (digest, target_user_id),
        ).fetchone()
        if recovery is None or datetime.fromisoformat(recovery["expires_at"]) <= now:
            raise PermissionError("Recovery token is invalid, expired, or already used.")

        from blankpage_shared.accounts import hash_password, load_memory, save_memory

        account_path = Path(os.environ.get("FRANKE_ACCOUNT_DB", str(Path.cwd() / "memory_test.json"))).resolve()
        accounts = load_memory(str(account_path))
        user = accounts.get("users", {}).get(target_user_id)
        if user is None:
            raise KeyError("Target account was not found in the existing account store.")
        user["password_hash"] = hash_password(new_password)
        # Save via a same-directory temporary file and atomically replace the DB.
        account_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=account_path.parent, delete=False) as temp:
            temp_path = Path(temp.name)
            json.dump(accounts, temp, indent=4, ensure_ascii=False)
        temp_path.replace(account_path)
        db.execute(
            "UPDATE engineering_recovery_tokens SET used_at=? WHERE token_hash=? AND used_at IS NULL",
            (_stamp(now), digest),
        )
    _record_event(
        "account_recovery_completed", "info", "An account password was reset through the recovery workflow.",
        user_id=target_user_id, notify_owner=False,
    )
    return True


def create_backup(owner_user_id: str, destination: str | None = None) -> str:
    if not _owner_id() or owner_user_id != _owner_id():
        raise PermissionError("Only the configured Platform Owner can create backups.")
    db_path = database_path()
    if not db_path.exists():
        raise FileNotFoundError("Engineering database has not been created yet.")
    upload_root = Path(
        os.environ.get("FRANKE_ENGINEERING_DATA_DIR", str(BASE_DIR / "engineering_uploads"))
    ).expanduser().resolve()
    backup_root = Path(
        os.environ.get("FRANKE_ENGINEERING_BACKUP_DIR", str(upload_root / "backups"))
    ).expanduser().resolve()
    if upload_root == backup_root:
        raise ValueError("The backup directory must be separate from the dataset directory.")
    backup_root.mkdir(parents=True, exist_ok=True)
    archive_path = Path(destination).resolve() if destination else backup_root / f"engineering_backup_{_now().strftime('%Y%m%dT%H%M%SZ')}.zip"
    if upload_root in archive_path.parents and backup_root not in archive_path.parents:
        raise ValueError("Store backups outside dataset folders or inside the configured backup directory.")
    if archive_path.exists():
        raise FileExistsError("Backup destination already exists.")
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp_dir:
        snapshot = Path(temp_dir) / "engineering.sqlite3"
        source_db = sqlite3.connect(db_path)
        target_db = sqlite3.connect(snapshot)
        try:
            source_db.backup(target_db)
        finally:
            target_db.close()
            source_db.close()
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.write(snapshot, "engineering.sqlite3")
            account_path = Path(
                os.environ.get("FRANKE_ACCOUNT_DB", str(Path.cwd() / "memory_test.json"))
            ).expanduser().resolve()
            if account_path.is_file():
                archive.write(account_path, "accounts.json")
            if upload_root.exists():
                for file in upload_root.rglob("*"):
                    if file.is_file() and backup_root not in file.parents:
                        archive.write(file, "uploads/" + file.relative_to(upload_root).as_posix())
    _record_event("backup_created", "info", "Engineering Mode backup created.", details={"backup": str(archive_path)}, notify_owner=False)
    return str(archive_path)


def restore_backup(owner_user_id: str, archive_path: str, *, confirm_restore: bool) -> dict:
    if not _owner_id() or owner_user_id != _owner_id():
        raise PermissionError("Only the configured Platform Owner can restore backups.")
    if confirm_restore is not True:
        raise PermissionError("Explicit confirm_restore=True is required.")
    archive_path = Path(archive_path).resolve()
    if not archive_path.is_file():
        raise FileNotFoundError("Backup archive was not found.")
    if archive_path.stat().st_size > 1024 * 1024 * 1024:
        raise ValueError("Backup archive exceeds the 1 GiB restore limit.")
    db_path = database_path()
    upload_root = Path(
        os.environ.get("FRANKE_ENGINEERING_DATA_DIR", str(BASE_DIR / "engineering_uploads"))
    ).expanduser().resolve()
    with tempfile.TemporaryDirectory() as temp_dir:
        temp_root = Path(temp_dir).resolve()
        with zipfile.ZipFile(archive_path) as archive:
            members = archive.namelist()
            if "engineering.sqlite3" not in members:
                raise ValueError("Backup is missing its Engineering database.")
            for member in members:
                path = PurePosixPath(member)
                if path.is_absolute() or ".." in path.parts:
                    raise ValueError("Backup contains an unsafe file path.")
            if sum(info.file_size for info in archive.infolist()) > 2 * 1024 * 1024 * 1024:
                raise ValueError("Backup expands beyond the 2 GiB restore limit.")
            archive.extractall(temp_root)
        restored_db = temp_root / "engineering.sqlite3"
        check = sqlite3.connect(restored_db)
        try:
            integrity = check.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            check.close()
        if integrity != "ok":
            raise ValueError("Backup database failed the integrity check.")
        accounts_from_backup = temp_root / "accounts.json"
        staged_account = None
        account_path = Path(
            os.environ.get("FRANKE_ACCOUNT_DB", str(Path.cwd() / "memory_test.json"))
        ).expanduser().resolve()
        previous_account = None
        if accounts_from_backup.exists():
            try:
                account_data = json.loads(accounts_from_backup.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError) as error:
                raise ValueError("Backup account file is not valid JSON.") from error
            if not isinstance(account_data, dict) or not isinstance(account_data.get("users"), dict):
                raise ValueError("Backup account file has an unexpected structure.")
            account_path.parent.mkdir(parents=True, exist_ok=True)
            staged_account = account_path.with_name(account_path.name + ".restore_tmp")
            if staged_account.exists():
                raise FileExistsError(f"Account restore staging file already exists: {staged_account}")
            previous_account = account_path.with_name(
                account_path.name + ".pre_restore_" + _now().strftime("%Y%m%dT%H%M%SZ")
            )
            if previous_account.exists():
                raise FileExistsError(f"Previous account file already exists: {previous_account}")
            try:
                shutil.copy2(accounts_from_backup, staged_account)
            except Exception:
                staged_account.unlink(missing_ok=True)
                raise
        db_path.parent.mkdir(parents=True, exist_ok=True)
        replacement = db_path.with_suffix(db_path.suffix + ".restore_tmp")
        if replacement.exists():
            raise FileExistsError(f"Database restore staging file already exists: {replacement}")
        uploads_from_backup = temp_root / "uploads"
        staged_uploads = None
        previous_uploads = None
        if uploads_from_backup.exists():
            upload_root.parent.mkdir(parents=True, exist_ok=True)
            staged_uploads = upload_root.with_name(upload_root.name + ".restore_staging")
            if staged_uploads.exists():
                raise FileExistsError(f"Restore staging folder already exists: {staged_uploads}")
            previous_uploads = upload_root.with_name(
                upload_root.name + ".pre_restore_" + _now().strftime("%Y%m%dT%H%M%SZ")
            )
            if previous_uploads.exists():
                raise FileExistsError(f"Previous-data preservation folder already exists: {previous_uploads}")
            try:
                shutil.copytree(uploads_from_backup, staged_uploads)
            except Exception:
                if staged_uploads.exists():
                    shutil.rmtree(staged_uploads)
                raise
        try:
            shutil.copy2(restored_db, replacement)
        except Exception:
            replacement.unlink(missing_ok=True)
            if staged_account:
                staged_account.unlink(missing_ok=True)
            if staged_uploads and staged_uploads.exists():
                shutil.rmtree(staged_uploads)
            raise
        account_replaced = False
        uploads_replaced = False
        try:
            if staged_uploads:
                if upload_root.exists():
                    upload_root.replace(previous_uploads)
                staged_uploads.replace(upload_root)
                uploads_replaced = True
            if staged_account:
                if account_path.exists():
                    account_path.replace(previous_account)
                staged_account.replace(account_path)
                account_replaced = True
            replacement.replace(db_path)
        except Exception:
            if account_replaced and account_path.exists():
                failed_account = account_path.with_name(account_path.name + ".failed_restore_" + _now().strftime("%Y%m%dT%H%M%SZ"))
                account_path.replace(failed_account)
                if previous_account and previous_account.exists():
                    previous_account.replace(account_path)
            if uploads_replaced and upload_root.exists():
                failed_restore = upload_root.with_name(upload_root.name + ".failed_restore_" + _now().strftime("%Y%m%dT%H%M%SZ"))
                upload_root.replace(failed_restore)
                if previous_uploads and previous_uploads.exists():
                    previous_uploads.replace(upload_root)
            replacement.unlink(missing_ok=True)
            if staged_account:
                staged_account.unlink(missing_ok=True)
            raise
    _record_event("backup_restored", "warning", "Engineering Mode backup was restored.", details={"backup": str(archive_path)}, notify_owner=True)
    return {"status": "restored", "database_integrity": integrity}
