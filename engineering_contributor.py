"""Accepted contribution tracking and configurable count leaderboards."""

from __future__ import annotations

from datetime import datetime, timezone

from engineering_store import connect


LEADERBOARD_METRICS = {
    "accepted_contributions": "Accepted contributions",
    "accepted_datasets": "Validated dataset uploads",
    "accepted_knowledge": "Approved Knowledge Store entries",
    "published_magazines": "Published magazines",
}


def _stamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def _accepted_asset(creator_user_id: str, contribution_type: str, resource_id: str) -> bool:
    table_column = {
        "dataset": ("engineering_datasets", "dataset_id"),
        "knowledge": ("engineering_knowledge", "entry_id"),
        "magazine": ("engineering_magazines", "magazine_id"),
    }.get(contribution_type)
    if table_column is None:
        raise ValueError("Only approved knowledge entries and published magazines count as contributions.")
    table, id_column = table_column
    columns = "creator_user_id,status" if contribution_type != "dataset" else "owner_user_id"
    creator_column = "owner_user_id" if contribution_type == "dataset" else "creator_user_id"
    with connect() as db:
        row = db.execute(
            f"SELECT {columns} FROM {table} WHERE {id_column}=?",
            (resource_id,),
        ).fetchone()
    accepted_status = {
        "knowledge": "approved",
        "magazine": "published",
        "dataset": None,
    }[contribution_type]
    return bool(
        row
        and row[creator_column] == creator_user_id
        and (accepted_status is None or row["status"] == accepted_status)
    )


def record_accepted_contribution(
    creator_user_id: str,
    contribution_type: str,
    resource_id: str,
) -> dict:
    """Record exactly once, and only after its resource has been accepted."""
    if not creator_user_id or not resource_id:
        raise ValueError("Creator and resource IDs are required.")
    if not _accepted_asset(creator_user_id, contribution_type, resource_id):
        raise ValueError("Failed, pending, rejected, or another user's work is not an accepted contribution.")
    contribution_id = f"{contribution_type}:{resource_id}"
    with connect() as db:
        db.execute(
            """INSERT OR IGNORE INTO engineering_contributions
               (contribution_id,creator_user_id,contribution_type,resource_id,status,accepted_at)
               VALUES (?,?,?,?,'accepted',?)""",
            (contribution_id, creator_user_id, contribution_type, resource_id, _stamp()),
        )
        row = db.execute(
            "SELECT * FROM engineering_contributions WHERE contribution_id=?",
            (contribution_id,),
        ).fetchone()
        if row["creator_user_id"] != creator_user_id:
            raise PermissionError("Contribution is already associated with a different creator.")
    return dict(row)


def set_contributor_profile(
    user_id: str,
    *,
    display_name: str | None = None,
    listed_publicly: bool = False,
) -> dict:
    """Set an optional public name and opt in or out of the public leaderboard."""
    if not user_id:
        raise ValueError("An authenticated engineer user_id is required.")
    if display_name is not None and (not display_name.strip() or len(display_name.strip()) > 40):
        raise ValueError("Public display name must contain 1 to 40 characters.")
    with connect() as db:
        db.execute(
            """INSERT INTO engineering_contributor_profiles(user_id,display_name,listed_publicly,updated_at)
               VALUES (?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
                 display_name=excluded.display_name, listed_publicly=excluded.listed_publicly,
                 updated_at=excluded.updated_at""",
            (user_id, display_name.strip() if display_name else None, int(listed_publicly), _stamp()),
        )
    return get_contributor_profile(user_id)


def _public_profiles() -> dict[str, str]:
    with connect() as db:
        rows = db.execute(
            "SELECT user_id,display_name FROM engineering_contributor_profiles WHERE listed_publicly=1"
        ).fetchall()
    return {
        row["user_id"]: (row["display_name"] or f"Engineer {row['user_id'][-4:]}")
        for row in rows
    }


def get_contribution_history(user_id: str, *, requester_user_id: str) -> list[dict]:
    if user_id != requester_user_id:
        raise PermissionError("Contribution history is private to its creator.")
    with connect() as db:
        rows = db.execute(
            """SELECT contribution_type,resource_id,status,accepted_at
               FROM engineering_contributions
               WHERE creator_user_id=? ORDER BY accepted_at DESC""",
            (user_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_contributor_profile(user_id: str, *, requester_user_id: str | None = None) -> dict:
    with connect() as db:
        profile = db.execute(
            "SELECT display_name,listed_publicly FROM engineering_contributor_profiles WHERE user_id=?",
            (user_id,),
        ).fetchone()
        if requester_user_id and requester_user_id != user_id and not (
            profile and profile["listed_publicly"]
        ):
            raise PermissionError("This contributor has not made their profile public.")
        counts = db.execute(
            """SELECT contribution_type,COUNT(*) AS count
               FROM engineering_contributions WHERE creator_user_id=? AND status='accepted'
               GROUP BY contribution_type""",
            (user_id,),
        ).fetchall()
    by_type = {row["contribution_type"]: int(row["count"]) for row in counts}
    total = sum(by_type.values())
    return {
        "user_id": user_id,
        "display_name": (profile["display_name"] if profile and profile["display_name"] else f"Engineer {user_id[-4:]}"),
        "listed_publicly": bool(profile and profile["listed_publicly"]),
        "accepted_contributions": total,
        "accepted_datasets": by_type.get("dataset", 0),
        "approved_knowledge": by_type.get("knowledge", 0),
        "published_magazines": by_type.get("magazine", 0),
    }


def get_leaderboard(metric: str = "accepted_contributions") -> dict:
    """Return count-based leaderboard data; the metric is explicitly selectable."""
    if metric not in LEADERBOARD_METRICS:
        raise ValueError(f"metric must be one of {', '.join(LEADERBOARD_METRICS)}")
    with connect() as db:
        rows = db.execute(
            """SELECT creator_user_id, contribution_type, COUNT(*) AS count
               FROM engineering_contributions WHERE status='accepted'
               GROUP BY creator_user_id, contribution_type"""
        ).fetchall()
    aggregates: dict[str, dict] = {}
    for row in rows:
        item = aggregates.setdefault(row["creator_user_id"], {
            "user_id": row["creator_user_id"],
            "accepted_contributions": 0,
            "accepted_datasets": 0,
            "accepted_knowledge": 0,
            "published_magazines": 0,
        })
        count = int(row["count"])
        item["accepted_contributions"] += count
        if row["contribution_type"] == "knowledge":
            item["accepted_knowledge"] = count
        elif row["contribution_type"] == "magazine":
            item["published_magazines"] = count
        elif row["contribution_type"] == "dataset":
            item["accepted_datasets"] = count
    names = _public_profiles()
    leaderboard = list(aggregates.values())
    leaderboard = [item for item in leaderboard if item["user_id"] in names]
    leaderboard.sort(key=lambda item: (-item[metric], names.get(item["user_id"], item["user_id"])))
    for index, item in enumerate(leaderboard, start=1):
        item["display_name"] = names.get(item["user_id"], f"Engineer {item['user_id'][-4:]}")
        item["rank"] = index if item[metric] > 0 else None
        item.pop("user_id", None)
    return {"metric": metric, "metric_label": LEADERBOARD_METRICS[metric], "contributors": leaderboard}
