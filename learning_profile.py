
import json

from blankpage_shared.accounts import (
    create_user_memory,
    get_user_memory,
    hash_password,
    load_memory,
    login_user,
    register_user,
    save_memory,
    verify_password,
)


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
    from learning_llm import ask_llm

    instructions = """
You are Frank's memory extraction system.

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
        student_message, use_tools=False, json_output=True,
    )

    try:
        response = response.strip()

        if response.startswith("```"):
            response = response.split("\n", 1)[1]
            response = response.rsplit("```", 1)[0].strip()

        result = json.loads(response)
        if (isinstance(result, dict) and isinstance(result.get("user_information"), dict)
                and all(isinstance(result.get(key), list) for key in ("knowledge_feedback", "clarification"))):
            return result
        return None

    except (json.JSONDecodeError, TypeError, IndexError, AttributeError):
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

# ==================================
# TERMINAL TEST
# ==================================

if __name__ == "__main__":

    database = load_memory("memory_test.json")

    print("Welcome to Frank!")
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
