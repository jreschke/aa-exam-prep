import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.config import settings
from app.evaluation import judge


@pytest.fixture
def reviewer(monkeypatch):
    monkeypatch.setattr(settings, "review_provider", "openrouter")
    monkeypatch.setattr(settings, "review_model", "openai/gpt-4.1-mini")
    monkeypatch.setattr(settings, "openrouter_api_key", "test-only")
    client = Mock()
    monkeypatch.setattr(judge, "OpenAI", Mock(return_value=client))
    client.__enter__ = Mock(return_value=client)
    client.__exit__ = Mock(return_value=False)
    anthropic = Mock(side_effect=AssertionError("No fallback allowed"))
    monkeypatch.setattr(judge, "Anthropic", anthropic)
    return client.chat.completions.create


def run():
    question = SimpleNamespace(
        stem="First letter?",
        options=[dict(id=x, text=x, is_correct=x == "a") for x in "abcd"],
        explanation="It is a.",
        citation={"locator": "page 12"},
    )
    return judge.judge_question(question, "The first letter is a.", judge.reviewer_model({}))


def response(content, finish="stop"):
    message = SimpleNamespace(content=content, refusal=None)
    return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason=finish)])


def test_strict_private_review(reviewer):
    reviewer.return_value = response(
        json.dumps(
            dict(
                source_support="supported",
                evidence="The first letter is a.",
                reasoning="Matches",
                is_administrative=False,
                has_incorrect_answer=False,
                too_easy=False,
                poorly_written=False,
                quality_score=4,
            )
        )
    )
    result = run()
    assert result.passes("The first letter is a.")
    assert not result.passes("a is first.")
    call = reviewer.call_args.kwargs
    assert call["model"] == "openai/gpt-4.1-mini"
    assert call["response_format"]["json_schema"]["strict"]
    assert call["extra_body"]["provider"] == {
        "require_parameters": True,
        "data_collection": "deny",
        "zdr": True,
    }


@pytest.mark.parametrize("content,finish", [("", "stop"), ("{}", "length"), ("malformed", "stop")])
def test_bad_response_cannot_pass(reviewer, content, finish):
    reviewer.return_value = response(content, finish)
    with pytest.raises(ValueError):
        run()


def test_missing_key_or_same_model_never_calls_provider(reviewer, monkeypatch):
    with pytest.raises(ValueError):
        judge.reviewer_model({"model": "gpt-4.1-mini"})
    monkeypatch.setattr(settings, "openrouter_api_key", "")
    with pytest.raises(ValueError, match="OPENROUTER_API_KEY"):
        run()
    reviewer.assert_not_called()
