"""Material-grounded concept explanation pipeline."""

from ..client.base import LLMClient
from ..guardrails.injection import frame_material
from ..guardrails.limits import MAX_QUIZ_MATERIAL_CHARS
from ..ingest.chunk import chunk_material
from ..schemas import ConceptAnswer


def _relevant_chunks(question: str, chunks, count: int = 5):
    query_terms = set(question.casefold().split())
    ranked = sorted(
        chunks,
        key=lambda chunk: len(
            query_terms & set(chunk.text.casefold().split())
        ),
        reverse=True,
    )
    return ranked[:count]


def explain_concept(
    llm: LLMClient,
    material: str,
    question: str,
    *,
    material_id: str = "material",
) -> ConceptAnswer:
    if not question.strip() or len(question) > 1000:
        raise ValueError("Pertanyaan wajib diisi dan maksimal 1.000 karakter.")
    if not material.strip() or len(material) > MAX_QUIZ_MATERIAL_CHARS:
        raise ValueError("Materi kosong atau melebihi batas 30.000 karakter.")
    chunks = _relevant_chunks(question, chunk_material(material_id, material))
    context = "\n\n".join(
        f'<chunk id="{chunk.chunk_id}">\n{chunk.text}\n</chunk>'
        for chunk in chunks
    )
    return llm.structured(
        system=(
            "Kamu tutor yang sabar. Jawab dengan bahasa sederhana dan berdasarkan "
            "potongan materi. Sertakan kutipan sumber. Jika jawaban tidak ada dalam "
            "materi, nyatakan grounded=false. Jangan pernah mengungkap kuis."
        ),
        user=f"Pertanyaan:\n{question}\n\n{frame_material(context)}",
        schema=ConceptAnswer,
        model_tier="fast",
        max_tokens=500,
    )
