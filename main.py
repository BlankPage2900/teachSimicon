import talker
print("=== teachingSemicon ===")
print("Semiconductor AI Teacher")
print("Type 'exit' to quit.")


# Franke starts the conversation
try:
    opening = talker.learning_func(
        "A new student has just joined. "
        "Introduce yourself as Franke and warmly "
        "welcome the student. Start getting to know "
        "them by asking one friendly question about "
        "their background or interest in semiconductors."
    )

    print("\nFranke:", opening["explanation"])

except Exception as e:
    print("\nERROR:")
    print(type(e).__name__, e)


# Student conversation
while True:
    question = input("\nStudent: ")

    if question.lower().strip() in ["exit", "quit"]:
        print("Conversation ended.")
        break

    try:
        result = talker.learning_func(question)

        print("\nFranke:", result["explanation"])

    except Exception as e:
        print("\nERROR:")
        print(type(e).__name__, e)
