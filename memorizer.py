
import json
import uuid
import hashlib
import secrets


# ==================================
# INPUT CLEANING
# ==================================

def clean_input(text):
    return text.strip()


# ==================================
# MEMORY EXTRACTION
# ==================================

def extract_memory(student_message):

    # Import only when memory extraction is needed.
    # This prevents login/register from loading scientific datasets.
    from llm_client import ask_llm

    instructions = """
You are Franke's memory extraction system.

Analyse the student's message and extract useful information.

Separate the information into THREE categories:

1. user_information
   - name
   - knowledge_state
   - interest
   - learning_goal
   - learning_motivation
   - personal_context

2. knowledge_feedback
   - scientific_correction
   - teaching_feedback
   - other

3. clarification
   - original_message
   - unclear_point
   - clarification_question
   - interpretation
   - confidence
   - status

RULES:

- Only extract information that is useful for future interactions.
- Never invent personal information or learning abilities.
- Distinguish explicit information from inferred information.
- Never ask students to reveal personal or family issues.
- Only record sensitive personal context when voluntarily shared
  and relevant to supporting their learning.
- A message may contain multiple categories.
- If nothing belongs in a category, return an empty list.
- Do not treat an unclear statement as a confirmed fact.
- If the meaning is unclear, record the uncertainty.

Return ONLY valid JSON using this structure:

{
    "user_information": {
        "name": null,
        "knowledge_state": [],
        "interest": [],
        "learning_goal": [],
        "learning_motivation": [],
        "personal_context": []
    },
    "knowledge_feedback": [],
    "clarification": []
}
"""

    response = ask_llm(
        instructions,
        student_message
    )

    print("RESPONSE TYPE:", type(response))
    print("RAW RESPONSE:", repr(response))

    try:
        response = response.strip()

        if response.startswith("```"):
            response = response.split("\n", 1)[1]
            response = response.rsplit("```", 1)[0].strip()

        result = json.loads(response)
        return result

    except (json.JSONDecodeError, TypeError, IndexError) as e:
        print("JSON ERROR:", repr(e))
        print("CLEANED RESPONSE:", repr(response))
        return None


# ==================================
# MEMORY UPDATE
# ==================================

def update_memory(memory, extracted):

    if not extracted:
        print("No valid memory extracted.")
        return memory

    user_info = extracted.get("user_information", {})
    stored_info = memory["user_information"]

    # Update user information
    for category, new_items in user_info.items():

        if category == "name":

            if new_items is not None:
                stored_info["name"] = new_items

            continue

        if category in stored_info and isinstance(new_items, list):

            for item in new_items:

                if item not in stored_info[category]:
                    stored_info[category].append(item)

    # Update knowledge feedback
    for item in extracted.get("knowledge_feedback", []):

        if item not in memory["knowledge_feedback"]:
            memory["knowledge_feedback"].append(item)

    # Update clarification
    for item in extracted.get("clarification", []):

        if item not in memory["clarification"]:
            memory["clarification"].append(item)

    return memory


def process_message(memory, student_message):

    extracted = extract_memory(student_message)

    if extracted is None:
        print("Memory extraction failed.")
        return memory

    return update_memory(memory, extracted)


# ==================================
# DATABASE
# ==================================

def save_memory(database, filename="memory.json"):

    with open(filename, "w", encoding="utf-8") as file:

        json.dump(
            database,
            file,
            indent=4,
            ensure_ascii=False
        )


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

        "timeline": {
            "projects": []
        }
    }


def register_user(database, username, password):

    username = clean_input(username)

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

    username = clean_input(username)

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


# ==================================
# TERMINAL TEST
# ==================================

if __name__ == "__main__":

    database = load_memory("memory_test.json")

    print("Welcome to Franke!")
    print("1. Register")
    print("2. Login")

    choice = input("Choose: ")

    username = clean_input(input("Username: "))
    password = input("Password: ")

    if choice == "1":

        user_id = register_user(
            database,
            username,
            password
        )

        if user_id is None:
            exit()

    elif choice == "2":

        user_id = login_user(
            database,
            username,
            password
        )

        if user_id is None:
            exit()

    else:

        print("Invalid choice.")
        exit()

    memory = get_user_memory(database, user_id)

    student_message = input("Student: ")

    memory = process_message(
        memory,
        student_message
    )

    save_memory(database, "memory_test.json")

    print("\nUpdated user memory:")

    print(
        json.dumps(
            memory,
            indent=4,
            ensure_ascii=False
        )
    )
