import os
from email.message import Message
from io import BytesIO
from types import SimpleNamespace

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from inblock_server import InBlockHandler
from services.api.app.modules.ai.ingest.extract import (
    extract_material_text,
    save_uploaded_material,
)


def test_extracts_utf8_text_material() -> None:
    assert (
        extract_material_text("catatan.md", b"\xef\xbb\xbfMateri belajar")
        == "Materi belajar"
    )


def test_rejects_unsupported_material_type() -> None:
    with pytest.raises(ValueError, match="Format berkas tidak didukung"):
        extract_material_text("catatan.docx", b"not a supported file")


def test_rejects_pdf_without_valid_pdf_content() -> None:
    with pytest.raises(ValueError, match="format PDF yang valid"):
        extract_material_text("catatan.pdf", b"not a PDF")


def test_rejects_pdf_without_extractable_text() -> None:
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    pdf = BytesIO()
    writer.write(pdf)

    with pytest.raises(ValueError, match="PDF hasil scan belum didukung"):
        extract_material_text("catatan.pdf", pdf.getvalue())


def test_extracts_text_from_pdf_without_legacy_openssl_provider(monkeypatch) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=100, height=100)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject(
                {NameObject("/F1"): writer._add_object(font)}
            )
        }
    )
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 10 50 Td (Materi PDF) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    pdf = BytesIO()
    writer.write(pdf)

    monkeypatch.delenv("CRYPTOGRAPHY_OPENSSL_NO_LEGACY", raising=False)
    assert extract_material_text("catatan.pdf", pdf.getvalue()) == "Materi PDF"
    assert os.environ["CRYPTOGRAPHY_OPENSSL_NO_LEGACY"] == "1"


def test_saves_material_using_generated_filename(tmp_path) -> None:
    material_id = save_uploaded_material(tmp_path, "catatan.txt", b"Materi")

    stored_file = tmp_path / f"{material_id}.txt"
    assert stored_file.read_bytes() == b"Materi"
    assert len(material_id) == 32


def test_reads_multipart_upload_and_strips_client_path() -> None:
    boundary = "----InBlockBoundary"
    body = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="material"; filename="../catatan.txt"\r\n'
        "Content-Type: text/plain\r\n\r\n"
        "Materi belajar\r\n"
        f"--{boundary}--\r\n"
    ).encode("utf-8")
    handler = SimpleNamespace(
        headers=Message(),
        rfile=BytesIO(body),
    )
    handler.headers["Content-Length"] = str(len(body))
    handler.headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"

    assert InBlockHandler._read_material_upload(handler) == (
        "catatan.txt",
        b"Materi belajar",
    )
