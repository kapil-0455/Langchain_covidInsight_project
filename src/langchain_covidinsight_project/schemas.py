"""Typed contracts for the CovidInsight workflow."""

from datetime import date
from typing import Any, Literal

from langchain_core.output_parsers import PydanticOutputParser
from pydantic import BaseModel, Field

MetricId = Literal[
    "death_percentage",
    "infection_rate",
    "average_deaths_per_day",
    "top_10_cases_per_population",
    "unsupported",
]


class AnalysisPlan(BaseModel):
    metric: MetricId = Field(description="Canonical metric requested.")
    country: str | None = Field(default=None, description="Fictional fixture country, if requested.")
    grouping: list[str] = Field(default_factory=list)
    filters: dict[str, str] = Field(default_factory=dict)
    start_date: date | None = None
    end_date: date | None = None
    comparison: str | None = None
    chart_intent: Literal["yes", "no", "unspecified"] = "unspecified"
    ambiguities: list[str] = Field(default_factory=list)
    needs_clarification: bool = False
    clarification_question: str | None = None


class SQLQuery(BaseModel):
    """SQL proposal and separately bound values; never execute this directly."""

    sql: str | None = None
    parameters: dict[str, str | int | float | None] = Field(default_factory=dict)
    metric_id: MetricId
    expected_columns: list[str] = Field(default_factory=list)


class ValidatedSQL(BaseModel):
    sql: str
    parameters: dict[str, str | int | float | None]
    metric_id: Literal[
        "death_percentage", "infection_rate", "average_deaths_per_day", "top_10_cases_per_population"
    ]
    expected_columns: list[str]


class QueryResult(BaseModel):
    columns: list[str]
    rows: list[dict[str, str | int | float | None]]
    query_id: str
    elapsed_ms: float
    truncated: bool = False
    source_label: str


class AnalysisResult(BaseModel):
    metric_id: Literal[
        "death_percentage", "infection_rate", "average_deaths_per_day", "top_10_cases_per_population"
    ]
    title: str
    unit: str
    headline_value: float | None = None
    headline_label: str | None = None
    rows: list[dict[str, str | int | float | None]] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    quality_notes: list[str] = Field(default_factory=list)
    quality_counts: dict[str, int] = Field(default_factory=dict)


class PandasReview(BaseModel):
    """CrewAI Pandas Analyst review of deterministic Pandas output."""

    metric_id: MetricId
    source_row_count: int
    analysis_row_count: int
    checks: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)


class ChartSpec(BaseModel):
    chart_type: Literal["bar", "line"]
    title: str
    x_field: str
    y_field: str
    unit: str
    rationale: str
    plotting_code: str
    rows: list[dict[str, str | int | float | None]] = Field(default_factory=list)


class VisualizationReview(BaseModel):
    """CrewAI visualization choice, constrained to the app-owned ChartSpec."""

    render_chart: bool
    chart_type: Literal["bar", "line", "none"] = "none"
    x_field: str | None = None
    y_field: str | None = None
    rationale: str


class AnswerDraft(BaseModel):
    answer: str
    metric_id: Literal[
        "death_percentage", "infection_rate", "average_deaths_per_day", "top_10_cases_per_population"
    ]
    value: float | None = None
    query_id: str
    caveats: list[str] = Field(default_factory=list)


class VerifiedAnswer(BaseModel):
    answer: str
    metric_id: Literal[
        "death_percentage", "infection_rate", "average_deaths_per_day", "top_10_cases_per_population"
    ]
    value: float | None = None
    query_id: str
    verified: bool
    caveats: list[str] = Field(default_factory=list)


class VerificationReview(BaseModel):
    """CrewAI Verifier review; application recomputation remains authoritative."""

    passed: bool
    metric_id: MetricId
    checked_value: float | None = None
    issues: list[str] = Field(default_factory=list)


class WorkflowResult(BaseModel):
    plan: AnalysisPlan
    sql_proposal: SQLQuery | None = None
    validated_sql: ValidatedSQL | None = None
    query_result: QueryResult | None = None
    analysis_result: AnalysisResult | None = None
    chart_spec: ChartSpec | None = None
    answer_draft: AnswerDraft | None = None
    verified_answer: VerifiedAnswer | None = None
    agent_reviews: dict[str, dict[str, Any]] = Field(default_factory=dict)
    clarification: str | None = None
    rejection: str | None = None


ANALYSIS_PLAN_PARSER = PydanticOutputParser(pydantic_object=AnalysisPlan)
SQL_QUERY_PARSER = PydanticOutputParser(pydantic_object=SQLQuery)
PANDAS_REVIEW_PARSER = PydanticOutputParser(pydantic_object=PandasReview)
VISUALIZATION_REVIEW_PARSER = PydanticOutputParser(pydantic_object=VisualizationReview)
ANSWER_DRAFT_PARSER = PydanticOutputParser(pydantic_object=AnswerDraft)
VERIFICATION_REVIEW_PARSER = PydanticOutputParser(pydantic_object=VerificationReview)
