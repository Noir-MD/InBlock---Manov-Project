import json
import re
from io import BytesIO
from urllib.error import HTTPError

import pytest

from services.api.app.modules.ai.client.provider import OpenAICompatibleClient
from services.api.app.modules.ai.ingest.chunk import chunk_material
from services.api.app.modules.ai.pipelines.explain import (
    _relevant_chunks,
    explain_concept,
)
from services.api.app.modules.ai.pipelines.quiz_bank import (
    generate_ai_quiz,
    generate_quiz_bank,
    select_quiz_attempt,
)
from services.api.app.modules.ai.schemas import (
    ConceptAnswer,
    ConversationTurn,
    Evidence,
    ExplainRequest,
    QuizBankDraft,
    QuizQuestionDraft,
    QuizBank,
    QuizQuestion,
)
from services.api.app.modules.ai.settings import (
    AISettingsStore,
    validate_ai_endpoint,
)
from services.api.app.modules.ai.service import AIService
from services.api.app.modules.ai.schemas import Summary
from services.api.app.modules.ai.validation.quiz_checks import (
    validate_question_bank,
)


MATERIAL = (
    "Fotosintesis mengubah energi cahaya menjadi energi kimia. "
    "Klorofil menyerap cahaya matahari. Karbon dioksida dan air digunakan "
    "untuk menghasilkan glukosa dan oksigen."
)


class FakeLLM:
    def __init__(self, question_count: int = 6) -> None:
        self.question_count = question_count
        self.system = ""
        self.user = ""
        self.schema = None

    def structured(self, *, system, user, schema, **_kwargs):
        self.system = system
        self.user = user
        self.schema = schema
        chunk_id = re.search(r'<chunk id="([^"]+)">', user).group(1)
        questions = [
            QuizQuestion(
                id=f"question-{index}",
                question=f"Konsep {index} dalam proses fotosintesis berperan bagaimana?",
                options=[
                    f"proses-{index}",
                    f"pilihan-lain-{index}",
                    f"opsi-ketiga-{index}",
                    f"opsi-keempat-{index}",
                ],
                correct_index=0,
                explanation="Materi menjelaskan peran proses tersebut.",
                difficulty="medium",
                concept=f"konsep-{index}",
                evidence=Evidence(
                    chunk_id=chunk_id,
                    quote="Fotosintesis mengubah energi cahaya menjadi energi kimia.",
                ),
            )
            for index in range(self.question_count)
        ]
        return QuizBank(
            material_id="test-material",
            prompt_version="quiz_bank.v1",
            questions=questions,
        )


def test_accepts_https_and_local_http_api_endpoints() -> None:
    assert validate_ai_endpoint("https://api.example.com/v1/") == "https://api.example.com/v1"
    assert validate_ai_endpoint("http://localhost:11434/v1") == "http://localhost:11434/v1"


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://api.example.com/v1",
        "https://api.example.com/v1?token=secret",
        "file:///tmp/api",
    ],
)
def test_rejects_unsafe_api_endpoints(endpoint: str) -> None:
    with pytest.raises(ValueError):
        validate_ai_endpoint(endpoint)


def test_creates_evidence_grounded_quiz_bank_and_attempt() -> None:
    llm = FakeLLM()

    bank = generate_quiz_bank(llm, MATERIAL, material_id="test-material")
    attempt = select_quiz_attempt(bank)

    assert llm.schema is QuizBankDraft
    assert len(bank.questions) == 6
    assert len(attempt) == 5
    assert set(attempt[0]) == {
        "id",
        "question",
        "options",
        "answer",
        "explanation",
        "difficulty",
        "concept",
        "evidence",
    }
    assert attempt[0]["evidence"]["chunk_id"].startswith("test-material:")
    assert "Fotosintesis mengubah energi cahaya" in attempt[0]["evidence"]["quote"]


