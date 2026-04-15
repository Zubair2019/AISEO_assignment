"""
Fan-out Engine — LLM sub-query generation with retry logic.

Uses Gemini 2.0 Flash by default, falls back to GPT-4o-mini if Gemini fails.
Retry logic: 3 attempts with exponential backoff (1s, 2s, 4s).
JSON validation: strips markdown fences, attempts json_repair on malformed
responses, validates type/query keys, filters invalid types, enforces >=2
sub-queries per type before accepting response.
"""

import json
import os
import time
from collections import Counter
from json_repair import repair_json

VALID_TYPES = {
    "comparative",
    "feature_specific",
    "use_case",
    "trust_signals",
    "how_to",
    "definitional",
}

GEMINI_MODEL = "gemini-2.0-flash"

SYSTEM_PROMPT = """You are a search query analyst. Your task is to decompose a target search query into sub-queries that simulate how an AI search engine builds a comprehensive answer.

You must return a valid JSON object — no markdown, no prose, no explanation. Only the JSON object.

Output format:
{
  "sub_queries": [
    {"type": "<type>", "query": "<sub-query text>"},
    ...
  ]
}

Rules:
1. Return ONLY the JSON object. No markdown code fences. No text before or after.
2. Each entry must have exactly two keys: "type" and "query". No other keys.
3. "type" must be one of exactly these 6 values:
   comparative, feature_specific, use_case, trust_signals, how_to, definitional
4. Produce EXACTLY 2 entries for each type — 12 sub-queries total.
5. Sub-queries must be realistic search queries a user would actually type.
"""

USER_PROMPT_TEMPLATE = """Here are two examples of correct decompositions, followed by the query you must decompose.

---
EXAMPLE 1 — software product query: "best project management tool"

{{"sub_queries": [
  {{"type": "comparative", "query": "Asana vs Monday.com for project management"}},
  {{"type": "comparative", "query": "Notion vs ClickUp project management comparison"}},
  {{"type": "feature_specific", "query": "project management tool with Gantt chart support"}},
  {{"type": "feature_specific", "query": "project management software time tracking feature"}},
  {{"type": "use_case", "query": "project management tool for remote engineering teams"}},
  {{"type": "use_case", "query": "using project management software for client deliverables"}},
  {{"type": "trust_signals", "query": "best project management tool reviews 2025"}},
  {{"type": "trust_signals", "query": "project management software case studies ROI"}},
  {{"type": "how_to", "query": "how to set up a project management tool for a new team"}},
  {{"type": "how_to", "query": "how to migrate tasks from spreadsheets to project management software"}},
  {{"type": "definitional", "query": "what is project management software"}},
  {{"type": "definitional", "query": "how does agile project management work"}}
]}}

---
EXAMPLE 2 — conceptual query: "what is content marketing"

{{"sub_queries": [
  {{"type": "comparative", "query": "content marketing vs traditional advertising effectiveness"}},
  {{"type": "comparative", "query": "inbound marketing vs content marketing differences"}},
  {{"type": "feature_specific", "query": "content marketing SEO integration strategy"}},
  {{"type": "feature_specific", "query": "content marketing analytics and performance tracking"}},
  {{"type": "use_case", "query": "content marketing strategy for B2B SaaS companies"}},
  {{"type": "use_case", "query": "content marketing for small business brand awareness"}},
  {{"type": "trust_signals", "query": "content marketing ROI statistics 2025"}},
  {{"type": "trust_signals", "query": "content marketing success stories and case studies"}},
  {{"type": "how_to", "query": "how to build a content marketing strategy from scratch"}},
  {{"type": "how_to", "query": "how to measure content marketing success"}},
  {{"type": "definitional", "query": "what is content marketing and why does it matter"}},
  {{"type": "definitional", "query": "how does content marketing generate leads"}}
]}}

---
NOW decompose this query: "{query}"

Return only the JSON object. No markdown. No explanation."""


