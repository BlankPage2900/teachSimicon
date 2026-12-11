"""Per-engineer permissions and human approval records."""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone

from engineering_store import connect


LEVELS = {"Automatic", "Approval Required", "Prohibited"}
DEFAULT_LEVEL = "Approval Required"


class PermissionDenied(PermissionError):
    """Raised when a protected Engineering Mode operation is not allowed."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(value: datetime | None = None) -> str:
    return (value or _now()).isoformat()


def payload_fingerprint(payload: object) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _default_settings() -> dict:
    return {
        "operations": {},
        "allow_ai_modify_original_data": False,
        "authorized_external_tools": [],
    }


def get_permissions(user_id: str) -> dict:
    if not user_id:
        raise ValueError("An authenticated engineer user_id is required.")
    with connect() as db:
        row = db.execute(
            "SELECT settings_json FROM engineering_permissions WHERE user_id = ?",
            (user_id,),
        ).fetchone()
    settings = _default_settings()
    if row:
        saved = json.loads(row["settings_json"])
        settings.update(saved)
        settings["operations"] = {**_default_settings()["operations"], **saved.get("operations", {})}
        settings["authorized_external_tools"] = sorted(set(saved.get("authorized_external_tools", [])))
    return settings


def save_permissions(user_id: str, settings: dict) -> dict:
    """Save this engineer's own permission choices."""
    if not user_id:
        raise ValueError("An authenticated engineer user_id is required.")
    normalized = _default_settings()
    normalized.update(settings or {})
    normalized["operations"] = dict(normalized.get("operations") or {})
    for action, level in normalized["operations"].items():
        if level not in LEVELS:
            raise ValueError(f"Unsupported permission level for {action!r}.")
    normalized["allow_ai_modify_original_data"] = bool(
        normalized["allow_ai_modify_original_data"]
    )
    normalized["authorized_external_tools"] = sorted(
        set(normalized.get("authorized_external_tools") or [])
    )
    with connect() as db:
        db.execute(
            """INSERT INTO engineering_permissions(user_id, settings_json, updated_at)
               VALUES (?, ?, ?)
               ON CONFLICT(user_id) DO UPDATE SET
                 settings_json=excluded.settings_json, updated_at=excluded.updated_at""",
            (user_id, json.dumps(normalized, sort_keys=True), _stamp()),
        )
    return normalized


def set_operation_permission(user_id: str, operation: str, level: str) -> dict:
    if level not in LEVELS:
        raise ValueError("Level must be Automatic, Approval Required, or Prohibited.")
    settings = get_permissions(user_id)
    settings["operations"][operation] = level
    return save_permissions(user_id, settings)


def set_ai_original_modification(user_id: str, allowed: bool) -> dict:
    settings = get_permissions(user_id)
    settings["allow_ai_modify_original_data"] = bool(allowed)
    return save_permissions(user_id, settings)


def authorize_external_tool(user_id: str, tool_name: str, authorized: bool = True) -> dict:
    """Explicitly add or remove a tool from this engineer's allowlist."""
    if not tool_name or not tool_name.strip():
        raise ValueError("A configured tool name is required.")
    tool_name = tool_name.strip()
    if authorized:
        if tool_name != "gemini_text":
            raise ValueError("No configured execution handler exists for this external tool.")
        try:
            from blankpage_shared import gemini

            if getattr(gemini, "client", None) is None:
                raise RuntimeError("Gemini client is not configured.")
        except RuntimeError:
            raise
        except Exception as error:
            raise RuntimeError("Gemini is not available in this environment.") from error
    settings = get_permissions(user_id)
    tools = set(settings["authorized_external_tools"])
    if authorized:
        tools.add(tool_name.strip())
    else:
        tools.discard(tool_name.strip())
    settings["authorized_external_tools"] = sorted(tools)
    return save_permissions(user_id, settings)


