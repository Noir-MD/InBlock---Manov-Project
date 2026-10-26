"""Deterministic material chunking with stable IDs and bounded overlap."""

import hashlib
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class MaterialChunk:
    chunk_id: str
    text: str
    order: int


def chunk_material(
    material_id: str,
    text: str,
    *,
    target_words: int = 500,
    overlap_words: int = 50,
) -> list[MaterialChunk]:
    if target_words < 1 or overlap_words < 0 or overlap_words >= target_words:
        raise ValueError("Ukuran chunk atau overlap tidak valid.")
    normalized = re.sub(r"[ \t]+", " ", text.replace("\r\n", "\n")).strip()
    if not normalized:
        return []

    sections = re.split(r"(?m)(?=^\s{0,3}#{1,6}\s+)", normalized)
    chunks: list[MaterialChunk] = []
    for section in sections:
        words = section.split()
        if not words:
            continue
        step = target_words - overlap_words
        for start in range(0, len(words), step):
            content = " ".join(words[start : start + target_words]).strip()
            if not content:
                continue
            order = len(chunks)
            digest = hashlib.sha256(
                f"{material_id}:{order}:{content}".encode("utf-8")
            ).hexdigest()[:16]
            chunks.append(
                MaterialChunk(
                    chunk_id=f"{material_id}:{digest}",
                    text=content,
                    order=order,
                )
            )
    return chunks
