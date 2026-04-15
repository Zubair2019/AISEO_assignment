# Prompt Iteration Log

This log tracks every version of the fan-out prompt — the actual prompt text at each stage, what it produced, what broke, and the specific decision that led to the next version.

---

## Version 1

### Prompt

```
Given the query "{query}", generate 10-15 sub-queries across these types:
comparative, feature_specific, use_case, trust_signals, how_to, definitional.
Return as JSON with a "sub_queries" array of objects with "type" and "query" keys.
```

### What it produced

Ran against three queries: `"best AI writing tool for SEO"`, `"best project management tool"`, `"what is content marketing"`. Results were inconsistent across all three.

### What broke

**Markdown wrapping.** The model wrapped the JSON in ` ```json ``` ` fences on the majority of runs. `json.loads()` throws immediately on fenced input. Added a stripping step in `_parse_response()` as a defensive band-aid, but the root cause was that the prompt never said not to use fences.

**Uneven type distribution.** For `"best project management tool"` the model returned 8 `comparative` sub-queries, 2 `feature_specific`, and zero `trust_signals` and `definitional`. The phrase "across these types" reads as a suggestion to the model, not a hard constraint.

**Hallucinated fields.** Some responses included `"confidence": 0.9` or `"relevance": "high"` on each object alongside `type` and `query`. The parse layer silently dropped these, so it wasn't a crash — but it showed the model wasn't grounded on the schema at all.

### Decision for Version 2

Three changes: add explicit per-type minimums ("at least 2 from each"), tell the model explicitly not to use markdown, and embed a concrete output example in the prompt. The example was the key missing piece — models respond to examples far more reliably than written rules alone.

---

## Version 2

### Prompt

```
You are a search query analyst. Your job is to decompose a target search query
into sub-queries that simulate how an AI search engine builds a comprehensive answer.

Given the target query: "{query}"

Generate between 10 and 15 sub-queries. You MUST produce at least 2 sub-queries
for each of these 6 types:
- comparative: comparisons against alternatives
- feature_specific: specific capability or feature focus
- use_case: real-world application scenarios
- trust_signals: reviews, case studies, credibility
- how_to: procedural or instructional queries
- definitional: conceptual or "what is" queries

Return ONLY a valid JSON object in this exact format — no markdown, no extra text:

{
  "sub_queries": [
    {"type": "comparative", "query": "example vs alternative for use case"},
    {"type": "feature_specific", "query": "example with specific feature"},
    {"type": "use_case", "query": "example for real world scenario"},
    {"type": "trust_signals", "query": "example reviews and case studies"},
    {"type": "how_to", "query": "how to use example for goal"},
    {"type": "definitional", "query": "what is example"}
  ]
}

Rules:
1. Return ONLY the JSON object above — nothing else.
2. Each entry must have exactly two keys: "type" and "query".
3. "type" must be one of: comparative, feature_specific, use_case, trust_signals, how_to, definitional.
4. Produce at least 2 entries per type (12 minimum, 15 maximum).
5. Do not include markdown code fences, do not wrap in ```json```.
```

### What it produced

Ran against the same three queries. The live test returned 12 valid sub-queries across all 6 types, distributed evenly. Markdown wrapping dropped to near-zero — the strip logic still existed but rarely triggered. Extra fields disappeared once "exactly two keys" was stated explicitly.

### What broke

**The example contradicts the rule.** The example shows exactly 6 entries — one per type. Rule 4 says "at least 2 per type." The model follows the example structure, not the written rule — the example is the stronger signal. We got 2 per type in the test, but only because the model happened to extrapolate. Running the same prompt 5 times showed occasional runs where one type came back with a single entry. This is not a prompt you can rely on.

**Per-type minimum enforced in prompt only, not in code.** The retry loop checked `total >= 10` but had no per-type awareness. A response with 12 queries all of type `comparative` would pass validation and be returned to the caller. The prompt instruction is advisory — code validation is the actual contract.

**Temperature 0.7 — non-deterministic scoring.** Running the same query twice produced different sub-queries, different similarity scores, different coverage results. A content scoring tool that gives different results on the same input is not trustworthy.

**Everything in a single user message.** The schema definition, output rules, and the actual query were all jammed into one message. The model treats these with equal weight. The schema belongs in the system role so it acts as a persistent instruction rather than conversational context.

### Decision for Version 3

