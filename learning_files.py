"""Small private text attachments for Beginner Friendly."""

import hashlib
import re
import secrets
from pathlib import Path


FILE_TYPES = {"txt", "md", "csv", "tsv", "json"}
MAX_FILE_BYTES = 50_000
FILE_ID = re.compile(r'[0-9a-f]{24}_[^<>:"/\\|?*\x00-\x1f]+\.(txt|md|csv|tsv|json)', re.IGNORECASE)


def _folder(account_path, user_id: str) -> Path:
    if not user_id:
        raise PermissionError("Sign in to access your learning files.")
    user_key = hashlib.sha256(user_id.encode("utf-8")).hexdigest()
    return Path(account_path).with_suffix(".learning_files") / user_key


def save_attachment(account_path, user_id: str, name: str, payload: bytes) -> str:
    name = re.sub(r'[\x00-\x1f<>:"/\\|?*]', "_", Path(name).name).strip(" .")
    stem, suffix = Path(name).stem[:90], Path(name).suffix.lower()
    if not stem or suffix.lstrip(".") not in FILE_TYPES:
        raise ValueError("Upload a TXT, Markdown, CSV, TSV, or JSON file.")
    _decode(payload)
    folder = _folder(account_path, user_id)
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{secrets.token_hex(12)}_{stem}{suffix}"
    with (folder / name).open("xb") as output:
        output.write(payload)
    return name


def list_attachments(account_path, user_id: str) -> list[str]:
    folder = _folder(account_path, user_id)
    return sorted(path.name for path in folder.iterdir()
                  if not path.is_symlink() and path.is_file() and FILE_ID.fullmatch(path.name)) if folder.is_dir() else []


def attachment_label(file_id: str) -> str:
    return file_id.split("_", 1)[1]


def read_attachment(account_path, user_id: str, file_id: str) -> dict[str, str]:
    if not FILE_ID.fullmatch(file_id):
        raise ValueError("Select a saved learning file.")
    path = _folder(account_path, user_id) / file_id
    if path.is_symlink():
        raise ValueError("Select a saved learning file.")
    with path.open("rb") as source:
        payload = source.read(MAX_FILE_BYTES + 1)
    return {"name": attachment_label(file_id), "text": _decode(payload)}


def graph_output_folder(account_path, user_id: str) -> Path:
    return _folder(account_path, user_id) / "graphs" / secrets.token_hex(12)


def graph_path(account_path, user_id: str, artifact: str) -> Path:
    folder = (_folder(account_path, user_id) / "graphs").resolve()
    path = (folder / artifact).resolve()
    if folder not in path.parents or path.suffix.lower() != ".png":
        raise ValueError("The learning chart is unavailable.")
    return path


def _decode(payload: bytes) -> str:
    if not payload or len(payload) > MAX_FILE_BYTES:
        raise ValueError("Learning attachments must be between 1 and 50,000 bytes.")
    try:
        text = payload.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError("Save the attachment as a UTF-8 text file.") from error
    if not text.strip() or "\x00" in text:
        raise ValueError("The attachment must contain readable UTF-8 text.")
    return text
