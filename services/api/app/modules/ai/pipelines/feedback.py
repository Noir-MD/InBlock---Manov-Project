"""Grounded feedback for incorrect quiz answers."""

from ..client.base import LLMClient
from ..guardrails.injection import frame_material
from ..schemas import AnswerFeedback, QuizQuestion


def explain_incorrect_answer(
    llm: LLMClient,
    material: str,
    question: QuizQuestion,
    user_answer: str,
) -> AnswerFeedback:
    if question.options[question.correct_index] == user_answer:
        return AnswerFeedback(
            question_id=question.id,
            verdict="correct",
            why_user_wrong=None,
            correct_explanation=question.explanation,
            review_hint=question.evidence,
        )
    return llm.structured(
        system=(
            "Jelaskan kesalahpahaman secara ramah dan berdasarkan materi. Jangan "
            "mengubah kunci jawaban. Kutip bagian materi untuk ditinjau."
        ),
        user=(
            f"{frame_material(material)}\n"
            f"Soal: {question.question}\n"
            f"Jawaban pengguna: {user_answer}\n"
            f"Jawaban benar: {question.options[question.correct_index]}\n"
            f"Penjelasan dasar: {question.explanation}\n"
            f"Evidence: {question.evidence.model_dump()}"
        ),
        schema=AnswerFeedback,
        model_tier="fast",
        max_tokens=400,
    )
