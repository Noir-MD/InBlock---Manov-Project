"""Extract and persist text-based learning materials."""

import os
import tempfile
import uuid
from pathlib import Path
from io import BytesIO

MAX_MATERIAL_BYTES = 10 * 1024 * 1024
MAX_MATERIAL_CHARS = 100_000
SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".md"}


def extract_material_text(filename: str, contents: bytes) -> str:
    suffix = Path(filename).suffix.casefold()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError("Format berkas tidak didukung. Gunakan PDF, TXT, atau Markdown.")
    if not contents:
        raise ValueError("Berkas materi kosong.")
    if len(contents) > MAX_MATERIAL_BYTES:
        raise ValueError("Ukuran berkas maksimal 10 MB.")

    if suffix == ".pdf":
        if not contents.startswith(b"%PDF-"):
            raise ValueError("Berkas tidak memiliki format PDF yang valid.")
        os.environ["CRYPTOGRAPHY_OPENSSL_NO_LEGACY"] = "1"
        try:
            from pypdf import PdfReader
            from pypdf.errors import PdfReadError
        except ImportError as error:
            raise RuntimeError(
                "Dukungan PDF belum tersedia. Pasang dependensi requirements.txt."
            ) from error
        try:
            reader = PdfReader(BytesIO(contents))
            if reader.is_encrypted:
                raise ValueError("PDF dilindungi kata sandi dan tidak dapat dibaca.")
            text = "\n\n".join(page.extract_text() or "" for page in reader.pages)
        except (PdfReadError, OSError) as error:
            raise ValueError(f"PDF tidak dapat dibaca: {error}") from error
        if not text.strip():
            raise ValueError(
                "PDF tidak berisi teks yang dapat diekstrak. PDF hasil scan belum didukung."
            )
    else:
        try:
            text = contents.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise ValueError("Berkas teks harus menggunakan encoding UTF-8.") from error
        if not text.strip():
            raise ValueError("Berkas materi tidak berisi teks.")

    if len(text) > MAX_MATERIAL_CHARS:
        raise ValueError("Materi hasil ekstraksi melebihi batas 100.000 karakter.")
    return text.strip()


def save_uploaded_material(material_dir: Path, filename: str, contents: bytes) -> str:
    material_dir.mkdir(parents=True, exist_ok=True)
    material_id = uuid.uuid4().hex
    stored_path = material_dir / f"{material_id}{Path(filename).suffix.casefold()}"
    temporary_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=material_dir, suffix=".tmp", delete=False
        ) as output:
            temporary_path = output.name
            output.write(contents)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary_path, stored_path)
    except OSError:
        if temporary_path:
            try:
                os.unlink(temporary_path)
            except FileNotFoundError:
                pass
        raise
    return material_id