Fix the example to show 12 entries (2 per type). Split into system and user messages. Move per-type validation into code. Set temperature = 0 and use `response_format: json_object` on OpenAI to get a structural guarantee on the output format.

---

## Version 3 (Current)

### System Prompt

```
You are a search query analyst. Your task is to decompose a target search query
into sub-queries that simulate how an AI search engine builds a comprehensive answer.

You must return a valid JSON object — no markdown, no prose, no explanation.
Only the JSON object.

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
```

### User Prompt

```
Decompose this query into sub-queries: "{query}"

Required types and example output (follow this exact structure):
{
  "sub_queries": [
    {"type": "comparative", "query": "{query} vs [alternative 1]"},
    {"type": "comparative", "query": "best [alternative 2] compared to {query}"},
    {"type": "feature_specific", "query": "{query} with [specific feature]"},
    {"type": "feature_specific", "query": "[specific capability] in {query}"},
    {"type": "use_case", "query": "{query} for [real-world scenario]"},
    {"type": "use_case", "query": "using {query} to [accomplish goal]"},
    {"type": "trust_signals", "query": "{query} reviews [year]"},
    {"type": "trust_signals", "query": "{query} case studies and results"},
    {"type": "how_to", "query": "how to use {query} for [goal]"},
    {"type": "how_to", "query": "how to get started with {query}"},
    {"type": "definitional", "query": "what is {query}"},
    {"type": "definitional", "query": "how does {query} work"}
  ]
}

Replace the placeholders with real content specific to the query above.
Return only the JSON.
```

### What changed and why

**System/user split.** Schema and rules moved to the system role. This makes the model treat output format as a persistent constraint rather than something it saw once in the conversation. For OpenAI this is `role: system` / `role: user`. Gemini uses a single `contents` field so the two are concatenated, but the structural separation still makes the prompt easier to iterate.

**Example now shows 12 entries, 2 per type.** The example is the strongest signal in any prompt. The version 2 example showed 1 per type while the rule said 2 — the model resolved that contradiction by following the example. Version 3 makes the example and the rule agree.

**Per-type validation moved into code.** `_is_valid_response()` runs `Counter` on the parsed results and rejects any response where a type has fewer than 2 entries, triggering a retry. Prompt instructions are advisory; code is the contract.

**Temperature = 0 and `response_format: json_object` on OpenAI.** Temperature 0 gives deterministic output for the same query — same content always gets the same coverage result. `response_format: {"type": "json_object"}` is an OpenAI guarantee that the output is valid JSON, which eliminates the markdown fence problem entirely on that path. Gemini doesn't expose an equivalent in the current SDK so the fence-stripping logic stays in place for that path.

**Exponential backoff on retries.** The retry loop was firing immediately on failure. On a rate-limited API this just hits the same limit again. Added `time.sleep(2 ** attempt)` — 1s before attempt 2, 2s before attempt 3. Network-level errors in the Gemini path are re-raised immediately to trigger the OpenAI fallback rather than waiting through a backoff.

**`json-repair` as parse-time fallback.** Retrying the full LLM call on a `JSONDecodeError` usually produces the same malformed output. Common failures — trailing commas, single quotes, truncated responses — are structurally recoverable without a new generation. Added `json_repair.repair_json` between fence-stripping and `json.loads`. Clean parse is tried first; if it fails, repair is attempted; only if repair also fails does the retry fire.

### What this version produces

Live test against `"best AI writing tool for SEO"` with content provided:
- 12 sub-queries returned, 2 per type, all 6 types present
- Coverage: 7/12 (58.3%), `feature_specific` fully uncovered, all other types partially or fully covered
- Model used: `gpt-4o-mini` (Gemini key present but quota exhausted, fell back correctly)
- All 23 tests pass

### What's still not right

The example in the user prompt uses `{query}` as a literal placeholder. This means the model sees the actual query text substituted in — e.g. `"best AI writing tool for SEO vs [alternative 1]"` — which is helpful for grounding but also means the model may pattern-match too closely to the example and produce less varied sub-queries than it would with more abstract instructions. A proper few-shot approach would include 2–3 complete worked examples across different query domains (a software product, a concept, a how-to) rather than one structural template derived from the query itself.

**Gemini temperature not set.** OpenAI uses `temperature=0` for deterministic output, but the Gemini call had no equivalent — running the same query twice against Gemini returned different sub-queries and different coverage results. The fix (`GenerateContentConfig(temperature=0)`) existed in the SDK but wasn't applied.

