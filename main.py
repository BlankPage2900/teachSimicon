
from llm_client import ask_llm

instructions = """
You are a semiconductor assistant.

If the student asks for material information,
use the available Python tools to retrieve the data.

Explain the retrieved information clearly.
Do not invent material properties.
"""

print("=== teachingSemicon Test ===")

while True:
    question = input("\nStudent: ")

    if question.lower() in ["exit", "quit"]:
        print("Test ended.")
        break

    try:
        answer = ask_llm(instructions, question)

        print("\nGemini:")
        print(answer)

    except Exception as e:
        print("\nERROR:")
        print(type(e).__name__, e)
