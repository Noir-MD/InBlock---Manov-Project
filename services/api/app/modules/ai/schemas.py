"""Validated request and response models for AI study workflows."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


Difficulty = Literal["easy", "medium", "hard"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(StrictModel):
    chunk_id: str = Field(min_length=1, max_length=100)
    quote: str = Field(min_length=1, max_length=300)


class QuizQuestion(StrictModel):
    id: str = Field(min_length=1, max_length=100)
    question: str = Field(min_length=10, max_length=400)
    options: list[str] = Field(min_length=4, max_length=4)
    correct_index: int = Field(ge=0, le=3)
    explanation: str = Field(min_length=1, max_length=500)
    difficulty: Difficulty
    concept: str = Field(min_length=1, max_length=120)
    evidence: Evidence

    @field_validator("options")
    @classmethod
    def options_unique(cls, options: list[str]) -> list[str]:
        if any(not option.strip() for option in options):
            raise ValueError("opsi tidak boleh kosong")
        if len({option.strip().casefold() for option in options}) != len(options):
            raise ValueError("opsi duplikat")
        return [option.strip() for option in options]


class QuizBank(StrictModel):
    material_id: str
    prompt_version: str
    questions: list[QuizQuestion] = Field(min_length=1, max_length=20)


class QuizQuestionDraft(StrictModel):
    id: str = Field(min_length=1, max_length=100)
    question: str = Field(min_length=10, max_length=400)
    options: list[str] = Field(min_length=4, max_length=4)
    correct_index: int = Field(ge=0, le=3)
    explanation: str = Field(min_length=1, max_length=500)
    difficulty: Difficulty
    concept: str = Field(min_length=1, max_length=120)
    evidence: Evidence


class QuizBankDraft(StrictModel):
    material_id: str
    prompt_version: str
    questions: list[QuizQuestionDraft] = Field(min_length=1, max_length=20)


class Summary(StrictModel):
    model_config = ConfigDict(extra="ignore")

    overview: str = Field(min_length=1, max_length=2000)
    key_points: list[str] = Field(min_length=1, max_length=10)
    glossary: list[dict[str, str]] = Field(max_length=30)


class SummaryRequest(StrictModel):
    material: str = Field(min_length=1, max_length=30_000)


class ConceptAnswer(StrictModel):
    answer: str = Field(min_length=1, max_length=2000)
    simple_analogy: str | None = None
    sources: list[Evidence] = Field(max_length=5)
    grounded: bool


class ConversationTurn(StrictModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class ExplainRequest(StrictModel):
    material: str = Field(min_length=1, max_length=30_000)
    question: str = Field(min_length=1, max_length=1000)
    history: list[ConversationTurn] = Field(default_factory=list, max_length=6)


class PracticeQuestion(QuizQuestion):
    pass


class PracticeSet(StrictModel):
    questions: list[PracticeQuestion] = Field(min_length=3, max_length=5)


class AnswerFeedback(StrictModel):
    question_id: str
    verdict: Literal["correct", "incorrect"]
    why_user_wrong: str | None = None
    correct_explanation: str
    review_hint: Evidence


class SessionTakeaways(StrictModel):
    key_takeaways: list[str] = Field(min_length=1, max_length=10)
    weak_concepts: list[str] = Field(max_length=20)
    suggested_next_step: str


class JudgePick(StrictModel):
    index: int = Field(ge=0, le=3)
