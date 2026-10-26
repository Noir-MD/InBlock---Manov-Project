"""Deterministic evidence and duplication checks for quiz questions."""

import re
from collections.abc import Iterable

from ..ingest.chunk import MaterialChunk
from ..schemas import QuizQuestion


def normalize_quote(value: str) -> str:
    return re.sub(r"[^\w]+", " ", value, flags=re.UNICODE).strip().casefold()


def evidence_exists(question: QuizQuestion, chunks: dict[str, str]) -> bool:
    text = chunks.get(question.evidence.chunk_id, "")
    quote = normalize_quote(question.evidence.quote)
    return bool(quote and quote in normalize_quote(text))


def repair_evidence_chunk(
    question: QuizQuestion, chunks: list[MaterialChunk]
) -> QuizQuestion:
    quote = normalize_quote(question.evidence.quote)
    if not quote:
        return question
    matching_chunks = [
        chunk
        for chunk in chunks
        if quote in normalize_quote(chunk.text)
    ]
    if not matching_chunks:
        return question
    matching_chunk = next(
        (
            chunk
            for chunk in matching_chunks
            if chunk.chunk_id == question.evidence.chunk_id
        ),
        matching_chunks[0],
    )
    if matching_chunk.chunk_id == question.evidence.chunk_id:
        return question
    return question.model_copy(
        update={
            "evidence": question.evidence.model_copy(
                update={"chunk_id": matching_chunk.chunk_id}
            )
        }
    )


def duplicate_question(
    question: QuizQuestion, accepted: Iterable[QuizQuestion]
) -> bool:
    normalized_question = normalize_quote(question.question)
    question_terms = set(normalized_question.split())
    if not question_terms:
        return True
    for previous in accepted:
        if normalized_question == normalize_quote(previous.question):
            return True
        previous_terms = set(normalize_quote(previous.question).split())
        union = question_terms | previous_terms
        if (
            union
            and len(question_terms & previous_terms) / len(union) >= 0.9
            and question.concept.casefold() == previous.concept.casefold()
        ):
            return True
    return False


def question_rejection_reason(
    question: QuizQuestion,
    chunks: list[MaterialChunk],
    accepted: Iterable[QuizQuestion],
) -> str | None:
    chunk_text = {chunk.chunk_id: chunk.text for chunk in chunks}
    if not evidence_exists(question, chunk_text):
        return "evidence tidak ditemukan di materi"
    if duplicate_question(question, accepted):
        return "soal duplikat"
    correct_option = question.options[question.correct_index]
    if normalize_quote(correct_option) in normalize_quote(question.question):
        return "jawaban sudah disebutkan di dalam pertanyaan"
    return None


def validate_question_bank(
    questions: list[QuizQuestion], chunks: list[MaterialChunk]
) -> list[QuizQuestion]:
    accepted: list[QuizQuestion] = []
    for candidate in questions:
        question = repair_evidence_chunk(candidate, chunks)
        if question_rejection_reason(question, chunks, accepted) is None:
            accepted.append(question)
    return accepted
