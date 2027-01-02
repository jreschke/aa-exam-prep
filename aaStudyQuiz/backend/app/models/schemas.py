from pydantic import BaseModel, Field, field_validator


class QuestionOption(BaseModel):
    id: str
    text: str
    is_correct: bool


class Citation(BaseModel):
    source_resource_id: str
    locator: str
    primekg_node_ids: list[str] = Field(default_factory=list)


class GenerationMetadata(BaseModel):
    model: str
    model_version: str
    prompt_template_id: str
    embedding_model: str


class QuestionCandidate(BaseModel):
    """A generated item before it is persisted - what the validator (T033) checks."""

    stem: str
    options: list[QuestionOption]
    explanation: str
    citation: Citation
    taxonomy_category_id: str
    generation_metadata: GenerationMetadata
    is_all_none_of_above: bool = False

    @field_validator("options")
    @classmethod
    def exactly_one_correct(cls, options: list[QuestionOption]) -> list[QuestionOption]:
        correct = [o for o in options if o.is_correct]
        if len(correct) != 1:
            raise ValueError(f"Question must have exactly one correct option, got {len(correct)}")
        return options


class DisputeCreate(BaseModel):
    """Request body for POST /disputes - FR-004 requires both fields, non-empty."""

    question_id: str
    attempt_id: str | None = None
    claimed_error: str = Field(min_length=1, max_length=5000)
    user_source: str = Field(min_length=1, max_length=5000)

    @field_validator("claimed_error", "user_source")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank/whitespace-only")
        return value


class RatingCreate(BaseModel):
    """Request body for POST /questions/{id}/ratings - all flags optional/independent."""

    is_administrative: bool = False
    has_incorrect_answer: bool = False
    too_easy: bool = False
    poorly_written: bool = False
