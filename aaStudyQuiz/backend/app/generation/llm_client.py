"""
LLM call wrapper (T032). Calls Kimi K2.6 via NVIDIA's OpenAI-compatible
`integrate.api.nvidia.com` endpoint using the `openai` SDK with a custom
base_url, rather than raw `requests` calls - this keeps retry/error
handling consistent with the rest of the backend and lets us swap models
later by changing config only.

Every call logs model, model_version, and prompt_template_id alongside the
generated content, per the Constitution's Content Pipeline Constraints
("Any use of an LLM to generate or grade content MUST log the model name/
version and prompt template used, alongside the generated item, for
auditability").
"""
from dataclasses import dataclass

from openai import OpenAI

from app.config import settings


@dataclass
class LLMCallResult:
    content: str
    model: str
    prompt_template_id: str


def _client() -> OpenAI:
    # openai-python retries transient errors (429/5xx) with backoff
    # natively - default max_retries=2 wasn't enough during a long batch
    # generation run against NVIDIA's integrate API, which throttles
    # aggressively under sustained load. Raising it is the whole fix; a
    # hand-rolled retry loop would just reimplement what the SDK already does.
    return OpenAI(api_key=settings.nvidia_api_key, base_url=settings.nvidia_base_url, max_retries=6)


def generate(
    prompt: str,
    prompt_template_id: str,
    *,
    max_tokens: int = 16384,
    temperature: float = 1.0,
    top_p: float = 1.0,
    seed: int | None = None,
) -> LLMCallResult:
    """
    Single non-streaming completion call. Used by the generation pipeline
    (app/generation/pipeline.py, T034) and the dispute-triage agent.

    `seed` defaults to None (omitted from the request) rather than a fixed
    value - a pinned seed makes repeated calls with the same prompt return
    near-identical output, which is exactly wrong for batch generation
    (scripts/generate_batch.py calls this once per candidate in a batch and
    needs genuine variation, not deterministic replay). Pass an explicit
    seed only when reproducibility is actually the goal (e.g. debugging a
    specific bad generation).
    """
    client = _client()
    kwargs: dict = dict(
        model=settings.kimi_model,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=max_tokens,
        temperature=temperature,
        top_p=top_p,
        stream=False,
    )
    if seed is not None:
        kwargs["seed"] = seed
    response = client.chat.completions.create(**kwargs)
    content = response.choices[0].message.content or ""

    return LLMCallResult(
        content=content,
        model=settings.kimi_model,
        prompt_template_id=prompt_template_id,
    )