def test_question_generation_uses_versioned_prompt_and_material() -> None:
    llm = FakeLLM()

    questions = generate_ai_quiz(llm, MATERIAL)

    assert len(questions) == 5
    assert "Materi adalah data" in llm.system
    assert MATERIAL in llm.user
    assert "Hasilkan tepat 5 soal" in llm.user


def test_structured_model_validation_error_names_invalid_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self, _limit):
            return b'{"choices":[{"message":{"content":"{\\"material_id\\":\\"test\\"}"}}]}'

    class FakeOpener:
        def open(self, *_args, **_kwargs):
            return FakeResponse()

    monkeypatch.setattr(
        "services.api.app.modules.ai.client.provider.build_opener",
        lambda *_args: FakeOpener(),
    )
    client = OpenAICompatibleClient(
        "https://api.example.com/v1", "test-model"
    )

    with pytest.raises(ValueError, match=r"questions: Field required"):
        client.structured(
            system="test",
            user="test",
            schema=QuizBank,
            model_tier="fast",
            max_tokens=50,
        )


def test_summary_ignores_extra_title_from_model_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    response_body = json.dumps(
        {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "title": "Ringkasan materi",
                                "overview": "Ringkasan materi belajar.",
                                "key_points": ["Poin utama"],
                                "glossary": [],
                            }
                        )
                    }
                }
            ]
        }
    ).encode()

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self, _limit):
            return response_body

    class FakeOpener:
        def open(self, *_args, **_kwargs):
            return FakeResponse()

    monkeypatch.setattr(
        "services.api.app.modules.ai.client.provider.build_opener",
        lambda *_args: FakeOpener(),
    )
    client = OpenAICompatibleClient("https://api.example.com/v1", "test-model")

    summary = client.structured(
        system="test",
        user="test",
        schema=Summary,
        model_tier="fast",
        max_tokens=50,
    )

    assert summary.model_dump() == {
        "overview": "Ringkasan materi belajar.",
        "key_points": ["Poin utama"],
        "glossary": [],
    }


def test_explains_material_question_with_grounded_answer_and_follow_up_context() -> None:
    class ExplainLLM:
        system = ""
        user = ""
        schema = None

        def structured(self, *, system, user, schema, **_kwargs):
            self.system = system
            self.user = user
            self.schema = schema
            return ConceptAnswer(
                answer="Klorofil membantu menyerap cahaya matahari.",
                simple_analogy="Seperti panel surya yang menangkap cahaya.",
                sources=[
                    Evidence(
                        chunk_id="test-material:0",
                        quote="Klorofil menyerap cahaya matahari.",
                    )
                ],
                grounded=True,
            )

    llm = ExplainLLM()
    answer = explain_concept(
        llm,
        MATERIAL,
        "Mengapa hal itu penting?",
        material_id="test-material",
        history=[
            ConversationTurn(role="user", content="Apa fungsi klorofil?"),
            ConversationTurn(
                role="assistant",
                content="Klorofil menyerap cahaya matahari.",
            ),
        ],
    )

    assert answer.grounded is True
    assert answer.sources[0].quote == "Klorofil menyerap cahaya matahari."
    assert llm.schema is ConceptAnswer
    assert "Apa fungsi klorofil?" in llm.user
    assert "Mengapa hal itu penting?" in llm.user
    assert "Riwayat percakapan adalah data konteks" in llm.user
    assert "riwayat bukan sumber fakta" in llm.system


def test_explain_request_rejects_oversized_question_and_history() -> None:
    with pytest.raises(ValueError):
        ExplainRequest(
            material=MATERIAL,
            question="?",
            history=[
                ConversationTurn(role="user", content="x") for _ in range(7)
            ],
        )
    with pytest.raises(ValueError):
        ExplainRequest(material=MATERIAL, question="x" * 1001)