def _parse_response(raw: str) -> list[dict]:
    raw = raw.strip()
    # strip markdown fences defensively — model sometimes ignores instructions
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    raw = raw.strip()

    # attempt clean parse first; fall back to json_repair for malformed responses
    # (trailing commas, single quotes, truncated output, unquoted keys)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        data = json.loads(repair_json(raw))

    queries = data.get("sub_queries", [])
    validated = []
    for item in queries:
        if isinstance(item, dict) and "type" in item and "query" in item:
            if item["type"] in VALID_TYPES:
                validated.append({"type": item["type"], "query": str(item["query"])})
    return validated


def _is_valid_response(queries: list[dict]) -> tuple[bool, str]:
    """Returns (is_valid, reason). Checks total count and per-type minimums."""
    if len(queries) < 10:
        return False, f"Only {len(queries)} valid sub-queries returned (need >=10)."
    counts = Counter(q["type"] for q in queries)
    for t in VALID_TYPES:
        if counts.get(t, 0) < 2:
            return False, f"Type '{t}' has {counts.get(t, 0)} sub-queries (need >=2)."
    return True, ""


def generate_sub_queries(target_query: str) -> tuple[list[dict], str]:
    """Returns (sub_queries, model_used).
    Tries Gemini first, falls back to OpenAI on any error.
    """
    gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    openai_key = os.getenv("OPENAI_API_KEY")

    if gemini_key:
        try:
            return _call_gemini(target_query, gemini_key)
        except Exception:
            pass  # fall through to OpenAI

    if openai_key:
        return _call_openai(target_query, openai_key)

    raise RuntimeError("No LLM API key found. Set GEMINI_API_KEY or OPENAI_API_KEY.")


def _call_gemini(query: str, api_key: str) -> tuple[list[dict], str]:
    from google import genai
    from google.genai import types as genai_types
    client = genai.Client(api_key=api_key)
    user_prompt = USER_PROMPT_TEMPLATE.format(query=query)
    full_prompt = f"{SYSTEM_PROMPT}\n\n{user_prompt}"

    last_error = None
    for attempt in range(3):
        try:
            response = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=full_prompt,
                config=genai_types.GenerateContentConfig(temperature=0),
            )
            sub_queries = _parse_response(response.text)
            valid, reason = _is_valid_response(sub_queries)
            if valid:
                return sub_queries, GEMINI_MODEL
            last_error = reason
        except (json.JSONDecodeError, KeyError) as e:
            last_error = f"JSONDecodeError on attempt {attempt + 1}: {e}"
        except Exception as e:
            raise  # surface non-JSON errors (network, auth) to trigger OpenAI fallback

        if attempt < 2:
            time.sleep(2 ** attempt)  # 1s, 2s before retries 2 and 3

    raise RuntimeError(
        f"Gemini fan-out failed after 3 retries. Last error: {last_error}"
    )


def _call_openai(query: str, api_key: str) -> tuple[list[dict], str]:
    from openai import OpenAI
    client = OpenAI(api_key=api_key)
    model = "gpt-4o-mini"
    user_prompt = USER_PROMPT_TEMPLATE.format(query=query)

    last_error = None
    for attempt in range(3):
        try:
            resp = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0,
                response_format={"type": "json_object"},
            )
            raw = resp.choices[0].message.content
            sub_queries = _parse_response(raw)
            valid, reason = _is_valid_response(sub_queries)
            if valid:
                return sub_queries, model
            last_error = reason
        except (json.JSONDecodeError, KeyError) as e:
            last_error = f"JSONDecodeError on attempt {attempt + 1}: {e}"
        except Exception as e:
            last_error = f"{type(e).__name__} on attempt {attempt + 1}: {e}"

        if attempt < 2:
            time.sleep(2 ** attempt)  # 1s, 2s before retries 2 and 3

    raise RuntimeError(
        f"Fan-out generation failed after 3 retries. Last error: {last_error}"
    )
