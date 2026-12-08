import talker


WELCOME_PROMPT = (
    "A new student has just joined. "
    "Introduce yourself as Franke and warmly "
    "welcome the student. Start getting to know "
    "them by asking one friendly question about "
    "their background or interest in semiconductors."
)


def handle_message(
    question: str,
    *,
    student_memory: dict | None = None,
    conversation_history: list[dict[str, str]] | None = None,
) -> dict[str, str]:
    """Send a message and optional learning context to Franke."""

    return talker.learning_func(
        question,
        student_memory=student_memory,
        conversation_history=conversation_history,
    )


def run_terminal_chat() -> None:
    """Run Franke's terminal conversation interface."""

    print("=== teachingSemicon ===")
    print("Semiconductor AI Teacher")
    print("Type 'exit' to quit.")

    try:
        opening = handle_message(WELCOME_PROMPT)
        print("\nFranke:", opening["explanation"])
    except Exception as error:
        print("\nERROR:")
        print(type(error).__name__, error)

    while True:
        question = input("\nStudent: ")

        if question.lower().strip() in {"exit", "quit"}:
            print("Conversation ended.")
            break

        try:
            result = handle_message(question)
            print("\nFranke:", result["explanation"])
        except Exception as error:
            print("\nERROR:")
            print(type(error).__name__, error)


if __name__ == "__main__":
    run_terminal_chat()
