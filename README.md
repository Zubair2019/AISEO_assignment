# AEGIS — Answer Engine & Generative Intelligence Suite

## Setup

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python -m spacy download en_core_web_sm
```

### Environment Variables

Create a `.env` file in the project root:

```bash
GEMINI_API_KEY=your_gemini_key_here   # tried first
OPENAI_API_KEY=your_openai_key_here   # fallback if Gemini fails or is unavailable
```

At least one of `GEMINI_API_KEY` or `OPENAI_API_KEY` is required for the fan-out endpoint. The service tries Gemini 2.0 Flash first and falls back to GPT-4o-mini on any failure. The AEO endpoint has no LLM dependency and works without any key.

### Run

```bash
uvicorn app.main:app --reload
```

API docs at `http://localhost:8000/docs`

### Tests

```bash
pytest tests/ -v
```

---

## What Was Built

- `POST /api/aeo/analyze` — 3 NLP checks (direct answer, heading structure, readability), scoring 0–100
- `POST /api/fanout/generate` — LLM sub-query fan-out + semantic gap analysis via sentence embeddings
- Pydantic v2 request/response models matching the spec contract
- 23 unit tests covering all 3 AEO checks, LLM JSON parsing, repair, per-type validation, and fallback behaviour
- HTML boilerplate stripping before readability scoring
- Cosine similarity gap analysis using `all-MiniLM-L6-v2`
- Few-shot prompt with 2 complete worked examples across different query domains
- SHA-256-keyed in-process chunk embedding cache to avoid re-encoding the same content
- Deterministic output at temperature=0 on both Gemini and OpenAI paths

## What Was Skipped

- **`en_core_web_lg`** — using `en_core_web_sm`; large model improves accuracy on passive constructions but adds significant download size. Acceptable tradeoff at this stage.
- **URL fetching in tests** — tests use inline HTML/text to avoid flaky network dependency
- **Async execution for CPU-bound checks** — runs synchronously on the event loop for now; acceptable for single-worker dev server, would need `run_in_executor` under concurrent load

---

## How It Was Built — What Worked and What Didn't

### Check A — Direct Answer Detection

The first attempt used a simple heuristic: if the paragraph doesn't end in `?` and has ≥3 words, it's declarative. This passed the obvious cases but was wrong on fragments (`"Great for teams."`) and imperatives (`"Use this tool to..."`), both of which have no subject and should fail.

Switched to spaCy's dependency parser — check for an `nsubj` or `nsubjpass` dependent and a `ROOT` token. This was correct on most cases, but one test immediately failed: `"Python is a high-level programming language"` scored `is_declarative=False`. Inspecting the parse tree revealed that spaCy tags copula verbs (`is`, `are`, `was`) as `pos=AUX` rather than `pos=VERB` — the ROOT of a copula sentence is the verb `is` with `pos=AUX`, not `VERB`. The fix was to accept both `pos=VERB` and `pos=AUX` at the ROOT position. After that change, the test passed and the check handles both active and copula constructions correctly.

### Check C — Snippet Readability

The first implementation split sentences with a regex on `[.!?]`. This caused two problems: abbreviations like `U.S.A.` got split mid-token, and decimal numbers like `grade 8.5` produced spurious one-word fragments that ranked as "most complex sentences." Replaced the regex with spaCy's `doc.sents` sentence segmenter, which handles both correctly.

The scoring band function (`_fk_band_score`) also had redundant overlapping conditions — `grade in (6, 10)` was already covered by the range conditions around it. Simplified to a clean `elif` chain.

The test fixture for this check was wrong from the start: `GRADE_8_TEXT` was five short declarative sentences that scored 5.9 on Flesch-Kincaid, not 7–9. The test was asserting `score == 20` against text that was always going to return 8. Replaced the fixture with text verified to score 8.8. The lesson here is that readability grade is counterintuitive — short simple sentences score *lower*, not higher. Grade 7–9 requires moderate sentence length and some multi-syllable words.

### Fan-out — LLM JSON Reliability

The first approach was a plain `json.loads()` wrapped in a try/except that triggered a full retry on failure. This had a structural problem: retrying the same prompt against the same model usually produces the same malformed output. Common failures — trailing commas, single quotes, a response truncated mid-stream by a rate-limited connection — are syntactically broken but semantically recoverable. Added `json-repair` as a parse-time fallback between the fence-stripping step and `json.loads`. If clean parse fails, `repair_json` attempts to fix the string in place. Only if repair also fails does the retry fire. This turned categories of one-shot failures into silent recoveries.

The retry loop itself only checked `total >= 10` — it had no awareness of type distribution. A response with 12 sub-queries all of type `comparative` would pass. Added `_is_valid_response()` which runs `Counter` across the parsed queries and rejects any response where a type has fewer than 2 entries, sending it back for a retry.

The retry was also firing immediately on failure with no delay — on a rate-limited API this just hits the same limit on the next attempt. Added exponential backoff: 1s wait before attempt 2, 2s before attempt 3.

### Fan-out — Gap Summary `missing_types` Bug

The original `missing_types` computation derived `covered_types` from sub-queries where `covered=True`, then flagged everything not in that set as missing. The bug: a type with 2 sub-queries — one covered, one not — still appeared in `covered_types` and disappeared from `missing_types`. The fix was to collect per-type coverage flags in a `defaultdict`, then define "missing" as a type where *no* sub-query is covered and "covered" as a type where *at least one* is covered.

---

## Design Decisions

### Prompt Engineering

Four iterations. See `PROMPT_LOG.md` for the full version history with each prompt preserved.

