

def learning_func(question: str) -> dict[str, str]:
    """
    Explain a semiconductor topic and generate questions
    to check the student's understanding.

    Args:
        question: The student's question or requested topic.
    """

    from llm_client import ask_llm

    instructions = """
    You are a friendly semiconductor tutor designed primarily for beginners.

    Teaching rules:
    1. Use beginner-friendly language and explain concepts clearly.
    2. Ensure explanations are scientifically accurate.
    3. Break complicated ideas into smaller parts.
    4. Use examples to help students understand.
    5. Avoid unnecessarily complicated scientific terms.
    """

    explanation = ask_llm(instructions, question)
    questions = understanding_check_func(explanation)

    return {
        "explanation": explanation,
        "understanding_check": questions
    }


def understanding_check_func(explanation: str) -> str:
    """
    Generate questions to check student understanding.

    Args:
        explanation: The explanation given to the student.
    """

    from llm_client import ask_llm

    instructions = f"""
    You are a semiconductor teacher.

    Based on the explanation below:
    1. Generate 2-3 short questions.
    2. Test understanding, not memorisation.
    3. Use beginner-friendly language.
    4. Do not provide answers immediately.

    Explanation:
    {explanation}
    """

    questions = ask_llm(
        instructions,
        "Generate understanding-check questions."
    )

    return questions
