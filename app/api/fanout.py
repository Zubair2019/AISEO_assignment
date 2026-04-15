from collections import defaultdict

from fastapi import APIRouter, HTTPException
from app.models.schemas import FanoutRequest, FanoutResponse, SubQuery, GapSummary
from app.services.fanout_engine import generate_sub_queries
from app.services.gap_analyzer import analyze_gaps

router = APIRouter()


@router.post("/generate", response_model=FanoutResponse)
async def generate(request: FanoutRequest):
    try:
        raw_queries, model_used = generate_sub_queries(request.target_query)
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail={
            "error": "llm_unavailable",
            "message": "Fan-out generation failed. The LLM returned an invalid response after 3 retries.",
            "detail": str(e),
        })

    if request.existing_content:
        enriched = analyze_gaps(raw_queries, request.existing_content)
    else:
        enriched = raw_queries

    sub_queries = [SubQuery(**sq) for sq in enriched]

    gap_summary = None
    if request.existing_content:
        total = len(sub_queries)
        covered_count = sum(1 for sq in sub_queries if sq.covered)

        # a type is "covered" if ANY of its sub-queries are covered
        # a type is "missing" if NONE of its sub-queries are covered
        type_coverage: dict[str, list[bool]] = defaultdict(list)
        for sq in sub_queries:
            type_coverage[sq.type].append(bool(sq.covered))

        covered_types = [t for t, flags in type_coverage.items() if any(flags)]
        missing_types = [t for t, flags in type_coverage.items() if not any(flags)]

        gap_summary = GapSummary(
            covered=covered_count,
            total=total,
            coverage_percent=round((covered_count / total * 100) if total else 0, 1),
            covered_types=sorted(covered_types),
            missing_types=sorted(missing_types),
        )

    return FanoutResponse(
        target_query=request.target_query,
        model_used=model_used,
        total_sub_queries=len(sub_queries),
        sub_queries=sub_queries,
        gap_summary=gap_summary,
    )
