#!/usr/bin/env python
"""CovidInsight entry points and CrewAI workflow orchestration."""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import date
from pathlib import Path

from dotenv import load_dotenv
from langchain_core.exceptions import OutputParserException

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

from langchain_covidinsight_project.agent_review_validation import (
    pandas_review_is_accepted,  # noqa: E402
)
from langchain_covidinsight_project.analysis import (  # noqa: E402
    AnalysisError,
    VerificationError,
    analyze,
    make_chart_spec,
    verify_answer_draft,
    write_answer_draft,
)
from langchain_covidinsight_project.answer_cache import (  # noqa: E402
    cache_verified_result,
    get_cached_result,
    normalize_question,
)
from langchain_covidinsight_project.crew import LangchainCovidinsightProject
from langchain_covidinsight_project.fixture_metadata import FIXTURE_COUNTRIES
from langchain_covidinsight_project.fixture_repository import (
    FixtureRepository,
    RepositoryError,
)
from langchain_covidinsight_project.langchain_tools import get_covidinsight_catalog
from langchain_covidinsight_project.schemas import (
    ANALYSIS_PLAN_PARSER,
    ANSWER_DRAFT_PARSER,
    PANDAS_REVIEW_PARSER,
    SQL_QUERY_PARSER,
    VERIFICATION_REVIEW_PARSER,
    VISUALIZATION_REVIEW_PARSER,
    AnalysisPlan,
    SQLQuery,
    WorkflowResult,
)
from langchain_covidinsight_project.sql_guard import (
    CONTINENTS,
    FIXTURE_END_DATE,
    FIXTURE_START_DATE,
    SQLValidationError,
    expected_sql_query,
    validate_sql,
)


def _question_inputs(question: str, conversation_context: str = "") -> dict[str, str]:
    catalog = json.loads(get_covidinsight_catalog.invoke({}))
    definitions = catalog["metric_definitions"]
    return {
        "question": question,
        "analysis_plan_format": ANALYSIS_PLAN_PARSER.get_format_instructions(),
        "sql_query_format": SQL_QUERY_PARSER.get_format_instructions(),
        "metric_definition_version": definitions["version"],
        "metric_definitions": json.dumps(definitions["metrics"], sort_keys=True),
        "fixture_countries": catalog["countries"],
        "fixture_continents": catalog["continents"],
        "fixture_start_date": FIXTURE_START_DATE,
        "fixture_end_date": FIXTURE_END_DATE,
        "conversation_context": conversation_context or "No prior turns.",
    }


def _task_parse(output, parser, name):
    try:
        if getattr(output, "pydantic", None) is not None:
            return output.pydantic
        return parser.parse(output.raw)
    except (OutputParserException, AttributeError, ValueError) as exc:
        raise ValueError(f"CrewAI {name} output did not match its typed contract.") from exc