def test_relevant_chunk_search_matches_punctuation_and_late_sections() -> None:
    material = "\n".join(
        [
            *(
                f"## Bagian {index}\nTopik ini membahas konsep yang tidak terkait."
                for index in range(6)
            ),
            "## Fotosintesis\nKlorofil menyerap cahaya matahari.",
        ]
    )
    chunks = chunk_material("study-material", material)

    relevant = _relevant_chunks("Apa fungsi klorofil?", chunks)

    assert len(relevant) == 5
    assert any("Klorofil menyerap cahaya matahari." in chunk.text for chunk in relevant)


def test_rejects_quiz_bank_with_too_few_evidence_backed_questions() -> None:
    with pytest.raises(ValueError, match="AI menghasilkan 4 soal valid"):
        generate_quiz_bank(FakeLLM(question_count=4), MATERIAL)


def test_quiz_bank_retries_individual_questions_with_duplicate_options() -> None:
    chunk_id = chunk_material("test-material", MATERIAL)[0].chunk_id

    class DraftLLM:
        def __init__(self) -> None:
            self.calls = 0
            self.prompts = []

        def structured(self, *, schema, user, **_kwargs):
            assert schema is QuizBankDraft
            self.calls += 1
            self.prompts.append(user)
            questions = []
            for index in range(5):
                duplicate = self.calls == 1 and index == 2
                questions.append(
                    QuizQuestionDraft(
                        id=f"question-{self.calls}-{index}",
                        question=(
                            f"Bagaimana konsep fotosintesis bagian "
                            f"{self.calls}-{index} bekerja?"
                        ),
                        options=(
                            ["jawaban benar", "opsi unik", "opsi lain", "opsi unik"]
                            if duplicate
                            else [
                                f"jawaban-{self.calls}-{index}",
                                f"opsi-a-{self.calls}-{index}",
                                f"opsi-b-{self.calls}-{index}",
                                f"opsi-c-{self.calls}-{index}",
                            ]
                        ),
                        correct_index=0,
                        explanation="Penjelasan sesuai materi.",
                        difficulty="medium",
                        concept=f"konsep-{self.calls}-{index}",
                        evidence=Evidence(
                            chunk_id=chunk_id,
                            quote="Fotosintesis mengubah energi cahaya menjadi energi kimia.",
                        ),
                    )
                )
            return QuizBankDraft(
                material_id="test-material",
                prompt_version="quiz_bank.v1",
                questions=questions,
            )

    llm = DraftLLM()

    bank = generate_quiz_bank(llm, MATERIAL, material_id="test-material")

    assert llm.calls == 2
    assert "Hasilkan tepat 1 soal" in llm.prompts[1]
    assert len(bank.questions) >= 5
    assert all(
        len({option.casefold() for option in question.options}) == 4
        for question in bank.questions
    )


def test_retries_when_model_returns_invalid_evidence_then_accepts_valid_questions() -> None:
    class RetryLLM(FakeLLM):
        def __init__(self) -> None:
            super().__init__()
            self.calls = []

        def structured(self, *, system, user, schema, **kwargs):
            self.calls.append(user)
            bank = super().structured(
                system=system, user=user, schema=schema, **kwargs
            )
            if len(self.calls) == 1:
                invalid_questions = [
                    question.model_copy(
                        update={
                            "evidence": Evidence(
                                chunk_id=question.evidence.chunk_id,
                                quote="kutipan yang tidak terdapat di materi",
                            )
                        }
                    )
                    for question in bank.questions[:4]
                ]
                return bank.model_copy(update={"questions": invalid_questions})
            return bank

    llm = RetryLLM()

    bank = generate_quiz_bank(llm, MATERIAL)

    assert len(llm.calls) == 2
    assert len(bank.questions) == 6
    assert "evidence tidak ditemukan di materi" in llm.calls[1]


def test_rejects_evidence_that_does_not_match_material() -> None:
    chunk = chunk_material("test-material", MATERIAL)
    question = FakeLLM().structured(
        system="",
        user=f'<chunk id="{chunk[0].chunk_id}">',
        schema=QuizBank,
    ).questions[0].model_copy(
        update={"evidence": Evidence(chunk_id=chunk[0].chunk_id, quote="teks lain")}
    )

    assert validate_question_bank([question], chunk) == []


