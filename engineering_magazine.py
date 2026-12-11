"""Owner-reviewed magazines with creator-only drafts and immutable releases."""

from __future__ import annotations

import json
import os
import re
import secrets
from datetime import datetime, timezone

from engineering_store import connect
from blankpage_shared.published_content import get_learning_magazines


ALLOWED_FONTS = {"Arial", "Georgia", "Verdana", "Tahoma", "Times New Roman", "sans-serif", "serif"}
ALLOWED_LAYOUTS = {"article", "two_column", "cards", "cover"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _owner_id() -> str | None:
    return os.environ.get("FRANKE_PLATFORM_OWNER_ID") or None


def _color(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
        raise ValueError("Magazine colors must use six-digit hex values, such as #3B2F2F.")
    return value.upper()


def validate_design(design: dict | None) -> dict:
    design = dict(design or {})
    font = design.get("font_face", "Arial")
    layout = design.get("layout", "article")
    heading_size = design.get("heading_size", 28)
    body_size = design.get("body_size", 16)
    line_spacing = design.get("line_spacing", 1.5)
    if font not in ALLOWED_FONTS:
        raise ValueError(f"font_face must be one of {', '.join(sorted(ALLOWED_FONTS))}.")
    if layout not in ALLOWED_LAYOUTS:
        raise ValueError(f"layout must be one of {', '.join(sorted(ALLOWED_LAYOUTS))}.")
    if not isinstance(heading_size, int) or not 16 <= heading_size <= 48:
        raise ValueError("heading_size must be from 16 to 48 px.")
    if not isinstance(body_size, int) or not 10 <= body_size <= 24:
        raise ValueError("body_size must be from 10 to 24 px.")
    if not isinstance(line_spacing, (int, float)) or not 1.0 <= float(line_spacing) <= 2.0:
        raise ValueError("line_spacing must be from 1.0 to 2.0.")
    return {
        "font_face": font,
        "heading_size": heading_size,
        "body_size": body_size,
        "line_spacing": float(line_spacing),
        "text_color": _color(design.get("text_color", "#332B27")),
        "background_color": _color(design.get("background_color", "#FFFFFF")),
        "accent_color": _color(design.get("accent_color", "#C76E48")),
        "layout": layout,
    }


def _content(value) -> list[dict]:
    if isinstance(value, str):
        blocks = [{"type": "paragraph", "text": line.strip()} for line in value.splitlines() if line.strip()]
    elif isinstance(value, list):
        blocks = []
        for block in value:
            if not isinstance(block, dict) or block.get("type") not in {"heading", "paragraph", "image_caption", "callout"}:
                raise ValueError("Magazine content blocks must be heading, paragraph, image_caption, or callout.")
            text = str(block.get("text", "")).strip()
            if not text:
                raise ValueError("Magazine content blocks cannot be empty.")
            blocks.append({"type": block["type"], "text": text})
    else:
        raise ValueError("Magazine content must be text or a list of supported content blocks.")
    if not blocks:
        raise ValueError("Magazine content cannot be empty.")
    if sum(len(block["text"]) for block in blocks) > 100_000:
        raise ValueError("Magazine content exceeds the 100,000-character limit.")
    return blocks


def create_magazine(creator_user_id: str, title: str, content, design: dict | None = None) -> dict:
    if not creator_user_id:
        raise PermissionError("An authenticated engineer user_id is required.")
    if not title or not title.strip():
        raise ValueError("Magazine title is required.")
    blocks = _content(content)
    appearance = validate_design(design)
    magazine_id = "magazine_" + secrets.token_urlsafe(14)
    created_at = _now()
    with connect() as db:
        db.execute(
            """INSERT INTO engineering_magazines
               (magazine_id,creator_user_id,title,content_json,design_json,status,revision,created_at,updated_at)
               VALUES (?,?,?,?,?,'private',1,?,?)""",
            (magazine_id, creator_user_id, title.strip(), json.dumps(blocks), json.dumps(appearance), created_at, created_at),
        )
        _snapshot(db, magazine_id, creator_user_id, 1, title.strip(), blocks, appearance, created_at)
    return {"magazine_id": magazine_id, "title": title.strip(), "status": "private", "revision": 1}


def _snapshot(db, magazine_id, creator_user_id, revision, title, blocks, appearance, created_at):
    db.execute(
        """INSERT INTO engineering_magazine_revisions
           (revision_id,magazine_id,creator_user_id,revision,title,content_json,design_json,created_at)
           VALUES (?,?,?,?,?,?,?,?)""",
        (
            "magazine_revision_" + secrets.token_hex(12), magazine_id, creator_user_id,
            revision, title, json.dumps(blocks), json.dumps(appearance), created_at,
        ),
    )


def _get_row(magazine_id: str):
    with connect() as db:
        return db.execute(
            "SELECT * FROM engineering_magazines WHERE magazine_id=?",
            (magazine_id,),
        ).fetchone()


def get_magazine(magazine_id: str, viewer_user_id: str) -> dict:
    row = _get_row(magazine_id)
    if row is None:
        raise KeyError("Magazine was not found.")
    if row["creator_user_id"] != viewer_user_id and row["status"] != "published":
        raise PermissionError("Private drafts and review submissions are visible only to their creator and Platform Owner.")
    return _public_record(row)


def _public_record(row) -> dict:
    return {
        "magazine_id": row["magazine_id"],
        "creator_user_id": row["creator_user_id"],
        "title": row["title"],
        "content": json.loads(row["content_json"]),
        "design": json.loads(row["design_json"]),
        "status": row["status"],
        "revision": row["revision"],
        "review_note": row["review_note"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "published_at": row["published_at"],
    }


def list_magazines(user_id: str, *, include_published: bool = True) -> list[dict]:
    if not user_id:
        raise PermissionError("An authenticated engineer user_id is required.")
    sql = "SELECT * FROM engineering_magazines WHERE creator_user_id=?"
    args: list[object] = [user_id]
    if include_published:
        sql += " OR status='published'"
    sql += " ORDER BY updated_at DESC"
    with connect() as db:
        rows = db.execute(sql, args).fetchall()
    return [_public_record(row) for row in rows]


def edit_magazine(
    creator_user_id: str,
    magazine_id: str,
    *,
    title: str | None = None,
    content=None,
    design: dict | None = None,
) -> dict:
    with connect() as db:
        row = db.execute(
            "SELECT * FROM engineering_magazines WHERE magazine_id=?",
            (magazine_id,),
        ).fetchone()
        if row is None:
            raise KeyError("Magazine was not found.")
        if row["creator_user_id"] != creator_user_id:
            raise PermissionError("Only the creator can edit this magazine.")
        if row["status"] not in {"private", "revision", "rejected"}:
            raise PermissionError("Submitted or published magazines cannot be edited until returned for revision.")
        next_title = (title if title is not None else row["title"]).strip()
        if not next_title:
            raise ValueError("Magazine title is required.")
        next_content = _content(content) if content is not None else json.loads(row["content_json"])
        next_design = validate_design(design) if design is not None else json.loads(row["design_json"])
        next_revision = row["revision"] + 1
        now = _now()
        db.execute(
            """UPDATE engineering_magazines SET title=?,content_json=?,design_json=?,
               status='private',revision=?,updated_at=?,reviewer_user_id=NULL,review_note=NULL,published_at=NULL
               WHERE magazine_id=? AND creator_user_id=?""",
            (next_title, json.dumps(next_content), json.dumps(next_design), next_revision, now, magazine_id, creator_user_id),
        )
        _snapshot(db, magazine_id, creator_user_id, next_revision, next_title, next_content, next_design, now)
    return get_magazine(magazine_id, creator_user_id)


def submit_magazine(creator_user_id: str, magazine_id: str) -> dict:
    with connect() as db:
        row = db.execute(
            "SELECT * FROM engineering_magazines WHERE magazine_id=?",
            (magazine_id,),
        ).fetchone()
        if row is None or row["creator_user_id"] != creator_user_id:
            raise KeyError("Magazine was not found for this creator.")
        if row["status"] not in {"private", "revision", "rejected"}:
            raise ValueError("Only a private or revised magazine can be submitted.")
        blocks = json.loads(row["content_json"])
        if not blocks or not any(block["type"] in {"heading", "paragraph"} for block in blocks):
            raise ValueError("Add a title or paragraph before submission.")
        now = _now()
        db.execute(
            """UPDATE engineering_magazines SET status='pending',updated_at=?,reviewer_user_id=NULL,
               review_note=NULL WHERE magazine_id=?""",
            (now, magazine_id),
        )
    return {"magazine_id": magazine_id, "status": "pending", "revision": row["revision"]}


def review_magazine(
    owner_user_id: str,
    magazine_id: str,
    *,
    approve: bool,
    scientifically_credible: bool = False,
    minor_appropriate: bool = False,
    note: str = "",
) -> dict:
    if not _owner_id() or owner_user_id != _owner_id():
        raise PermissionError("Only the configured Platform Owner can review publications.")
    with connect() as db:
        row = db.execute(
            "SELECT * FROM engineering_magazines WHERE magazine_id=? AND status='pending'",
            (magazine_id,),
        ).fetchone()
        if row is None:
            raise ValueError("Only a pending submission can be reviewed.")
        if approve and not (scientifically_credible and minor_appropriate):
            raise ValueError("Publication requires explicit scientific credibility and minor-suitability checks.")
        status = "published" if approve else "revision"
        now = _now()
        db.execute(
            """UPDATE engineering_magazines SET status=?,reviewer_user_id=?,review_note=?,updated_at=?,
               published_at=? WHERE magazine_id=? AND status='pending'""",
            (status, owner_user_id, note.strip(), now, now if approve else None, magazine_id),
        )
    if approve:
        from engineering_contributor import record_accepted_contribution

        record_accepted_contribution(row["creator_user_id"], "magazine", magazine_id)
    return {"magazine_id": magazine_id, "status": status, "reviewer_user_id": owner_user_id}


def list_review_queue(owner_user_id: str) -> list[dict]:
    if not _owner_id() or owner_user_id != _owner_id():
        raise PermissionError("Only the configured Platform Owner can view the review queue.")
    with connect() as db:
        rows = db.execute(
            "SELECT * FROM engineering_magazines WHERE status='pending' ORDER BY updated_at",
        ).fetchall()
    return [_public_record(row) for row in rows]


def get_revision_history(magazine_id: str, requester_user_id: str) -> list[dict]:
    row = _get_row(magazine_id)
    if row is None:
        raise KeyError("Magazine was not found.")
    if requester_user_id != row["creator_user_id"] and row["status"] != "published":
        raise PermissionError("Only the creator can view a private magazine's revisions.")
    with connect() as db:
        if requester_user_id == row["creator_user_id"]:
            revisions = db.execute(
                """SELECT revision,title,content_json,design_json,created_at
                   FROM engineering_magazine_revisions WHERE magazine_id=? ORDER BY revision""",
                (magazine_id,),
            ).fetchall()
        else:
            # Public viewers see only the revision that was actually published.
            revisions = db.execute(
                """SELECT revision,title,content_json,design_json,created_at
                   FROM engineering_magazine_revisions WHERE magazine_id=? AND revision=?""",
                (magazine_id, row["revision"]),
            ).fetchall()
    return [
        dict(item) | {"content": json.loads(item["content_json"]), "design": json.loads(item["design_json"])}
        for item in revisions
    ]