def _local_plan(question: str, conversation_context: str = "") -> AnalysisPlan:
    """Offline deterministic planner used when provider credentials are absent."""

    text = question.casefold()
    combined_text = f"{text} {conversation_context.casefold()}"
    country = next((name for name in FIXTURE_COUNTRIES if re.search(rf"\b{re.escape(name.casefold())}\b", text)), None)
    continent = next((name for name in CONTINENTS if re.search(rf"\b{re.escape(name.casefold())}\b", text)), None)
    if continent is None and re.search(r"\b(now|only|just|filter)\b", text):
        continent = next((name for name in CONTINENTS if re.search(rf"\b{re.escape(name.casefold())}\b", combined_text)), None)
    dates = []
    for raw in re.findall(r"\b\d{4}-\d{2}-\d{2}\b", question):
        try:
            dates.append(date.fromisoformat(raw))
        except ValueError:
            pass
    if re.search(r"\b(top\s*(10|ten)|top ten|rank(?:ing)?)\b", combined_text):
        metric = "top_10_cases_per_population"
        if "case" not in combined_text and "infection" not in combined_text:
            metric = "unsupported"
    elif re.search(r"average.*death|death.*per day|daily death", combined_text):
        metric = "average_deaths_per_day"
    elif re.search(r"death percentage|case fatality|fatality rate|deaths?\s*/\s*cases", combined_text):
        metric = "death_percentage"
    elif re.search(r"infection rate|cases per population|infection per population", combined_text):
        metric = "infection_rate"
    else:
        metric = "unsupported"

    group_by_continent = metric == "average_deaths_per_day" and country is None and bool(
        continent or re.search(r"\b(continent|continents|by continent)\b", combined_text)
    )
    filters = {"continent": continent} if continent and metric in {"top_10_cases_per_population", "average_deaths_per_day"} else {}
    required_country = metric != "top_10_cases_per_population" and not group_by_continent
    ambiguities: list[str] = []
    clarification = None
    if metric == "unsupported":
        clarification = "Ask about death percentage, infection rate, average deaths per day, or top 10 by cases per population."
    elif required_country and country is None:
        clarification = "Which fictional fixture country should I analyze? Available: " + ", ".join(FIXTURE_COUNTRIES)
    if metric == "average_deaths_per_day" and not dates:
        ambiguities.append(f"No dates given; using the full fixture window {FIXTURE_START_DATE} to {FIXTURE_END_DATE}.")
    if len(dates) > 1 and dates[0] > dates[1]:
        clarification = "The start date is after the end date; please provide a valid date range."
    if required_country and country is None and re.search(r"\bindia\b", text):
        clarification = "This demo contains fictional countries only, not India. Choose a listed fixture country or provide a real Covid data source."
    return AnalysisPlan(
        metric=metric,
        country=country,
        grouping=["continent"] if group_by_continent else [],
        filters=filters,
        start_date=(dates[0] if len(dates) > 1 else
                    date.fromisoformat(FIXTURE_START_DATE) if metric == "average_deaths_per_day" else None),
        end_date=dates[-1] if dates else date.fromisoformat(FIXTURE_END_DATE),
        chart_intent="yes" if re.search(r"\b(chart|plot|graph|visuali[sz]e)\b", text) else "unspecified",
        ambiguities=ambiguities,
        needs_clarification=clarification is not None,
        clarification_question=clarification,
    )


def _has_provider_credentials() -> bool:
    model = os.getenv("MODEL", "")
    if not model:
        return bool(os.getenv("GROQ_API_KEY") or os.getenv("OPENAI_API_KEY"))
    if model.startswith("groq/"):
        return bool(os.getenv("GROQ_API_KEY"))
    if model.startswith("openai/") or not model:
        return bool(os.getenv("OPENAI_API_KEY"))
    return bool(os.getenv("GROQ_API_KEY") or os.getenv("OPENAI_API_KEY"))


def crewai_is_enabled() -> bool:
    """Whether configured provider credentials will activate the CrewAI agents."""

    return _has_provider_credentials()


def plan_and_propose_sql(question: str, conversation_context: str = "") -> tuple[AnalysisPlan, SQLQuery | None]:
    """Use CrewAI agents when configured, with a documented offline fallback."""

    if _has_provider_credentials():
        crew_output = LangchainCovidinsightProject().crew().kickoff(
            inputs=_question_inputs(question, conversation_context)
        )
        plan = _task_parse(crew_output.tasks_output[0], ANALYSIS_PLAN_PARSER, "planner")
        if plan.needs_clarification:
            return plan, None
        proposal = _task_parse(crew_output.tasks_output[1], SQL_QUERY_PARSER, "SQL analyst")
        return plan, proposal

    plan = _local_plan(question, conversation_context)
    if plan.needs_clarification:
        return plan, None
    return plan, expected_sql_query(plan)