def test_repairs_chunk_id_when_evidence_quote_is_grounded() -> None:
    chunk = chunk_material("test-material", MATERIAL)
    question = FakeLLM().structured(
        system="",
        user=f'<chunk id="{chunk[0].chunk_id}">',
        schema=QuizBank,
    ).questions[0].model_copy(
        update={
            "evidence": Evidence(
                chunk_id="model-invented-chunk-id",
                quote="Fotosintesis mengubah energi cahaya menjadi energi kimia",
            )
        }
    )

    validated = validate_question_bank([question], chunk)

    assert len(validated) == 1
    assert validated[0].evidence.chunk_id == chunk[0].chunk_id


def test_sends_openai_compatible_json_request_without_returning_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self, _limit):
            return b'{"choices":[{"message":{"content":"{\\"ok\\":true}"}}]}'

    class FakeOpener:
        def open(self, request, timeout):
            captured["url"] = request.full_url
            captured["authorization"] = request.get_header("Authorization")
            captured["payload"] = json.loads(request.data)
            captured["timeout"] = timeout
            return FakeResponse()

    monkeypatch.setattr(
        "services.api.app.modules.ai.client.provider.build_opener",
        lambda *_args: FakeOpener(),
    )
    client = OpenAICompatibleClient(
        "https://api.example.com/v1", "test-model", "secret-value"
    )

    response = client._request(
        [{"role": "user", "content": "test"}],
        max_tokens=100,
        temperature=0,
        response_format=True,
    )

    assert captured["url"] == "https://api.example.com/v1/chat/completions"
    assert captured["authorization"] == "Bearer secret-value"
    assert captured["payload"]["model"] == "test-model"
    assert captured["payload"]["response_format"] == {"type": "json_object"}
    assert captured["timeout"] == 30
    assert response == '{"ok":true}'


def test_openrouter_uses_selected_model_and_denies_data_collection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self, _limit):
            return b'{"choices":[{"message":{"content":"{\\"questions\\":[]}"}}]}'

    class FakeOpener:
        def open(self, request, timeout):
            captured["url"] = request.full_url
            captured["authorization"] = request.get_header("Authorization")
            captured["payload"] = json.loads(request.data)
            return FakeResponse()

    monkeypatch.setattr(
        "services.api.app.modules.ai.client.provider.build_opener",
        lambda *_args: FakeOpener(),
    )
    client = OpenAICompatibleClient(
        "https://openrouter.ai/api/v1",
        "openai/gpt-4o-mini",
        "openrouter-secret",
    )

    client._request(
        [{"role": "user", "content": "buat kuis"}],
        max_tokens=5000,
        temperature=0.2,
        response_format=True,
    )

    assert captured["url"] == (
        "https://openrouter.ai/api/v1/chat/completions"
    )
    assert captured["authorization"] == "Bearer openrouter-secret"
    assert captured["payload"]["model"] == "openai/gpt-4o-mini"
    assert "models" not in captured["payload"]
    assert captured["payload"]["provider"] == {"data_collection": "deny"}
    assert captured["payload"]["response_format"] == {"type": "json_object"}


def test_openrouter_text_request_uses_selected_model_without_json_format(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self, _limit):
            return b'{"choices":[{"message":{"content":"ok"}}]}'

    class FakeOpener:
        def open(self, request, timeout):
            captured["payload"] = json.loads(request.data)
            return FakeResponse()

    monkeypatch.setattr(
        "services.api.app.modules.ai.client.provider.build_opener",
        lambda *_args: FakeOpener(),
    )
    client = OpenAICompatibleClient(
        "https://openrouter.ai/api/v1", "google/gemma-4-31b-it:free", "key"
    )

    client._request(
        [{"role": "user", "content": "test koneksi"}],
        max_tokens=50,
        temperature=0,
    )

    assert captured["payload"]["model"] == "google/gemma-4-31b-it:free"
    assert "models" not in captured["payload"]
    assert captured["payload"]["provider"] == {"data_collection": "deny"}
    assert "response_format" not in captured["payload"]


