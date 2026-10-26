import json
import re
from io import BytesIO
from urllib.error import HTTPError

import pytest

from services.api.app.modules.ai.client.provider import OpenAICompatibleClient
from services.api.app.modules.ai.ingest.chunk import chunk_material
from services.api.app.modules.ai.pipelines.quiz_bank import (
    generate_ai_quiz,
    generate_quiz_bank,
    select_quiz_attempt,
)
from services.api.app.modules.ai.schemas import Evidence, QuizBank, QuizQuestion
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

    assert llm.schema is QuizBank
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


def test_rejects_quiz_bank_with_too_few_evidence_backed_questions() -> None:
    with pytest.raises(ValueError, match="AI menghasilkan 4 soal valid"):
        generate_quiz_bank(FakeLLM(question_count=4), MATERIAL)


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
    assert response == '{"ok":true}'


def test_openrouter_uses_gemma_free_fallbacks_and_denies_data_collection(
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
        "ignored-configured-model",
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
    assert captured["payload"]["models"] == [
        "google/gemma-4-31b-it:free",
        "google/gemma-4-26b-a4b-it:free",
    ]
    assert "model" not in captured["payload"]
    assert captured["payload"]["provider"] == {"data_collection": "deny"}
    assert captured["payload"]["response_format"] == {"type": "json_object"}


def test_openrouter_text_request_uses_models_without_json_response_format(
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
        "https://openrouter.ai/api/v1", "gemma-free", "key"
    )

    client._request(
        [{"role": "user", "content": "test koneksi"}],
        max_tokens=50,
        temperature=0,
    )

    assert captured["payload"]["models"] == [
        "google/gemma-4-31b-it:free",
        "google/gemma-4-26b-a4b-it:free",
    ]
    assert captured["payload"]["provider"] == {"data_collection": "deny"}
    assert "response_format" not in captured["payload"]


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
        "services.api.app.modules.ai.service.summarize_material", fake_summarize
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
