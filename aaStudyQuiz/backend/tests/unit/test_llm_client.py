"""
Unit test for app.generation.llm_client. Mocks the OpenAI-compatible client
entirely - no real call to NVIDIA's endpoint is made here or in CI.
"""
from unittest.mock import MagicMock, patch

from app.config import settings
from app.generation.llm_client import generate


def _fake_openai_response(text: str):
    message = MagicMock()
    message.content = text
    choice = MagicMock()
    choice.message = message
    response = MagicMock()
    response.choices = [choice]
    return response


@patch("app.generation.llm_client.OpenAI")
def test_generate_returns_content_and_logs_model_and_template(mock_openai_cls):
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = _fake_openai_response(
        "Generated question stem..."
    )
    mock_openai_cls.return_value = mock_client

    result = generate(prompt="Write an MCQ about airway management", prompt_template_id="tpl-mcq-v1")

    assert result.content == "Generated question stem..."
    assert result.prompt_template_id == "tpl-mcq-v1"
    # Whatever KIMI_MODEL is configured to, not a hardcoded string - this
    # test should pass regardless of which model .env points at.
    assert result.model == settings.kimi_model

    # Confirm it called the chat completions endpoint with the configured model
    _, kwargs = mock_client.chat.completions.create.call_args
    assert kwargs["model"] == settings.kimi_model
    assert kwargs["stream"] is False
    assert "seed" not in kwargs  # seed omitted by default (see llm_client.generate's docstring)


@patch("app.generation.llm_client.OpenAI")
def test_generate_uses_nvidia_base_url(mock_openai_cls):
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = _fake_openai_response("x")
    mock_openai_cls.return_value = mock_client

    generate(prompt="test", prompt_template_id="tpl-1")

    # Whatever NVIDIA_BASE_URL is configured to, not a hardcoded string -
    # same rationale as the kimi_model assertion above.
    _, kwargs = mock_openai_cls.call_args
    assert kwargs["base_url"] == settings.nvidia_base_url
