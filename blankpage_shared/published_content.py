"""Read-only projections of explicitly published content."""

import json

from engineering_store import connect


def get_learning_fun_facts(limit: int = 5) -> list[dict]:
    """Return owner-approved, sourced Fun Facts suitable for Learning Mode."""
    limit = max(1, min(int(limit), 20))
    with connect() as db:
        rows = db.execute(
            """SELECT title,content,source,creator_user_id,created_at
               FROM engineering_knowledge
               WHERE category='Fun Facts' AND visibility='shared' AND status='approved'
               ORDER BY reviewed_at DESC LIMIT ?""",
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]

def get_learning_magazines(limit: int = 3) -> list[dict]:
    """Return published magazines for Learning Mode; drafts never appear here."""
    limit = max(1, min(int(limit), 10))
    with connect() as db:
        rows = db.execute(
            """SELECT magazine_id,creator_user_id,title,content_json,design_json,revision,published_at
               FROM engineering_magazines WHERE status='published'
               ORDER BY published_at DESC LIMIT ?""",
            (limit,),
        ).fetchall()
    return [
        dict(row) | {"content": json.loads(row["content_json"]), "design": json.loads(row["design_json"])}
        for row in rows
    ]