def request_approval(
    user_id: str,
    operation: str,
    payload: object,
    *,
    resource_type: str | None = None,
    resource_id: str | None = None,
    requester: str = "Miru",
    expires_in_minutes: int = 30,
) -> str:
    if not user_id or not operation:
        raise ValueError("An engineer and operation are required.")
    if not isinstance(expires_in_minutes, int) or not 1 <= expires_in_minutes <= 1440:
        raise ValueError("Approval requests must expire within 1 to 1,440 minutes.")
    approval_id = "approval_" + secrets.token_urlsafe(18)
    now = _now()
    with connect() as db:
        db.execute(
            """INSERT INTO engineering_approvals
               (approval_id, owner_user_id, operation, resource_type, resource_id,
                payload_hash, status, requester, created_at, expires_at)
               VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?)""",
            (
                approval_id,
                user_id,
                operation,
                resource_type,
                resource_id,
                payload_fingerprint(payload),
                requester,
                _stamp(now),
                _stamp(now + timedelta(minutes=expires_in_minutes)),
            ),
        )
    return approval_id


def decide_approval(
    approval_id: str,
    decision_maker_user_id: str,
    *,
    approve: bool,
    reason: str = "",
) -> dict:
    """Only the data owner can decide; AI identities are never accepted."""
    if not decision_maker_user_id or decision_maker_user_id.casefold() in {
        "ai", "miru", "franke", "system", "assistant"
    }:
        raise PermissionDenied("An engineer, not AI, must decide an approval request.")
    with connect() as db:
        row = db.execute(
            "SELECT * FROM engineering_approvals WHERE approval_id = ?",
            (approval_id,),
        ).fetchone()
        if row is None:
            raise KeyError("Approval request was not found.")
        if row["owner_user_id"] != decision_maker_user_id:
            raise PermissionDenied("Only the engineer who owns this resource can decide it.")
        if row["status"] != "pending":
            raise ValueError("This approval request has already been decided.")
        if datetime.fromisoformat(row["expires_at"]) <= _now():
            raise PermissionDenied("This approval request expired; submit a new request.")
        status = "approved" if approve else "rejected"
        updated = db.execute(
            """UPDATE engineering_approvals
               SET status=?, decision_maker=?, reason=?, decided_at=?
               WHERE approval_id=? AND status='pending'""",
            (status, decision_maker_user_id, reason.strip(), _stamp(), approval_id),
        )
        if updated.rowcount != 1:
            raise ValueError("This approval request was already decided.")
    return {"approval_id": approval_id, "status": status, "decision_maker": decision_maker_user_id}


def verify_permission(
    user_id: str,
    operation: str,
    payload: object,
    *,
    approval_id: str | None = None,
    actor: str = "engineer",
    modifies_original_data: bool = False,
) -> bool:
    if not user_id or not operation:
        raise PermissionDenied("An authenticated engineer and operation are required.")
    settings = get_permissions(user_id)
    if actor.casefold() == "ai" and modifies_original_data:
        if not settings["allow_ai_modify_original_data"]:
            raise PermissionDenied("This engineer has not allowed AI to modify original data.")
    level = settings["operations"].get(operation, DEFAULT_LEVEL)
    if level == "Prohibited":
        raise PermissionDenied(f"The engineer has prohibited {operation}.")
    if level == "Automatic":
        return True
    if not approval_id:
        raise PermissionDenied(f"{operation} requires an engineer approval.")
    with connect() as db:
        row = db.execute(
            """SELECT * FROM engineering_approvals
               WHERE approval_id=? AND owner_user_id=? AND operation=?""",
            (approval_id, user_id, operation),
        ).fetchone()
    if row is None or row["status"] != "approved":
        raise PermissionDenied("A matching approved request is required.")
    if datetime.fromisoformat(row["expires_at"]) <= _now():
        raise PermissionDenied("The approval expired; request approval again.")
    if row["consumed_at"] is not None:
        raise PermissionDenied("This approval has already been used.")
    if row["payload_hash"] != payload_fingerprint(payload):
        raise PermissionDenied("The approved operation changed; request approval again.")
    if row["decision_maker"] == "ai" or row["decision_maker"] != user_id:
        raise PermissionDenied("The approval was not made by the resource owner.")
    with connect() as db:
        updated = db.execute(
            "UPDATE engineering_approvals SET consumed_at=? WHERE approval_id=? AND status='approved' AND consumed_at IS NULL",
            (_stamp(), approval_id),
        )
        if updated.rowcount != 1:
            raise PermissionDenied("This approval has already been used.")
    return True


def verify_external_tool_authorized(user_id: str, tool_name: str) -> bool:
    settings = get_permissions(user_id)
    if tool_name not in settings["authorized_external_tools"]:
        raise PermissionDenied(f"External tool {tool_name!r} is not authorized for this engineer.")
    return True
