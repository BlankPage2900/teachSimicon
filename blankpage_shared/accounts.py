"""Shared BlankPage account and password storage."""

import hashlib
import json
import secrets
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path
from threading import RLock


_account_edits = RLock()


@contextmanager
def edit_accounts(filename):
    """Serialize read-modify-write operations in the application process."""
    with _account_edits:
        database = load_memory(filename)
        yield database
        save_memory(database, filename)


def save_learning_memory(filename, user_id, memory):
    with edit_accounts(filename) as database:
        record = database["users"][user_id]
        for field in ("user_information", "knowledge_feedback", "clarification"):
            record[field] = memory[field]


def save_memory(database, filename="memory.json"):
    path = Path(filename)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            json.dump(database, file, indent=4, ensure_ascii=False)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def load_memory(filename="memory.json"):

    try:

        with open(filename, "r", encoding="utf-8") as file:
            return json.load(file)

    except FileNotFoundError:

        print("No memory database found. Creating a new database.")

        return {
            "users": {}
        }


# ==================================
# USER ACCOUNT
# ==================================

def create_user_memory(user_id, username, password_hash):

    return {
        "user_id": user_id,
        "username": username,
        "password_hash": password_hash,

        "user_information": {
            "name": None,
            "knowledge_state": [],
            "interest": [],
            "learning_goal": [],
            "learning_motivation": [],
            "personal_context": []
        },

        "knowledge_feedback": [],
        "clarification": [],

        # Engineering Mode private notes stay inside the same per-user account
        # record. They are never copied into the shared Knowledge Store.
        "engineering_private_memory": [],

        "timeline": {
            "projects": []
        }
    }


def register_user(database, username, password):

    username = username.strip()

    # Check whether username already exists
    for user in database["users"].values():

        if user["username"].casefold() == username.casefold():
            print("Username already exists.")
            return None

    # Generate unique user ID
    user_id = "user_" + uuid.uuid4().hex[:12]

    password_hash = hash_password(password)

    user_memory = create_user_memory(
        user_id,
        username,
        password_hash
    )

    database["users"][user_id] = user_memory

    print("Registration successful!")

    return user_id


# ==================================
# PASSWORD SECURITY
# ==================================

def hash_password(password):

    salt = secrets.token_bytes(16)

    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        600_000
    )

    return {
        "salt": salt.hex(),
        "hash": password_hash.hex()
    }


def verify_password(password, stored_password):

    salt = bytes.fromhex(stored_password["salt"])

    check_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        600_000
    )

    return secrets.compare_digest(
        check_hash.hex(),
        stored_password["hash"]
    )


# ==================================
# LOGIN
# ==================================

def login_user(database, username, password):

    username = username.strip()

    for user_id, user_memory in database["users"].items():

        if user_memory["username"].casefold() == username.casefold():

            if verify_password(
                password,
                user_memory["password_hash"]
            ):

                print("Login successful!")
                return user_id

            print("Incorrect password.")
            return None

    print("Username not found.")
    return None


# ==================================
# GET USER MEMORY
# ==================================

def get_user_memory(database, user_id):

    if user_id not in database["users"]:

        print("User not found.")
        return None

    return database["users"][user_id]
