"""Local-first storage paths for Engineering Mode.

The file backend keeps Project Storage and Global Storage at the same level.
It does not move or copy any existing dataset files. A future cloud backend
can implement the same path/asset interface without changing project records.
"""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent


def _root() -> Path:
    return Path(
        os.environ.get("FRANKE_ENGINEERING_DATA_DIR", str(BASE_DIR / "engineering_uploads"))
    ).expanduser().resolve()


def _user_key(user_id: str) -> str:
    if not user_id:
        raise PermissionError("An authenticated engineer is required.")
    return hashlib.sha256(user_id.encode("utf-8")).hexdigest()[:20]


def _safe_project_part(project_id: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", str(project_id).strip()).strip("._-")
    if not safe:
        raise ValueError("A valid Project ID is required.")
    return safe[:80]


def project_storage_path(user_id: str, project_id: str, *, create: bool = False) -> Path:
    """Return the existing per-user/per-project folder used by dataset uploads."""
    root = _root()
    path = (root / _user_key(user_id) / _safe_project_part(project_id)).resolve()
    if root not in path.parents:
        raise ValueError("Project Storage path is outside the configured storage root.")
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def global_storage_path(user_id: str, *, create: bool = False) -> Path:
    """Return this V0 owner's Global Storage folder, separate from Project folders."""
    root = _root()
    path = (root / _user_key(user_id) / "_global").resolve()
    if root not in path.parents:
        raise ValueError("Global Storage path is outside the configured storage root.")
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def ensure_storage_roots(user_id: str) -> dict[str, str]:
    """Create the local Project and Global roots without touching any assets."""
    project_root = _root() / _user_key(user_id)
    project_root.mkdir(parents=True, exist_ok=True)
    global_root = global_storage_path(user_id, create=True)
    return {"project_storage_root": str(project_root), "global_storage_root": str(global_root)}
