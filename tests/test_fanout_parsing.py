"""
Tests for fanout JSON parsing logic and per-type validation.
LLM calls are mocked — these tests verify the parse + validation layer,
not the LLM itself.
"""

import json
from collections import Counter
from unittest.mock import patch, MagicMock
from app.services.fanout_engine import _parse_response, _is_valid_response, generate_sub_queries


VALID_RESPONSE = json.dumps({
    "sub_queries": [
        {"type": "comparative", "query": "tool A vs tool B"},
        {"type": "comparative", "query": "tool A vs tool C"},
        {"type": "feature_specific", "query": "tool A keyword clustering"},
        {"type": "feature_specific", "query": "tool A content briefs"},
        {"type": "use_case", "query": "tool A for agencies"},
        {"type": "use_case", "query": "tool A for e-commerce"},
        {"type": "trust_signals", "query": "tool A reviews 2025"},
        {"type": "trust_signals", "query": "tool A case studies"},
        {"type": "how_to", "query": "how to use tool A for SEO"},
        {"type": "how_to", "query": "how to set up tool A"},
        {"type": "definitional", "query": "what is tool A"},
        {"type": "definitional", "query": "what does tool A do"},
    ]
})


def test_parse_valid_response():
    queries = _parse_response(VALID_RESPONSE)
    assert len(queries) == 12
    assert all("type" in q and "query" in q for q in queries)


def test_parse_strips_markdown_fences():
    wrapped = f"```json\n{VALID_RESPONSE}\n```"
    queries = _parse_response(wrapped)
    assert len(queries) == 12


def test_parse_repairs_trailing_comma():
    # trailing comma is common with some model versions
    malformed = '{"sub_queries": [{"type": "comparative", "query": "a vs b"},]}'
    queries = _parse_response(malformed)
    assert len(queries) == 1
    assert queries[0]["type"] == "comparative"


def test_parse_repairs_truncated_response():
    # model response cut off mid-stream
    truncated = '{"sub_queries": [{"type": "how_to", "query": "how to use tool A"'
    queries = _parse_response(truncated)
    assert len(queries) == 1
    assert queries[0]["type"] == "how_to"


def test_parse_filters_invalid_types():
    data = {
        "sub_queries": [
            {"type": "comparative", "query": "valid"},
            {"type": "made_up_type", "query": "invalid"},
        ]
    }
    queries = _parse_response(json.dumps(data))
    assert len(queries) == 1
    assert queries[0]["type"] == "comparative"


def test_is_valid_response_passes_balanced():
    queries = _parse_response(VALID_RESPONSE)
    valid, reason = _is_valid_response(queries)
    assert valid is True
    assert reason == ""


def test_is_valid_response_fails_if_type_missing():
    # remove all comparative entries
    data = json.loads(VALID_RESPONSE)
    data["sub_queries"] = [q for q in data["sub_queries"] if q["type"] != "comparative"]
    queries = _parse_response(json.dumps(data))
    valid, reason = _is_valid_response(queries)
    assert valid is False
    assert "comparative" in reason


def test_is_valid_response_fails_if_total_under_10():
    data = {"sub_queries": json.loads(VALID_RESPONSE)["sub_queries"][:8]}
    queries = _parse_response(json.dumps(data))
    valid, reason = _is_valid_response(queries)
    assert valid is False


def test_generate_sub_queries_calls_gemini(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    mock_response = MagicMock()
    mock_response.text = VALID_RESPONSE

    mock_models = MagicMock()
    mock_models.generate_content.return_value = mock_response

    mock_client = MagicMock()
    mock_client.models = mock_models

    with patch("google.genai.Client", return_value=mock_client):
        queries, model_name = generate_sub_queries("best AI writing tool")

    assert len(queries) >= 10
    assert model_name == "gemini-2.0-flash"
    counts = Counter(q["type"] for q in queries)
    assert all(counts[t] >= 2 for t in counts)


def test_generate_sub_queries_falls_back_to_openai(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    monkeypatch.setenv("OPENAI_API_KEY", "fake-openai-key")

    mock_oai_message = MagicMock()
    mock_oai_message.content = VALID_RESPONSE
    mock_oai_choice = MagicMock()
    mock_oai_choice.message = mock_oai_message
    mock_oai_resp = MagicMock()
    mock_oai_resp.choices = [mock_oai_choice]

    mock_oai_client = MagicMock()
    mock_oai_client.chat.completions.create.return_value = mock_oai_resp

    with patch("google.genai.Client", side_effect=Exception("quota exceeded")), \
         patch("openai.OpenAI", return_value=mock_oai_client):
        queries, model_name = generate_sub_queries("best AI writing tool")

    assert model_name == "gpt-4o-mini"
    assert len(queries) >= 10
