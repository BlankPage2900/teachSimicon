"""Private and owner-reviewed shared Engineering Knowledge Store."""

from __future__ import annotations

import os
import re
import secrets
from datetime import datetime, timezone

from engineering_store import connect
from blankpage_shared.published_content import get_learning_fun_facts


CATEGORIES = (
    "Material Knowledge",
    "Experimental Data",
    "Processed Data & Analysis",
    "Prediction Models",
    "Scientific Knowledge",
    "Engineering Methods",
    "Fun Facts",
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _owner_id() -> str | None:
    return os.environ.get("FRANKE_PLATFORM_OWNER_ID") or None


def _check_fun_fact(category: str, title: str, content: str, source: str) -> None:
    if category != "Fun Facts":
        return
    if not re.search(r"https?://|doi:|10\.\d{4,9}/", source, re.IGNORECASE):
        raise ValueError("A Fun Fact needs a reliable URL or DOI source for owner review.")
    scope = (title + " " + content).casefold()
    if not any(term in scope for term in ("semiconductor", "silicon", "material", "crystal", "band gap", "bandgap", "wafer", "chip", "electron", "gallium", "germanium", "compound")):
        raise ValueError("Fun Facts must be about semiconductor or material science.")


def add_knowledge_entry(
    creator_user_id: str,
    category: str,
    title: str,
    content: str,
    source: str,
    *,
    visibility: str = "private",
) -> dict:
    if not creator_user_id:
        raise PermissionError("An authenticated engineer user_id is required.")
    if category not in CATEGORIES:
        raise ValueError(f"category must be one of: {', '.join(CATEGORIES)}")
    if visibility not in {"private", "shared"}:
        raise ValueError("visibility must be private or shared.")
    if not title.strip() or not content.strip() or not source.strip():
        raise ValueError("Title, content, and source/attribution are required.")
    _check_fun_fact(category, title, content, source)
    entry_id = "knowledge_" + secrets.token_urlsafe(14)
    status = "private" if visibility == "private" else "pending"
    created_at = _now()
    with connect() as db:
        db.execute(
            """INSERT INTO engineering_knowledge
               (entry_id,creator_user_id,category,title,content,source,visibility,status,created_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (entry_id, creator_user_id, category, title.strip(), content.strip(), source.strip(), visibility, status, created_at),
        )
    return {
        "entry_id": entry_id,
        "creator_user_id": creator_user_id,
        "category": category,
        "title": title.strip(),
        "visibility": visibility,
        "status": status,
        "created_at": created_at,
    }


def edit_knowledge_entry(
    creator_user_id: str,
    entry_id: str,
    *,
    title: str | None = None,
    content: str | None = None,
    source: str | None = None,
) -> dict:
    with connect() as db:
        row = db.execute(
            "SELECT * FROM engineering_knowledge WHERE entry_id=?",
            (entry_id,),
        ).fetchone()
        if row is None:
            raise KeyError("Knowledge entry was not found.")
        if row["creator_user_id"] != creator_user_id:
            raise PermissionError("Only the original creator can edit this knowledge entry.")
        if row["status"] == "approved":
            raise PermissionError("Published knowledge is immutable; submit a new revision instead.")
        next_title = (title if title is not None else row["title"]).strip()
        next_content = (content if content is not None else row["content"]).strip()
        next_source = (source if source is not None else row["source"]).strip()
        if not next_title or not next_content or not next_source:
            raise ValueError("Title, content, and source/attribution are required.")
        _check_fun_fact(row["category"], next_title, next_content, next_source)
        next_status = "pending" if row["visibility"] == "shared" else "private"
        db.execute(
            """UPDATE engineering_knowledge SET title=?, content=?, source=?, status=?,
               reviewer_user_id=NULL, review_note=NULL, reviewed_at=NULL
               WHERE entry_id=? AND creator_user_id=?""",
            (next_title, next_content, next_source, next_status, entry_id, creator_user_id),
        )
    return get_knowledge_entry(creator_user_id, entry_id)


def get_knowledge_entry(user_id: str, entry_id: str) -> dict:
    with connect() as db:
        row = db.execute(
            """SELECT * FROM engineering_knowledge WHERE entry_id=?
               AND (creator_user_id=? OR (visibility='shared' AND status='approved'))""",
            (entry_id, user_id),
        ).fetchone()
    if row is None:
        raise KeyError("Knowledge entry is unavailable to this engineer.")
    return dict(row)


def search_knowledge(
    user_id: str,
    *,
    category: str | None = None,
    query: str = "",
    include_private: bool = True,
) -> list[dict]:
    if not user_id:
        raise PermissionError("An authenticated engineer user_id is required.")
    if category is not None and category not in CATEGORIES:
        raise ValueError(f"Unknown Knowledge Store category: {category}")
    clauses = ["((visibility='shared' AND status='approved')"]
    args: list[object] = []
    if include_private:
        clauses[0] += " OR (creator_user_id=? AND visibility='private'))"
        args.append(user_id)
    else:
        clauses[0] += ")"
    sql = "SELECT * FROM engineering_knowledge WHERE " + clauses[0]
    if category:
        sql += " AND category=?"
        args.append(category)
    if query.strip():
        sql += " AND (title LIKE ? OR content LIKE ? OR source LIKE ?)"
        args.extend([f"%{query.strip()}%"] * 3)
    sql += " ORDER BY created_at DESC"
    with connect() as db:
        rows = db.execute(sql, args).fetchall()
    return [dict(row) for row in rows]


def review_knowledge_entry(
    owner_user_id: str,
    entry_id: str,
    *,
    approve: bool,
    note: str = "",
    scientifically_credible: bool = False,
    minor_appropriate: bool = False,
) -> dict:
    configured_owner = _owner_id()
    if not configured_owner or owner_user_id != configured_owner:
        raise PermissionError("Publication review is available only to the configured Platform Owner.")
    with connect() as db:
        row = db.execute(
            "SELECT * FROM engineering_knowledge WHERE entry_id=? AND visibility='shared'",
            (entry_id,),
        ).fetchone()
        if row is None or row["status"] != "pending":
            raise ValueError("Only a pending shared submission can be reviewed.")
        if approve and row["category"] == "Fun Facts" and not (
            scientifically_credible and minor_appropriate
        ):
            raise ValueError("Fun Facts require explicit credibility and minor-suitability checks.")
        status = "approved" if approve else "rejected"
        db.execute(
            """UPDATE engineering_knowledge SET status=?, reviewer_user_id=?, review_note=?, reviewed_at=?
               WHERE entry_id=? AND status='pending'""",
            (status, owner_user_id, note.strip(), _now(), entry_id),
        )
    if approve:
        from engineering_contributor import record_accepted_contribution

        record_accepted_contribution(
            row["creator_user_id"], "knowledge", entry_id,
        )
    return {"entry_id": entry_id, "status": status, "reviewer_user_id": owner_user_id}


def revise_rejected_entry(
    creator_user_id: str,
    entry_id: str,
    *,
    title: str,
    content: str,
    source: str,
) -> dict:
    with connect() as db:
        row = db.execute(
            "SELECT status,creator_user_id FROM engineering_knowledge WHERE entry_id=?",
            (entry_id,),
        ).fetchone()
    if row is None or row["creator_user_id"] != creator_user_id:
        raise KeyError("Rejected entry was not found for this engineer.")
    if row["status"] != "rejected":
        raise ValueError("Only rejected entries can be revised through this function.")
    return edit_knowledge_entry(
        creator_user_id, entry_id, title=title, content=content, source=source,
    )
