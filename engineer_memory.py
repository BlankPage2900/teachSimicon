"""Private Engineering Mode notes in the shared account store."""

import os
import secrets
from datetime import datetime, timezone

from blankpage_shared.accounts import edit_accounts, get_user_memory, load_memory


def add_engineering_private_memory(
    user_id,
    content,
    *,
    title="",
    tags=None,
    filename=None,
):
    """Save a private Engineering Mode note in that engineer's account record.

    This note is not returned to Learning Mode prompts, shared stores, or model
    training automatically. Sharing requires a separate knowledge submission.
    """
    if not user_id:
        raise ValueError("An authenticated engineer user_id is required.")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Private memory content cannot be empty.")
    account_file = filename or os.environ.get("FRANKE_ACCOUNT_DB", "memory_test.json")
    with edit_accounts(account_file) as database:
        memory = get_user_memory(database, user_id)
        if memory is None:
            raise KeyError("Engineer account was not found.")
        notes = memory.setdefault("engineering_private_memory", [])
        note = {
            "memory_id": "private_" + secrets.token_hex(12),
            "title": str(title).strip()[:160],
            "content": content.strip()[:20_000],
            "tags": sorted({str(tag).strip()[:40] for tag in (tags or []) if str(tag).strip()}),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        notes.append(note)
    return dict(note)


def list_engineering_private_memory(user_id, *, filename=None):
    """Return only this engineer's private notes."""
    if not user_id:
        raise ValueError("An authenticated engineer user_id is required.")
    account_file = filename or os.environ.get("FRANKE_ACCOUNT_DB", "memory_test.json")
    database = load_memory(account_file)
    memory = get_user_memory(database, user_id)
    if memory is None:
        raise KeyError("Engineer account was not found.")
    return [dict(note) for note in memory.get("engineering_private_memory", [])]


def delete_engineering_private_memory(user_id, memory_id, *, filename=None):
    """Delete a note only from its owning engineer's private memory."""
    account_file = filename or os.environ.get("FRANKE_ACCOUNT_DB", "memory_test.json")
    with edit_accounts(account_file) as database:
        memory = get_user_memory(database, user_id)
        if memory is None:
            raise KeyError("Engineer account was not found.")
        notes = memory.setdefault("engineering_private_memory", [])
        retained = [note for note in notes if note.get("memory_id") != memory_id]
        if len(retained) == len(notes):
            raise KeyError("Private memory entry was not found.")
        memory["engineering_private_memory"] = retained
    return True
