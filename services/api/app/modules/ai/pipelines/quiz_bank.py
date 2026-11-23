"""Grounded quiz-bank generation pipeline."""

from collections import Counter
from pathlib import Path
import sys
from uuid import uuid4

from pydantic import ValidationError

from ..client.base import LLMClient
from ..guardrails.injection import contains_prompt_injection, frame_material
from ..guardrails.limits import (
    MAX_QUESTIONS_PER_BANK,
    MAX_QUIZ_MATERIAL_CHARS,
    MIN_REMAINING_QUESTIONS,
    QUESTIONS_PER_ATTEMPT,
)
from ..ingest.chunk import MaterialChunk, chunk_material
from ..schemas import QuizBank, QuizBankDraft, QuizQuestion
from ..validation.judge import judge_agrees
from ..validation.quiz_checks import (
    question_rejection_reason,
    repair_evidence_chunk,
)


PROMPT_VERSION = "quiz_bank.v1"
PROMPT_PATH = (
    Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[6]))
    / "services"
    / "api"
    / "app"
    / "modules"
    / "ai"
    / "prompts"
    / "quiz_bank.v1.md"
)
QUIZ_BANK_SYSTEM = PROMPT_PATH.read_text(encoding="utf-8")


def _quiz_prompt(
    chunks: list[MaterialChunk],
    *,
    retry_guidance: str = "",
    question_count: int = MIN_REMAINING_QUESTIONS,
) -> str:
    contents = "\n\n".join(
        f'<chunk id="{chunk.chunk_id}">\n{chunk.text}\n</chunk>'
        for chunk in chunks
    )
    return (
        f"Hasilkan tepat {question_count} soal untuk bank kuis. "
        "Setiap soal wajib memiliki empat opsi berbeda tanpa pengulangan, serta "
        "jaga pertanyaan, opsi, penjelasan, konsep, dan kutipan evidence tetap "
        "ringkas agar seluruh keluaran muat dalam satu objek JSON. "
        "Pastikan semua konsep dan jawaban dapat "
        "dibuktikan oleh kutipan evidence. Kembalikan material_id, prompt_version, "
        "dan questions sebagai array JSON yang sesuai skema.\n"
        f"material_id: {chunks[0].chunk_id.split(':', 1)[0]}\n"
        f"prompt_version: {PROMPT_VERSION}\n"
        f"{retry_guidance}\n"
        f"{frame_material(contents)}"
    )


def generate_quiz_bank(
    llm: LLMClient,
    material: str,
    *,
    material_id: str | None = None,
    use_judge: bool = False,
) -> QuizBank:
    if not isinstance(material, str) or not material.strip():
        raise ValueError("Masukkan atau unggah materi sebelum sesi belajar.")
    if len(material) > MAX_QUIZ_MATERIAL_CHARS:
        raise ValueError(
            f"Materi kuis maksimal {MAX_QUIZ_MATERIAL_CHARS:,} karakter. "
            "Ringkas materi sebelum mencoba lagi."
        )
    material_id = material_id or uuid4().hex
    if contains_prompt_injection(material):
        material = frame_material(material)
    chunks = chunk_material(material_id, material)
    if not chunks:
        raise ValueError("Tidak ada teks yang dapat digunakan untuk membuat kuis.")

    unique_ids: set[str] = set()
    validated = []
    rejected: Counter[str] = Counter()
    for attempt in range(2):
        question_count = (
            MIN_REMAINING_QUESTIONS
            if attempt == 0
            else MIN_REMAINING_QUESTIONS - len(validated)
        )
        if attempt == 0:
            retry_guidance = ""
        else:
            retry_guidance = (
                "PERBAIKAN: respons sebelumnya tidak menghasilkan cukup soal "
                "yang lolos validasi. Hasilkan soal pengganti yang baru. Pastikan "
                "kutipan evidence disalin persis dari teks chunk dan gunakan "
                "chunk_id yang tertera. Jangan mengulang pertanyaan yang sudah "
                f"diterima: {[question.question for question in validated]}. "
                f"Masalah sebelumnya: {dict(rejected)}."
            )
        raw_bank = llm.structured(
            system=QUIZ_BANK_SYSTEM,
            user=_quiz_prompt(
                chunks,
                retry_guidance=retry_guidance,
                question_count=question_count,
            ),
            schema=QuizBankDraft,
            model_tier="strong",
            max_tokens=5000,
            temperature=0.2,
        )
        for draft in raw_bank.questions:
            try:
                candidate = QuizQuestion.model_validate(draft.model_dump())
            except ValidationError as error:
                issue = error.errors()[0]
                field = ".".join(str(part) for part in issue["loc"])
                rejected[f"skema soal {field}: {issue['msg']}"] += 1
                continue
            question = repair_evidence_chunk(candidate, chunks)
            reason = question_rejection_reason(question, chunks, validated)
            if reason is not None:
                rejected[reason] += 1
                continue
            if question.id in unique_ids:
                rejected["ID soal duplikat"] += 1
                continue
            unique_ids.add(question.id)
            validated.append(question)
        if len(validated) >= MIN_REMAINING_QUESTIONS:
            break

    if use_judge:
        context = "\n\n".join(chunk.text for chunk in chunks)
        validated = [
            question
            for question in validated
            if judge_agrees(question, context, llm)
        ]
    if len(validated) < MIN_REMAINING_QUESTIONS:
        raise ValueError(
            f"AI menghasilkan {len(validated)} soal valid; dibutuhkan minimal "
            f"{MIN_REMAINING_QUESTIONS}. Penyebab soal ditolak: {dict(rejected)}. "
            "Coba gunakan model yang lebih kuat dalam mengikuti format JSON dan "
            "mengutip materi, atau unggah materi yang lebih lengkap."
        )
    return QuizBank(
        material_id=material_id,
        prompt_version=PROMPT_VERSION,
        questions=validated[:MAX_QUESTIONS_PER_BANK],
    )


def select_quiz_attempt(
    bank: QuizBank,
    *,
    previously_seen: set[str] | None = None,
    count: int = QUESTIONS_PER_ATTEMPT,
) -> list[dict[str, object]]:
    if not 1 <= count <= QUESTIONS_PER_ATTEMPT:
        raise ValueError("Jumlah soal kuis tidak valid.")
    seen = previously_seen or set()
    available = [
        question for question in bank.questions if question.id not in seen
    ]
    if len(available) < count:
        available = list(bank.questions)

    selected = available[:]
    import random

    random.SystemRandom().shuffle(selected)
    return [
        {
            "id": question.id,
            "question": question.question,
            "options": question.options,
            "answer": question.correct_index,
            "explanation": question.explanation,
            "difficulty": question.difficulty,
            "concept": question.concept,
            "evidence": question.evidence.model_dump(),
        }
        for question in selected[:count]
    ]


def generate_ai_quiz(llm: LLMClient, material: str) -> list[dict[str, object]]:
    bank = generate_quiz_bank(llm, material)
    return select_quiz_attempt(bank)