def _run_reporting_agents(query_result, analysis_result, chart_spec, canonical_draft, plan):
    """Run the four specialist CrewAI agents and retain only validated outputs."""

    if not _has_provider_credentials():
        return canonical_draft, chart_spec, {}

    inputs = {
        "query_result_summary": json.dumps({
            "source_row_count": len(query_result.rows),
            "analysis_row_count": len(analysis_result.rows),
            "metric_id": analysis_result.metric_id,
            "grouping": plan.grouping,
            "truncated": query_result.truncated,
            "quality_counts": analysis_result.quality_counts,
            "quality_notes": analysis_result.quality_notes,
        }, sort_keys=True),
        "analysis_summary": json.dumps({
            "metric_id": analysis_result.metric_id,
            "title": analysis_result.title,
            "unit": analysis_result.unit,
            "headline_value": analysis_result.headline_value,
            "headline_label": analysis_result.headline_label,
            "rows": analysis_result.rows,
            "quality_counts": analysis_result.quality_counts,
            "quality_notes": analysis_result.quality_notes,
            "assumptions": analysis_result.assumptions,
        }, sort_keys=True),
        "chart_spec_summary": json.dumps({
            "chart_type": chart_spec.chart_type,
            "title": chart_spec.title,
            "x_field": chart_spec.x_field,
            "y_field": chart_spec.y_field,
            "unit": chart_spec.unit,
            "rationale": chart_spec.rationale,
        }, sort_keys=True) if chart_spec else "null",
        "canonical_answer": canonical_draft.answer,
        "canonical_answer_draft": canonical_draft.model_dump_json(),
        "pandas_review_format": PANDAS_REVIEW_PARSER.get_format_instructions(),
        "visualization_review_format": VISUALIZATION_REVIEW_PARSER.get_format_instructions(),
        "answer_draft_format": ANSWER_DRAFT_PARSER.get_format_instructions(),
        "verification_review_format": VERIFICATION_REVIEW_PARSER.get_format_instructions(),
    }
    crew_output = LangchainCovidinsightProject().reporting_crew().kickoff(inputs=inputs)
    pandas_review = _task_parse(crew_output.tasks_output[0], PANDAS_REVIEW_PARSER, "Pandas Analyst")
    visualization_review = _task_parse(
        crew_output.tasks_output[1], VISUALIZATION_REVIEW_PARSER, "Visualisation Agent"
    )
    writer_draft = _task_parse(crew_output.tasks_output[2], ANSWER_DRAFT_PARSER, "Insight Writer")
    verifier_review = _task_parse(
        crew_output.tasks_output[3], VERIFICATION_REVIEW_PARSER, "Verifier"
    )

    reviews = {
        "Pandas Analyst": pandas_review.model_dump(mode="json"),
        "Visualisation Agent": visualization_review.model_dump(mode="json"),
        "Insight Writer": writer_draft.model_dump(mode="json"),
        "Verifier": verifier_review.model_dump(mode="json"),
    }

    # Validate each count against its own deterministic stage. Filtering,
    # aggregation and ranking make equal source/result counts uncommon.
    reviews["Pandas Analyst"]["accepted"] = pandas_review_is_accepted(
        pandas_review,
        expected_metric_id=analysis_result.metric_id,
        source_row_count=len(query_result.rows),
        analysis_row_count=len(analysis_result.rows),
    )

    chart_matches = (
        chart_spec is None and not visualization_review.render_chart
    ) or (
        chart_spec is not None
        and visualization_review.render_chart
        and visualization_review.chart_type == chart_spec.chart_type
        and visualization_review.x_field == chart_spec.x_field
        and visualization_review.y_field == chart_spec.y_field
    )
    reviews["Visualisation Agent"]["accepted"] = chart_matches
    accepted_chart = chart_spec

    normalized_writer_answer = re.sub(r"\.{2,}\s*$", ".", writer_draft.answer.rstrip())
    writer_matches = (
        normalized_writer_answer == canonical_draft.answer
        and writer_draft.metric_id == canonical_draft.metric_id
        and writer_draft.value == canonical_draft.value
        and writer_draft.query_id == canonical_draft.query_id
        and writer_draft.caveats == canonical_draft.caveats
    )
    if writer_matches:
        # Keep the final draft byte-for-byte aligned with the code-owned answer.
        writer_draft = writer_draft.model_copy(update={"answer": canonical_draft.answer})
    verifier_accepts = (
        verifier_review.passed
        and verifier_review.metric_id == analysis_result.metric_id
        and verifier_review.checked_value == canonical_draft.value
        and not verifier_review.issues
    )
    reviews["Insight Writer"]["accepted"] = writer_matches and verifier_accepts
    reviews["Verifier"]["accepted"] = verifier_accepts
    accepted_draft = writer_draft if writer_matches and verifier_accepts else canonical_draft
    return accepted_draft, accepted_chart, reviews