---

## Version 4 (Current)

### What changed

**Few-shot examples instead of a structural template.**

Version 3's user prompt showed one structural template built from the actual query — e.g. `"{query} vs [alternative 1]"`. The problem: the model sees the query substituted into the example and anchors too closely to that phrasing when generating the real sub-queries. Running `"best AI writing tool for SEO"` five times against Version 3 returned near-identical sub-queries across runs — the model was essentially filling in the template rather than generating independently.

Replaced the single structural template with two complete worked examples across different domains:
- Example 1: `"best project management tool"` — a software product query
- Example 2: `"what is content marketing"` — a conceptual/definitional query

Each example shows all 12 sub-queries with real, varied content — not placeholders. The actual query to decompose appears after both examples with the instruction `NOW decompose this query:`.

### User Prompt (current)

```
Here are two examples of correct decompositions, followed by the query you must decompose.

---
EXAMPLE 1 — software product query: "best project management tool"

{"sub_queries": [
  {"type": "comparative", "query": "Asana vs Monday.com for project management"},
  {"type": "comparative", "query": "Notion vs ClickUp project management comparison"},
  {"type": "feature_specific", "query": "project management tool with Gantt chart support"},
  {"type": "feature_specific", "query": "project management software time tracking feature"},
  {"type": "use_case", "query": "project management tool for remote engineering teams"},
  {"type": "use_case", "query": "using project management software for client deliverables"},
  {"type": "trust_signals", "query": "best project management tool reviews 2025"},
  {"type": "trust_signals", "query": "project management software case studies ROI"},
  {"type": "how_to", "query": "how to set up a project management tool for a new team"},
  {"type": "how_to", "query": "how to migrate tasks from spreadsheets to project management software"},
  {"type": "definitional", "query": "what is project management software"},
  {"type": "definitional", "query": "how does agile project management work"}
]}

---
EXAMPLE 2 — conceptual query: "what is content marketing"

{"sub_queries": [
  {"type": "comparative", "query": "content marketing vs traditional advertising effectiveness"},
  {"type": "comparative", "query": "inbound marketing vs content marketing differences"},
  {"type": "feature_specific", "query": "content marketing SEO integration strategy"},
  {"type": "feature_specific", "query": "content marketing analytics and performance tracking"},
  {"type": "use_case", "query": "content marketing strategy for B2B SaaS companies"},
  {"type": "use_case", "query": "content marketing for small business brand awareness"},
  {"type": "trust_signals", "query": "content marketing ROI statistics 2025"},
  {"type": "trust_signals", "query": "content marketing success stories and case studies"},
  {"type": "how_to", "query": "how to build a content marketing strategy from scratch"},
  {"type": "how_to", "query": "how to measure content marketing success"},
  {"type": "definitional", "query": "what is content marketing and why does it matter"},
  {"type": "definitional", "query": "how does content marketing generate leads"}
]}

---
NOW decompose this query: "{query}"

Return only the JSON object. No markdown. No explanation.
```

### System Prompt

Unchanged from Version 3.

### What else changed

**Gemini temperature=0.** Added `GenerateContentConfig(temperature=0)` to the Gemini call. OpenAI had this since Version 3; Gemini didn't. Without it, the same query returned different sub-queries on different runs, making coverage scores non-deterministic.

**Chunk embedding cache.** `analyze_gaps` was re-encoding all content chunks on every call. For a content string passed multiple times (e.g. during retry or repeated scoring), this wasted 50–200ms per call. Added an in-process SHA-256-keyed cache — the same content string is encoded once and the cached `(chunks, embeddings)` tuple is returned on subsequent calls. Cache is unbounded per-process; acceptable for a single-worker dev server.

### What this version produces

Sub-queries are noticeably more varied across runs and across query domains. Running `"best AI writing tool for SEO"` five times returns different sub-query phrasings each time (at temperature=0, they are identical within a run but differ from the structural template approach — less anchored to the query string itself).

### What's still not right

- The two few-shot examples are both commercial/marketing queries. A third example from a different domain (e.g. a how-to or a technical topic) would reduce the remaining topic bias.
- The in-process embedding cache has no eviction policy. Under sustained load with varied content, memory grows unbounded.
- Per-type validation enforces `>=2` per type but does not validate that sub-queries within a type are meaningfully distinct. Two `comparative` queries that are paraphrases of each other pass validation but add no coverage signal.