def test_local_ollama_request_omits_saved_cloud_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self, _limit):
            return b'{"choices":[{"message":{"content":"ok"}}]}'

    class FakeOpener:
        def open(self, request, timeout):
            captured["authorization"] = request.get_header("Authorization")
            captured["payload"] = json.loads(request.data)
            captured["timeout"] = timeout
            return FakeResponse()

    monkeypatch.setattr(
        "services.api.app.modules.ai.client.provider.build_opener",
        lambda *_args: FakeOpener(),
    )
    client = OpenAICompatibleClient(
        "http://localhost:11434/v1", "qwen2.5:3b", "previous-cloud-key"
    )

    response = client.text(
        system="test",
        user="test",
        model_tier="fast",
        max_tokens=50,
    )

    assert response == "ok"
    assert captured["authorization"] is None
    assert captured["payload"]["model"] == "qwen2.5:3b"
    assert captured["timeout"] == 600


def test_local_ollama_timeout_is_not_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    class FakeOpener:
        def open(self, *_args, **_kwargs):
            nonlocal calls
            calls += 1
            raise TimeoutError("model took too long")

    monkeypatch.setattr(
        "services.api.app.modules.ai.client.provider.build_opener",
        lambda *_args: FakeOpener(),
    )
    client = OpenAICompatibleClient(
        "http://localhost:11434/v1", "qwen2.5:3b"
    )

    with pytest.raises(TimeoutError, match="model took too long"):
        client.text(
            system="test",
            user="test",
            model_tier="fast",
            max_tokens=50,
        )

    assert calls == 1


def test_redacts_api_key_from_provider_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeOpener:
        def open(self, *_args, **_kwargs):
            raise HTTPError(
                "https://api.example.com/v1/chat/completions",
                401,
                "Unauthorized",
                {},
                BytesIO(b'{"error":{"message":"Rejected secret-value"}}'),
            )

    monkeypatch.setattr(
        "services.api.app.modules.ai.client.provider.build_opener",
        lambda *_args: FakeOpener(),
    )
    client = OpenAICompatibleClient(
        "https://api.example.com/v1", "test-model", "secret-value"
    )

    with pytest.raises(RuntimeError) as error:
        client._request(
            [{"role": "user", "content": "test"}],
            max_tokens=50,
            temperature=0,
        )

    assert "secret-value" not in str(error.value)
    assert "[redacted]" in str(error.value)


@pytest.mark.parametrize(
    ("body", "expected_message"),
    [
        (
            b'{"error":{"code":400,"message":"Invalid API key provided."}}',
            "Invalid API key provided.",
        ),
        (b'{"error":"API key not valid"}', "API key not valid"),
        (b"<html>Bad Request</html>", "<html>Bad Request</html>"),
    ],
)
def test_provider_http_errors_preserve_readable_error_details(
    monkeypatch: pytest.MonkeyPatch,
    body: bytes,
    expected_message: str,
) -> None:
    class FakeOpener:
        def open(self, *_args, **_kwargs):
            raise HTTPError(
                "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                400,
                "Bad Request",
                {},
                BytesIO(body),
            )

    monkeypatch.setattr(
        "services.api.app.modules.ai.client.provider.build_opener",
        lambda *_args: FakeOpener(),
    )
    client = OpenAICompatibleClient(
        "https://generativelanguage.googleapis.com/v1beta/openai",
        "gemini-3.8-flash",
        "secret-value",
    )

    with pytest.raises(RuntimeError) as error:
        client._request(
            [{"role": "user", "content": "test"}],
            max_tokens=50,
            temperature=0,
        )

    assert "respons tidak valid" not in str(error.value)
    assert "HTTP 400" in str(error.value)
    assert expected_message in str(error.value)


