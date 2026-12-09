"""AI use-case orchestration and provider selection."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .settings import AISettingsStore
from .guardrails.limits import MAX_ASSISTANT_REQUESTS_PER_SESSION

if TYPE_CHECKING:
    from .client.provider import OpenAICompatibleClient
    from .schemas import (
        AnswerFeedback,
        ConceptAnswer,
        ConversationTurn,
        PracticeSet,
        QuizQuestion,
        SessionTakeaways,
        Summary,
    )


class AIService:
    def __init__(self, settings: AISettingsStore) -> None:
        self._settings = settings
        self._session_requests = 0

    def client(self) -> OpenAICompatibleClient:
        endpoint, model, api_key = self._settings.credentials()
        if not endpoint or not model:
            raise RuntimeError("Atur endpoint dan model AI terlebih dahulu.")
        from .client.provider import OpenAICompatibleClient

        return OpenAICompatibleClient(endpoint, model, api_key)

    def public_settings(self) -> dict[str, object]:
        return self._settings.public_settings()

    def save_settings(
        self,
        endpoint: str,
        model: str,
        api_key: str = "",
        clear_api_key: bool = False,
        provider: str | None = None,
    ) -> dict[str, object]:
        return self._settings.save(
            endpoint, model, api_key, clear_api_key, provider
        )

    def test_connection(self) -> str:
        return self.client().text(
            system="Return the requested JSON object only.",
            user='Return {"connection":"ok"} as JSON.',
            model_tier="fast",
            max_tokens=50,
        )

    def begin_session(self) -> None:
        self._session_requests = 0

    def _record_request(self) -> None:
        if self._session_requests >= MAX_ASSISTANT_REQUESTS_PER_SESSION:
            raise RuntimeError("Batas permintaan AI untuk sesi ini sudah tercapai.")
        self._session_requests += 1

    def create_quiz(self, material: str) -> list[dict[str, object]]:
        self._record_request()
        from .pipelines.quiz_bank import generate_ai_quiz

        return generate_ai_quiz(self.client(), material)

    def summarize(self, material: str) -> Summary:
        self._record_request()
        from .pipelines.summarize import summarize_material

        return summarize_material(self.client(), material)

    def explain(
        self,
        material: str,
        question: str,
        *,
        material_id: str = "material",
        history: list[ConversationTurn] | None = None,
    ) -> ConceptAnswer:
        self._record_request()
        from .pipelines.explain import explain_concept

        return explain_concept(
            self.client(),
            material,
            question,
            material_id=material_id,
            history=history,
        )

    def create_practice(
        self,
        material: str,
        *,
        quiz_bank: list[QuizQuestion] | None = None,
    ) -> PracticeSet:
        self._record_request()
        from .pipelines.practice import generate_practice_questions

        return generate_practice_questions(
            self.client(), material, quiz_bank=quiz_bank
        )

    def explain_answer(
        self, material: str, question: QuizQuestion, user_answer: str
    ) -> AnswerFeedback:
        self._record_request()
        from .pipelines.feedback import explain_incorrect_answer

        return explain_incorrect_answer(
            self.client(), material, question, user_answer
        )

    def takeaways(
        self,
        material: str,
        weak_concepts: list[str],
        *,
        study_target: str = "",
    ) -> SessionTakeaways:
        self._record_request()
        from .pipelines.takeaways import create_session_takeaways

        return create_session_takeaways(
            self.client(),
            material,
            weak_concepts,
            study_target=study_target,
        )
