"""Strict, source-grounded review independent of the generator and fixer."""

from typing import Literal

from anthropic import Anthropic
from pydantic import BaseModel, ConfigDict, Field

from app.config import settings
from app.evaluation.fixer import FIX_MODEL
from app.evaluation.prompt_templates import render_judge_prompt


class JudgeResult(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    is_administrative: bool
    has_incorrect_answer: bool
    too_easy: bool
    poorly_written: bool
    quality_score: int = Field(ge=1, le=5)
    reasoning: str
    source_support: Literal["supported", "contradicted", "insufficient"]
    evidence: str

    def passes(self, passage: str) -> bool:
        return (
            self.source_support == "supported"
            and bool(self.evidence.strip())
            and self.evidence in passage
            and bool(self.reasoning.strip())
            and self.quality_score >= 3
            and not any(
                (
                    self.is_administrative,
                    self.has_incorrect_answer,
                    self.too_easy,
                    self.poorly_written,
                )
            )
        )


def reviewer_model(metadata: dict) -> str:
    model = settings.review_model.strip()
    writers = (
        FIX_MODEL,
        settings.kimi_model,
        metadata.get("model"),
        metadata.get("fixed_by_model"),
    )
    if not model or model.casefold() in {str(m).casefold() for m in writers}:
        raise ValueError("Set REVIEW_MODEL to a distinct reviewer before applying the audit")
    return model


def judge_question(question, passage: str, model: str) -> JudgeResult:
    prompt = render_judge_prompt(
        question.stem, question.options, question.explanation, question.citation["locator"], passage
    )
    client = Anthropic(api_key=settings.anthropic_api_key, timeout=60, max_retries=2)
    schema = JudgeResult.model_json_schema()
    # Enforce numeric bounds locally since the structured outputs API only accepts a subset of JSON Schema.
    schema["properties"]["quality_score"] = {"type": "integer"}
    response = client.messages.create(
        model=model,
        max_tokens=3072,
        messages=[{"role": "user", "content": prompt}],
        output_config={"format": {"type": "json_schema", "schema": schema}},
    )
    blocks = [block.text for block in response.content if block.type == "text"]
    if response.stop_reason != "end_turn" or len(blocks) != 1:
        raise ValueError("Incomplete review")
    return JudgeResult.model_validate_json(blocks[0])