The short version: the first prompt was a single instruction that produced markdown-wrapped JSON and uneven type distributions. The second added explicit per-type minimums and an example, but the example only showed 1 per type while the rule said 2 — the model followed the example. The third split into system/user messages, fixed the example to show 12 entries (2 per type), moved per-type validation into code, and set temperature = 0. The fourth replaced the single structural template (derived from the query itself) with two complete few-shot examples across different query domains — a software product query and a conceptual query — which reduced topic anchoring and produced more varied sub-queries across runs.

### LLM JSON reliability — four layers

1. **Prompt** — explicit schema in system message, "no markdown, no prose, only the JSON object"
2. **Fence stripping** — defensive strip of ` ```json ``` ` fences at parse time
3. **JSON repair** — `json_repair.repair_json` on `JSONDecodeError` before retrying
4. **Retry with backoff** — 3 attempts, 1s/2s waits, per-type count validation on each attempt

### Embedding model — `all-MiniLM-L6-v2`

Chose speed over accuracy. `all-mpnet-base-v2` is more accurate (~3–5 points on benchmarks) but 5× slower and uses 768-dimensional vectors vs 384. The LLM call already dominates latency at 2–5s — the embedding step is cheap either way. For a production system I'd benchmark both models on a labelled set of query/content pairs and pick by F1 at the operating threshold.

### Similarity threshold — 0.72

Kept the spec default after inspecting actual similarity scores from the live endpoint. Scores below 0.65 flagged content as "covered" when it only vaguely mentioned a topic. Scores above 0.80 missed paraphrased coverage — e.g. content about "AI tools for agencies" not matching "AI writing software for marketing teams" at 0.76. 0.72 was the right middle for `all-MiniLM-L6-v2` based on that inspection.

This is manual calibration against a single live run, not a proper evaluation. The threshold is coupled to the embedding model — switching to `all-mpnet-base-v2` would require re-tuning from scratch because the similarity score distributions differ. Ideally this is tuned by sweeping 0.60–0.85 against a labelled set of (sub-query, content, covered: true/false) pairs and picking by F1.

### Failure modes

**LLM timeout mid-request**: `httpx` and the Gemini/OpenAI SDKs raise network exceptions on timeout. In `_call_gemini`, any non-JSON exception is re-raised immediately to trigger the OpenAI fallback rather than retrying Gemini. In `_call_openai`, the exception is caught, logged as `last_error`, and the retry fires. If all 3 OpenAI attempts time out, `generate_sub_queries` raises a `RuntimeError` which the fanout endpoint catches and returns as HTTP 503 with `error: "llm_unavailable"`. The caller gets a structured JSON error body, not a raw 500.

**Both LLMs unavailable**: Same path — `RuntimeError` → 503. The response body includes the last error string from the retry loop so the caller knows whether it was a timeout, auth failure, or validation failure.

**JSON validation failure after retries**: If the model returns structurally valid JSON but with wrong types or missing keys, `_is_valid_response` rejects it and the retry fires. After 3 retries with no valid response, same 503 path.

**AEO URL fetch failure**: Network error or HTTP error status from the target URL raises a `ValueError` in `parse_content`, caught by the AEO endpoint and returned as 422 with `error: "url_fetch_failed"`.

### Async vs sync

Endpoints are `async def` but CPU-bound work (spaCy, textstat, sentence-transformers) runs on the event loop directly. Fine for single-worker dev. Under concurrent load the right fix is `asyncio.run_in_executor` — `ThreadPoolExecutor` for I/O-adjacent tasks, `ProcessPoolExecutor` for embedding which is CPU-heavy. LLM calls are I/O-bound and benefit from async naturally.

### Content parsing edge cases

Handled: HTML with `<p>` tags, plain text, URL fetching with 10s timeout, boilerplate stripping (nav, header, footer, aside, script, style).

Not handled and what the API does in each case:
- **JS-rendered pages**: `httpx` fetches the raw HTML before JS executes. The response body will typically be near-empty or contain only a loading skeleton. The AEO checks run against that empty content, scoring 0 across all three checks and returning `band: "Not AEO Ready"` with a 200. No error — the content is just empty.
- **Login-walled pages**: The server returns a login redirect or a 401/403. `httpx` follows redirects by default — if the redirect leads to a login page with a `<p>` tag, that paragraph text becomes the analyzed content. A 401/403 raises an `httpx.HTTPStatusError` which is caught and returned as a 422 with `error: "url_fetch_failed"`.
- **No `<p>` tag**: Falls back to the first non-empty line of stripped text, which may be a nav item or site title rather than article content. Scores will be unreliable but the API returns 200 — there is no signal to the caller that the content was degenerate.

---

## What I'd Improve with More Time

1. **Threshold tuning** — collect 20–30 labelled (sub-query, content, covered: true/false) examples, sweep 0.60–0.85, pick by F1. The current 0.72 is based on manual inspection of a single live run, not a proper evaluation. Threshold is also coupled to the embedding model — re-tune if the model changes.
2. **`en_core_web_lg` for the declarative check** — better accuracy on passive constructions and complex noun phrases
3. **Thread pool for embeddings** — `asyncio.run_in_executor` with `ProcessPoolExecutor` to unblock the event loop under concurrent load
4. **Third few-shot example** — the two current examples are both commercial/marketing queries. A third from a different domain (technical how-to, scientific concept) would reduce remaining topic bias.
5. **Embedding cache eviction** — the in-process SHA-256 cache is unbounded. Under sustained load with varied content, memory grows without limit. An LRU with a fixed max size (or Redis in a multi-worker deployment) is the right fix.
6. **Intra-type diversity validation** — two `comparative` sub-queries that are paraphrases of each other pass `_is_valid_response` but add no coverage signal. A similarity check between sub-queries of the same type would catch this.
