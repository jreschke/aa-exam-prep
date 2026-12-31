"""
LLM-judge scoring via Claude Sonnet 5 (the official Anthropic SDK, not the
OpenAI-SDK/NVIDIA-endpoint pattern generation/llm_client.py uses) -
deliberately a different model/vendor from whatever generates questions,
so the judge isn't rating its own output.
"""
import json
from dataclasses import dataclass

from anthropic import Anthropic

from app.config import settings
from app.evaluation.prompt_templates import MCQ_JUDGE_TEMPLATE_ID, render_judge_prompt

JUDGE_MODEL = "claude-sonnet-5"


@dataclass
class JudgeResult:
    is_administrative: bool
    has_incorrect_answer: bool
    too_easy: bool
    poorly_written: bool
    quality_score: int
    reasoning: str
    model: str
    prompt_template_id: str


_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "is_administrative": {"type": "boolean"},
        "has_incorrect_answer": {"type": "boolean"},
        "too_easy": {"type": "boolean"},
        "poorly_written": {"type": "boolean"},
        "quality_score": {"type": "integer"},
        "reasoning": {"type": "string"},
    },
    "required": ["is_administrative", "has_incorrect_answer", "too_easy", "poorly_written", "quality_score", "reasoning"],
    "additionalProperties": False,
}


def judge_question(stem: str, options: list[dict], explanation: str, citation_locator: str) -> JudgeResult:
    client = Anthropic(api_key=settings.anthropic_api_key)
    prompt = render_judge_prompt(stem, options, explanation, citation_locator)

    # output_config.format guarantees valid, schema-conforming JSON - a plain
    # "respond with ONLY JSON" prompt instruction isn't enough on its own,
    # confirmed empirically: Claude Sonnet 5 wrapped its first real response
    # in a ```json fence despite that instruction.
    response = client.messages.create(
        model=JUDGE_MODEL,
        # See fixer.py's comment on the same pattern - Sonnet 5 burns a
        # chunk of max_tokens on unrequested extended thinking before
        # writing the JSON, truncating it if the budget's too tight.
        max_tokens=3072,
        messages=[{"role": "user", "content": prompt}],
        output_config={"format": {"type": "json_schema", "schema": _RESPONSE_SCHEMA}},
    )
    content = next((block.text for block in response.content if block.type == "text"), None)
    if content is None:
        raise ValueError(f"no text block in judge response (stop_reason={response.stop_reason})")
    parsed = json.loads(content)

    return JudgeResult(
        is_administrative=parsed["is_administrative"],
        has_incorrect_answer=parsed["has_incorrect_answer"],
        too_easy=parsed["too_easy"],
        poorly_written=parsed["poorly_written"],
        quality_score=parsed["quality_score"],
        reasoning=parsed["reasoning"],
        model=JUDGE_MODEL,
        prompt_template_id=MCQ_JUDGE_TEMPLATE_ID,
    )
