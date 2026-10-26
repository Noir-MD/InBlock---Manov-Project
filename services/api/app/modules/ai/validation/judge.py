"""Optional second-model correctness check for generated quiz questions."""

from ..client.base import LLMClient
from ..schemas import JudgePick, QuizQuestion


def judge_agrees(
    question: QuizQuestion,
    material_context: str,
    llm: LLMClient,
) -> bool:
    options = "\n".join(
        f"{index}. {option}" for index, option in enumerate(question.options)
    )
    result = llm.structured(
        system=(
            "Jawab soal hanya berdasarkan materi. Jangan menebak kunci atau "
            "menggunakan pengetahuan di luar sumber."
        ),
        user=(
            f"<materi>\n{material_context}\n</materi>\n"
            f"Pertanyaan: {question.question}\nOpsi:\n{options}\n"
            "Kembalikan indeks opsi yang benar sebagai JSON {\"index\":0}."
        ),
        schema=JudgePick,
        model_tier="strong",
        max_tokens=50,
    )
    return result.index == question.correct_index
