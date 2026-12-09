"""Fixed SQL compiler and fail-closed allow-list validator."""

from __future__ import annotations

import re

from .schemas import AnalysisPlan, SQLQuery, ValidatedSQL

FIXTURE_START_DATE = "2020-01-01"
FIXTURE_END_DATE = "2022-12-28"
ROW_LIMIT = 500
EXPECTED_COLUMNS = ["country", "date", "cases", "deaths", "population", "continent"]

CONTINENTS = ("Africa", "Asia", "Europe", "North America", "Oceania", "South America")

AVERAGE_BY_CONTINENT_SQL = (
    "WITH bounds AS (SELECT country, MIN(date) AS first_date, MAX(date) AS last_date FROM covid "
    "WHERE country IN ('Africa', 'Asia', 'Europe', 'North America', 'Oceania', 'South America') "
    "AND date >= :start_date AND date <= :end_date "
    "AND (:continent IS NULL OR lower(country) = lower(:continent)) GROUP BY country) "
    "SELECT c.country, c.date, c.cases, c.deaths, c.population, c.continent FROM covid c "
    "JOIN bounds b ON c.country = b.country AND c.date IN (b.first_date, b.last_date) "
    "ORDER BY c.country ASC, c.date ASC LIMIT 500"
)

SQL_BY_METRIC = {
    "infection_rate": (
        "SELECT country, date, cases, deaths, population, continent FROM covid "
        "WHERE lower(country) = lower(:country) AND date <= :end_date "
        "ORDER BY date DESC, rowid ASC LIMIT 500"
    ),
    "death_percentage": (
        "SELECT country, date, cases, deaths, population, continent FROM covid "
        "WHERE lower(country) = lower(:country) AND date <= :end_date "
        "ORDER BY date DESC, rowid ASC LIMIT 500"
    ),
    "average_deaths_per_day": (
        "SELECT country, date, cases, deaths, population, continent FROM covid "
        "WHERE lower(country) = lower(:country) AND date >= :start_date AND date <= :end_date "
        "ORDER BY date ASC, rowid ASC LIMIT 500"
    ),
    "top_10_cases_per_population": (
        "WITH latest AS (SELECT country, MAX(date) AS date FROM covid "
        "WHERE date <= :end_date AND (:continent IS NULL OR lower(continent) = lower(:continent)) "
        "GROUP BY country) "
        "SELECT c.country, c.date, c.cases, c.deaths, c.population, c.continent FROM covid c "
        "JOIN latest ON c.country = latest.country AND c.date = latest.date "
        "ORDER BY c.country ASC, c.rowid ASC LIMIT 500"
    ),
}


class SQLValidationError(ValueError):
    """Raised when a proposed query falls outside the approved SQL shape."""


def _expected_parameters(plan: AnalysisPlan) -> dict[str, str | None]:
    end_date = plan.end_date.isoformat() if plan.end_date else FIXTURE_END_DATE
    continent = plan.filters.get("continent")
    if plan.metric == "top_10_cases_per_population":
        return {"end_date": end_date, "continent": continent}
    if plan.metric == "average_deaths_per_day" and "continent" in plan.grouping:
        return {"start_date": plan.start_date.isoformat() if plan.start_date else FIXTURE_START_DATE,
                "end_date": end_date, "continent": continent}
    if not plan.country:
        raise SQLValidationError("Choose a fictional fixture country for this metric.")
    if plan.metric == "average_deaths_per_day":
        return {
            "country": plan.country.strip(),
            "start_date": plan.start_date.isoformat() if plan.start_date else FIXTURE_START_DATE,
            "end_date": end_date,
        }
    return {"country": plan.country.strip(), "end_date": end_date}


def expected_sql_query(plan: AnalysisPlan) -> SQLQuery:
    """Build the only allowed SQL proposal for a valid plan."""

    if plan.metric not in SQL_BY_METRIC:
        raise SQLValidationError("This metric does not have an approved query.")
    sql = (AVERAGE_BY_CONTINENT_SQL if plan.metric == "average_deaths_per_day" and "continent" in plan.grouping
           else SQL_BY_METRIC[plan.metric])
    return SQLQuery(
        sql=sql,
        parameters=_expected_parameters(plan),
        metric_id=plan.metric,
        expected_columns=EXPECTED_COLUMNS,
    )


def _normalize_sql(sql: str) -> str:
    normalized = " ".join(sql.split()).casefold()
    # CrewAI may pretty-print the approved statement with whitespace around
    # SQL punctuation. Whitespace is insignificant there, so compare tokens
    # after removing it around parentheses and commas.
    return re.sub(r"\s*([(),])\s*", r"\1", normalized)


def validate_sql(plan: AnalysisPlan, proposal: SQLQuery) -> ValidatedSQL:
    """Compare an agent proposal to a code-owned exact SQL template."""

    if plan.needs_clarification:
        raise SQLValidationError("The plan needs clarification first.")
    if plan.comparison:
        raise SQLValidationError("Comparisons are not supported in this release.")
    if plan.metric not in SQL_BY_METRIC or proposal.metric_id != plan.metric:
        raise SQLValidationError("The proposed metric is unsupported or mismatched.")
    grouped_average = plan.metric == "average_deaths_per_day" and plan.grouping == ["continent"]
    if plan.metric not in {"top_10_cases_per_population"} and not grouped_average and not plan.country:
        raise SQLValidationError("A country is required for this metric.")
    if plan.start_date and plan.end_date and plan.start_date > plan.end_date:
        raise SQLValidationError("Start date must be on or before end date.")
    if plan.metric == "average_deaths_per_day" and plan.grouping not in ([], ["continent"]):
        raise SQLValidationError("Average deaths per day supports one country or grouping by continent.")
    if plan.metric != "average_deaths_per_day" and plan.grouping:
        raise SQLValidationError("This metric does not support grouping in the current release.")
    if plan.metric == "average_deaths_per_day" and "continent" in plan.grouping and plan.country:
        raise SQLValidationError("Choose a country or continent grouping, not both.")
    if "continent" in plan.filters and plan.filters["continent"].casefold() not in {c.casefold() for c in CONTINENTS}:
        raise SQLValidationError("The continent filter is not in the fixture allow-list.")
    if plan.metric == "top_10_cases_per_population" and plan.country:
        raise SQLValidationError("Top 10 ranking is global; remove the country filter.")
    if plan.filters.keys() - {"continent"}:
        raise SQLValidationError("Only the continent filter is supported.")
    if plan.filters and not (plan.metric == "top_10_cases_per_population" or grouped_average):
        raise SQLValidationError("A continent filter is supported for rankings or continent-grouped averages only.")

    expected = expected_sql_query(plan)
    if proposal.sql is None or _normalize_sql(proposal.sql) != _normalize_sql(expected.sql or ""):
        raise SQLValidationError("SQL did not match the parser/allow-list-approved statement.")
    if proposal.parameters != expected.parameters:
        raise SQLValidationError("Bound parameters do not exactly match the validated plan.")
    if proposal.expected_columns != EXPECTED_COLUMNS:
        raise SQLValidationError("The expected columns do not match the approved schema.")

    # Application-owned constants are returned; no model-provided SQL executes.
    return ValidatedSQL(
        sql=expected.sql or "",
        parameters=expected.parameters,
        metric_id=plan.metric,
        expected_columns=EXPECTED_COLUMNS,
    )
