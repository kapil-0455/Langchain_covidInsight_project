"""Validation rules for specialist-agent review summaries."""

from __future__ import annotations

from .schemas import PandasReview


def pandas_review_is_accepted(
    review: PandasReview,
    *,
    expected_metric_id: str,
    source_row_count: int,
    analysis_row_count: int,
) -> bool:
    """Check each reported count against its own source; they need not be equal.

    Filtering, deduplication, grouping, and ranking commonly change row counts.
    The deterministic Pandas result remains authoritative; this only validates
    that the reviewer accurately reported the two stage-specific counts.
    """

    return (
        review.metric_id == expected_metric_id
        and review.source_row_count == source_row_count
        and review.analysis_row_count == analysis_row_count
        and not review.issues
    )