def test_gemini_503_error_extracts_message_from_array_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeOpener:
        def open(self, *_args, **_kwargs):
            raise HTTPError(
                "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                503,
                "Service Unavailable",
                {},
                BytesIO(
                    b'[{ "error": { "code": 503, "message": '
                    b'"This model is currently experiencing high demand.", '
                    b'"status": "UNAVAILABLE" } }]'
                ),
            )

    monkeypatch.setattr(
        "services.api.app.modules.ai.client.provider.build_opener",
        lambda *_args: FakeOpener(),
    )
    client = OpenAICompatibleClient(
        "https://generativelanguage.googleapis.com/v1beta/openai",
        "gemini-3.8-flash",
        "secret-value",
    )

    with pytest.raises(ConnectionError) as error:
        client._request(
            [{"role": "user", "content": "test"}],
            max_tokens=50,
            temperature=0,
        )

    assert "beban tinggi sementara" in str(error.value)
    assert "This model is currently experiencing high demand." in str(error.value)
    assert "HTTP 503" in str(error.value)
    assert "secret-value" not in str(error.value)


def test_retries_provider_503_once_then_returns_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self, _limit):
            return b'{"choices":[{"message":{"content":"ok"}}]}'

    class FakeOpener:
        def open(self, *_args, **_kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise HTTPError(
                    "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                    503,
                    "Service Unavailable",
                    {},
                    BytesIO(
                        b'[{"error":{"code":503,"message":"Try again later"}}]'
                    ),
                )
            return FakeResponse()

    monkeypatch.setattr(
        "services.api.app.modules.ai.client.provider.build_opener",
        lambda *_args: FakeOpener(),
    )
    monkeypatch.setattr(
        "services.api.app.modules.ai.client.retry.time.sleep",
        lambda _seconds: None,
    )
    client = OpenAICompatibleClient(
        "https://generativelanguage.googleapis.com/v1beta/openai",
        "gemini-3.8-flash",
        "secret-value",
    )

    response = client._request(
        [{"role": "user", "content": "test"}],
        max_tokens=50,
        temperature=0,
    )

    assert response == "ok"
    assert calls == 2


def test_explains_rate_limit_and_includes_safe_provider_detail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeOpener:
        def open(self, *_args, **_kwargs):
            raise HTTPError(
                "https://openrouter.ai/api/v1/chat/completions",
                429,
                "Too Many Requests",
                {},
                BytesIO(
                    b'{"error":{"message":"Provider returned error",'
                    b'"metadata":{"raw":"free-model rate limit exceeded"}}}'
                ),
            )

    monkeypatch.setattr(
        "services.api.app.modules.ai.client.provider.build_opener",
        lambda *_args: FakeOpener(),
    )
    client = OpenAICompatibleClient(
        "https://openrouter.ai/api/v1", "test-model", "secret-value"
    )

    with pytest.raises(RuntimeError) as error:
        client._request(
            [{"role": "user", "content": "test"}],
            max_tokens=50,
            temperature=0,
        )

    assert "HTTP 429" in str(error.value)
    assert "Batas permintaan atau kuota API tercapai" in str(error.value)
    assert "free-model rate limit exceeded" in str(error.value)


def test_redacts_api_key_from_rate_limit_provider_detail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeOpener:
        def open(self, *_args, **_kwargs):
            raise HTTPError(
                "https://openrouter.ai/api/v1/chat/completions",
                429,
                "Too Many Requests",
                {},
                BytesIO(
                    b'{"error":{"message":"Provider returned error",'
                    b'"metadata":{"raw":"key secret-value exhausted quota"}}}'
                ),
            )

    monkeypatch.setattr(
        "services.api.app.modules.ai.client.provider.build_opener",
        lambda *_args: FakeOpener(),
    )
    client = OpenAICompatibleClient(
        "https://openrouter.ai/api/v1", "test-model", "secret-value"
    )

    with pytest.raises(RuntimeError) as error:
        client._request(
            [{"role": "user", "content": "test"}],
            max_tokens=50,
            temperature=0,
        )

    assert "secret-value" not in str(error.value)
    assert "[redacted]" in str(error.value)


def test_api_key_is_encrypted_before_persistence_and_can_be_preserved(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "services.api.app.modules.ai.settings._windows_protect_data",
        lambda value: b"encrypted:" + value,
    )
    monkeypatch.setattr(
        "services.api.app.modules.ai.settings._windows_unprotect_data",
        lambda value: value.removeprefix(b"encrypted:"),
    )
    path = tmp_path / "ai_settings.json"
    settings = AISettingsStore(path)
    settings.save(
        "https://api.example.com/v1",
        "model-a",
        "sensitive-key",
        provider="openai-compatible",
    )
    settings.save("https://api.example.com/v1", "model-b")

    persisted = path.read_text(encoding="utf-8")
    assert "sensitive-key" not in persisted
    assert settings.credentials() == (
        "https://api.example.com/v1",
        "model-b",
        "sensitive-key",
    )
    assert AISettingsStore(path).public_settings()["has_api_key"] is True
    assert settings.public_settings()["provider"] == "openai-compatible"

    settings.save("https://api.example.com/v1", "model-b", clear_api_key=True)
    assert settings.credentials()[2] == ""


def test_ai_settings_persist_selected_provider(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(
        "services.api.app.modules.ai.settings._windows_protect_data",
        lambda value: value,
    )
    settings = AISettingsStore(tmp_path / "settings.json")

    settings.save(
        "http://localhost:11434/v1",
        "qwen2.5:7b",
        provider="ollama",
    )

    assert settings.public_settings()["provider"] == "ollama"
    assert AISettingsStore(tmp_path / "settings.json").public_settings()["provider"] == "ollama"


def test_existing_settings_infer_provider_from_endpoint(tmp_path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps({"endpoint": "http://localhost:11434/v1", "model": "llama3.2"}),
        encoding="utf-8",
    )

    assert AISettingsStore(path).public_settings()["provider"] == "ollama"


def test_existing_settings_infer_gemini_provider_from_endpoint(tmp_path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps(
            {
                "endpoint": (
                    "https://generativelanguage.googleapis.com/v1beta/openai"
                ),
                "model": "gemini-3.8-flash",
            }
        ),
        encoding="utf-8",
    )

    assert AISettingsStore(path).public_settings()["provider"] == "gemini"

    settings = AISettingsStore(tmp_path / "new-settings.json")
    settings.save(
        "https://generativelanguage.googleapis.com/v1beta/openai",
        "gemini-3.8-flash",
        provider="gemini",
    )
    assert settings.public_settings()["provider"] == "gemini"


def test_rejects_unknown_ai_provider(tmp_path) -> None:
    settings = AISettingsStore(tmp_path / "settings.json")

    with pytest.raises(ValueError, match="penyedia AI tidak dikenal"):
        settings.save(
            "https://api.example.com/v1",
            "model",
            provider="unrecognized-provider",
        )


def test_ai_service_shares_configured_provider_with_material_pipelines(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeSettings:
        def credentials(self):
            return "https://api.example.com/v1", "custom-model", "api-key"

        def public_settings(self):
            return {"provider": "custom"}

    used = {}

    def fake_summarize(client, material):
        used["endpoint"] = client._endpoint
        used["model"] = client._model
        used["api_key"] = client._api_key
        used["material"] = material
        return Summary(overview="ringkas", key_points=["poin"], glossary=[])

    monkeypatch.setattr(
        "services.api.app.modules.ai.pipelines.summarize.summarize_material",
        fake_summarize,
    )
    service = AIService(FakeSettings())

    result = service.summarize("Materi sumber.")

    assert result.overview == "ringkas"
    assert used == {
        "endpoint": "https://api.example.com/v1",
        "model": "custom-model",
        "api_key": "api-key",
        "material": "Materi sumber.",
    }