def run_workflow(question: str, conversation_context: str = "") -> WorkflowResult:
    """Run cache-miss workflow through CrewAI, the SQL gate, Pandas and verifier."""

    if not question.strip():
        raise ValueError("Question cannot be empty.")
    plan, proposal = plan_and_propose_sql(question, conversation_context)
    agent_reviews = {}
    if _has_provider_credentials():
        agent_reviews = {
            "Question Planner": {
                "accepted": not plan.needs_clarification,
                "output": plan.model_dump(mode="json"),
            },
            "SQL Analyst": {
                "accepted": proposal is not None,
                "output": proposal.model_dump(mode="json") if proposal else None,
            },
        }
    if plan.needs_clarification:
        return WorkflowResult(plan=plan, clarification=plan.clarification_question,
                              agent_reviews=agent_reviews)
    if proposal is None:
        return WorkflowResult(plan=plan, clarification="The SQL Analyst did not return a query.",
                              agent_reviews=agent_reviews)
    try:
        validated = validate_sql(plan, proposal)
    except SQLValidationError as exc:
        if "SQL Analyst" in agent_reviews:
            agent_reviews["SQL Analyst"]["accepted"] = False
        return WorkflowResult(plan=plan, sql_proposal=proposal, rejection=str(exc),
                              agent_reviews=agent_reviews)

    try:
        query_result = FixtureRepository().execute(validated)
        result = analyze(query_result, plan)
        canonical_draft = write_answer_draft(result, query_result.query_id)
        chart = make_chart_spec(result, plan)
        try:
            draft, chart, specialist_reviews = _run_reporting_agents(
                query_result, result, chart, canonical_draft, plan
            )
            agent_reviews.update(specialist_reviews)
        except Exception:
            # A specialist LLM outage cannot invalidate the trusted computation.
            # Keep the deterministic chart/answer and make the fallback visible.
            draft = canonical_draft
            agent_reviews.update({
                "status": {"accepted": False,
                           "reason": "CrewAI specialist review did not complete; deterministic outputs retained."}
            })
        verified = verify_answer_draft(result, draft, query_result, plan)
    except (RepositoryError, AnalysisError, VerificationError) as exc:
        return WorkflowResult(
            plan=plan, sql_proposal=proposal, validated_sql=validated,
            rejection=f"Workflow stopped safely: {exc}",
        )
    return WorkflowResult(
        plan=plan,
        sql_proposal=proposal,
        validated_sql=validated,
        query_result=query_result,
        analysis_result=result,
        chart_spec=chart,
        answer_draft=draft,
        verified_answer=verified,
        agent_reviews=agent_reviews,
    )


def answer_question(question: str) -> tuple[WorkflowResult, bool]:
    """Return a cache hit or compute and cache a verified workflow result."""

    cached = get_cached_result(question)
    if cached is not None:
        return cached, True
    result = run_workflow(question)
    cache_verified_result(question, result)
    return result, False


def main():
    question = input("Ask CovidInsight (synthetic fixture): ").strip()
    result, hit = answer_question(question)
    print(f"Cache: {'HIT' if hit else 'MISS'} — normalized question")
    if result.clarification:
        print("Clarification:", result.clarification)
        return result
    if result.rejection:
        print("SQL guard: REJECTED —", result.rejection)
        return result
    if result.validated_sql:
        print("SQL shown to user:\n", result.validated_sql.sql)
        print("Bound parameters:", result.validated_sql.parameters)
    if result.verified_answer:
        print("\nVerified answer:\n", result.verified_answer.model_dump_json(indent=2))
    if result.analysis_result:
        print("\nQuality notes:", result.analysis_result.quality_notes)
    return result


def run():
    """Run the interactive command-line copilot."""
    main()


def train():
    question = input("Training question: ").strip()
    LangchainCovidinsightProject().crew().train(
        n_iterations=int(sys.argv[1]), filename=sys.argv[2], inputs=_question_inputs(question)
    )


def replay():
    LangchainCovidinsightProject().crew().replay(task_id=sys.argv[1])


def test():
    question = input("Evaluation question: ").strip()
    LangchainCovidinsightProject().crew().test(
        n_iterations=int(sys.argv[1]), eval_llm=sys.argv[2], inputs=_question_inputs(question)
    )


def run_with_trigger():
    if len(sys.argv) < 2:
        raise ValueError("A trigger payload is required.")
    payload = json.loads(sys.argv[1])
    return answer_question(str(payload.get("question", "")))[0]
