"""
Unit test for app.generation.embeddings. Mocks the OpenAI-compatible
client entirely - no real call to NVIDIA's endpoint. nv-embedqa-e5-v5
requires an `input_type` of "query" or "passage" (NVIDIA-specific, not
standard OpenAI), passed via extra_body - this is the detail most likely
to be gotten wrong, so it's the thing these tests check for.
"""
from unittest.mock import MagicMock, patch

from app.config import settings
from app.generation.embeddings import embed_passages, embed_query


def _fake_embedding_response(vectors: list[list[float]]):
    response = MagicMock()
    response.data = [MagicMock(embedding=v) for v in vectors]
    return response


@patch("app.generation.embeddings.OpenAI")
def test_embed_passages_uses_passage_input_type(mock_openai_cls):
    mock_client = MagicMock()
    mock_client.embeddings.create.return_value = _fake_embedding_response([[0.1, 0.2], [0.3, 0.4]])
    mock_openai_cls.return_value = mock_client

    result = embed_passages(["chunk one text", "chunk two text"])

    assert result == [[0.1, 0.2], [0.3, 0.4]]
    _, kwargs = mock_client.embeddings.create.call_args
    # Whatever NVIDIA_EMBEDDING_MODEL is configured to, not a hardcoded
    # string - this test should pass regardless of which model .env points at.
    assert kwargs["model"] == settings.nvidia_embedding_model
    assert kwargs["extra_body"]["input_type"] == "passage"


@patch("app.generation.embeddings.OpenAI")
def test_embed_query_uses_query_input_type(mock_openai_cls):
    mock_client = MagicMock()
    mock_client.embeddings.create.return_value = _fake_embedding_response([[0.5, 0.6]])
    mock_openai_cls.return_value = mock_client

    result = embed_query("What is the induction dose of propofol?")

    assert result == [0.5, 0.6]
    _, kwargs = mock_client.embeddings.create.call_args
    assert kwargs["extra_body"]["input_type"] == "query"
    assert kwargs["input"] == ["What is the induction dose of propofol?"]
