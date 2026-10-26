"""Structured post-session takeaways."""

from ..client.base import LLMClient
from ..guardrails.injection import frame_material
from ..schemas import SessionTakeaways


def create_session_takeaways(
    llm: LLMClient,
    material: str,
    weak_concepts: list[str],
    *,
    study_target: str = "",
) -> SessionTakeaways:
    return llm.structured(
        system=(
            "Buat catatan belajar ringkas berdasarkan materi dan hasil kuis. "
            "Jangan memasukkan jawaban bank kuis atau fakta di luar sumber."
        ),
        user=(
            f"{frame_material(material)}\n"
            f"Konsep yang perlu diulang: {weak_concepts}\n"
            f"Target sesi: {study_target[:500]}"
        ),
        schema=SessionTakeaways,
        model_tier="fast",
        max_tokens=700,
    )
