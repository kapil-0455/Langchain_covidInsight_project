"""Pandas cleaning, canonical metric calculations, chart specs, and verification."""

from __future__ import annotations

from datetime import date
import math

import pandas as pd

from .metric_definitions import (
    METRIC_DEFINITION_VERSION,
    METRIC_DEFINITIONS,
    calculate_metric,
    values_match,
)
from .schemas import AnalysisPlan, AnalysisResult, AnswerDraft, ChartSpec, QueryResult, VerifiedAnswer
from .sql_guard import FIXTURE_END_DATE, FIXTURE_START_DATE

AGGREGATE_NAMES = {
    "world", "africa", "asia", "europe", "north america", "south america",
    "oceania", "northland", "eastreach", "westhaven", "southcape",
}


class AnalysisError(ValueError):
    """The bounded query result cannot support the requested metric."""


class VerificationError(ValueError):
    """The answer does not match a fresh deterministic recomputation."""


def _clean_rows(result: QueryResult, plan: AnalysisPlan) -> tuple[pd.DataFrame, dict[str, int], list[str]]:
    frame = pd.DataFrame(result.rows, columns=result.columns)
    required = {"country", "date", "cases", "deaths", "population"}
    missing = required - set(frame.columns)
    if missing:
        raise AnalysisError(f"Query result missing columns: {', '.join(sorted(missing))}.")
    counts = {"aggregate_rows": 0, "duplicate_rows": 0, "missing_population_rows": 0,
              "nonpositive_population_rows": 0, "invalid_count_rows": 0}
    notes: list[str] = []
    frame["country"] = frame["country"].fillna("").astype(str).str.strip()
    aggregate_mask = frame["country"].str.casefold().isin(AGGREGATE_NAMES)
    if plan.grouping == ["continent"]:
        world_mask = frame["country"].str.casefold().eq("world")
        counts["aggregate_rows"] = int(world_mask.sum())
        frame = frame.loc[aggregate_mask & ~world_mask].copy()
        if counts["aggregate_rows"]:
            notes.append(f"Excluded {counts['aggregate_rows']} World rows; retained continent aggregates for grouped analysis.")
    else:
        counts["aggregate_rows"] = int(aggregate_mask.sum())
        frame = frame.loc[~aggregate_mask].copy()
        if counts["aggregate_rows"]:
            notes.append(f"Excluded {counts['aggregate_rows']} World/continent aggregate rows from country-level results.")

    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    for name in ("cases", "deaths", "population"):
        frame[name] = pd.to_numeric(frame[name], errors="coerce")
    duplicate_mask = frame.duplicated(subset=["country", "date"], keep="last")
    counts["duplicate_rows"] = int(duplicate_mask.sum())
    frame = frame.loc[~duplicate_mask].copy()
    if counts["duplicate_rows"]:
        notes.append(f"Removed {counts['duplicate_rows']} duplicate country/date rows; kept the last source row.")

    counts["missing_population_rows"] = int(frame["population"].isna().sum())
    counts["nonpositive_population_rows"] = int((frame["population"].fillna(0) <= 0).sum() - counts["missing_population_rows"])
    if counts["missing_population_rows"]:
        notes.append(f"{counts['missing_population_rows']} rows have missing population; population metrics are unavailable for them.")
    if counts["nonpositive_population_rows"]:
        notes.append(f"{counts['nonpositive_population_rows']} rows have zero or negative population and were excluded from population rates.")

    invalid = frame["cases"].isna() | frame["deaths"].isna() | (frame["cases"] < 0) | (frame["deaths"] < 0)
    counts["invalid_count_rows"] = int(invalid.sum())
    frame = frame.loc[~invalid].copy()
    if counts["invalid_count_rows"]:
        notes.append(f"Excluded {counts['invalid_count_rows']} rows with missing or negative case/death counts.")
    return frame, counts, notes


def analyze(result: QueryResult, plan: AnalysisPlan) -> AnalysisResult:
    if plan.metric not in METRIC_DEFINITIONS:
        raise AnalysisError("Unsupported metric requested.")
    frame, counts, notes = _clean_rows(result, plan)
    metric = plan.metric
    definition = METRIC_DEFINITIONS[metric]
    assumptions = [
        "All source rows are synthetic and describe fictional countries.",
        "Cases and deaths are cumulative snapshots.",
        f"Metric formula is version {METRIC_DEFINITION_VERSION}: {definition['formula']}.",
    ]
    if metric == "average_deaths_per_day" and not (plan.start_date and plan.end_date):
        used_start = plan.start_date.isoformat() if plan.start_date else FIXTURE_START_DATE
        used_end = plan.end_date.isoformat() if plan.end_date else FIXTURE_END_DATE
        assumptions.append(
            f"A missing date boundary defaulted to {used_start} through {used_end}."
        )
    cutoff = pd.Timestamp(plan.end_date or date.fromisoformat(FIXTURE_END_DATE))
    frame = frame.loc[frame["date"] <= cutoff].copy()
    if frame.empty:
        return AnalysisResult(metric_id=metric, title=definition["name"], unit=definition["unit"],
                              assumptions=assumptions, quality_notes=notes + ["No rows matched the requested filters."],
                              quality_counts=counts)

    if metric == "average_deaths_per_day":
        start = pd.Timestamp(plan.start_date or date.fromisoformat(FIXTURE_START_DATE))
        if plan.grouping == ["continent"]:
            rows = []
            for continent, group in frame.groupby("country", sort=True):
                subset = group.loc[group["date"] >= start].sort_values("date")
                if subset["date"].nunique() < 2:
                    continue
                first, last = subset.iloc[0], subset.iloc[-1]
                elapsed = int((last["date"] - first["date"]).days)
                delta = float(last["deaths"] - first["deaths"])
                value = calculate_metric(metric, deaths_delta=delta, elapsed_days=elapsed)
                rows.append({"continent": str(continent), "start_date": first["date"].date().isoformat(),
                             "end_date": last["date"].date().isoformat(), "deaths_delta": delta,
                             "elapsed_days": elapsed, "value": value})
            if not rows:
                notes.append("At least two dated snapshots are required per continent.")
            return AnalysisResult(metric_id=metric, title=definition["name"], unit=definition["unit"],
                                  headline_value=None, headline_label="continent", rows=rows,
                                  assumptions=assumptions, quality_notes=notes, quality_counts=counts)
        if not plan.country:
            raise AnalysisError("Average deaths per day requires one fictional fixture country.")
        subset = frame.loc[frame["country"].str.casefold() == plan.country.casefold()]
        subset = subset.loc[subset["date"] >= start].sort_values("date")
        if subset.empty or subset["date"].nunique() < 2:
            notes.append("At least two dated snapshots are required to calculate a daily average.")
            return AnalysisResult(metric_id=metric, title=definition["name"], unit=definition["unit"],
                                  assumptions=assumptions, quality_notes=notes, quality_counts=counts)
        first, last = subset.iloc[0], subset.iloc[-1]
        elapsed = int((last["date"] - first["date"]).days)
        delta = float(last["deaths"] - first["deaths"])
        value = calculate_metric(metric, deaths_delta=delta, elapsed_days=elapsed)
        rows = [{"country": str(last["country"]), "start_date": first["date"].date().isoformat(),
                 "end_date": last["date"].date().isoformat(), "start_deaths": float(first["deaths"]),
                 "end_deaths": float(last["deaths"]), "deaths_delta": delta,
                 "elapsed_days": elapsed, "value": value}]
        headline = value
        label = f"{last['country']} · {elapsed} elapsed days"
    elif metric == "top_10_cases_per_population":
        valid = frame.loc[frame["population"].fillna(0) > 0].copy()
        latest = valid.sort_values("date").groupby("country", as_index=False).tail(1)
        latest["value"] = latest.apply(
            lambda row: calculate_metric(metric, cases=float(row["cases"]), population=float(row["population"])),
            axis=1,
        )
        latest = latest.sort_values(["value", "country"], ascending=[False, True]).head(10)
        rows = [{"rank": index + 1, "country": str(row.country), "continent": str(row.continent),
                 "date": row.date.date().isoformat(), "cases": int(row.cases),
                 "population": int(row.population), "value": float(row.value)}
                for index, row in enumerate(latest.itertuples(index=False))]
        headline = rows[0]["value"] if rows else None
        label = rows[0]["country"] if rows else None
    else:
        if not plan.country:
            raise AnalysisError("Choose a country for this metric.")
        subset = frame.loc[frame["country"].str.casefold() == plan.country.casefold()].sort_values("date")
        if subset.empty:
            notes.append(f"No rows found for {plan.country} through {cutoff.date().isoformat()}.")
            return AnalysisResult(metric_id=metric, title=definition["name"], unit=definition["unit"],
                                  assumptions=assumptions, quality_notes=notes, quality_counts=counts)
        row = subset.iloc[-1]
        population = None if pd.isna(row["population"]) else float(row["population"])
        value = calculate_metric(metric, cases=float(row["cases"]), deaths=float(row["deaths"]), population=population)
        if metric == "death_percentage" and float(row["cases"]) == 0:
            notes.append("Cases are zero; death percentage is unavailable (divide-by-zero prevented).")
        elif metric == "infection_rate" and (population is None or population <= 0):
            notes.append("Population is missing or non-positive; infection rate is unavailable.")
        rows = [{"country": str(row["country"]), "date": row["date"].date().isoformat(),
                 "cases": float(row["cases"]), "deaths": float(row["deaths"]),
                 "population": population, "value": value}]
        headline = value
        label = f"{row['country']} · {row['date'].date().isoformat()}"

    if result.truncated:
        notes.append("Query row limit was reached; results may be incomplete.")
    return AnalysisResult(metric_id=metric, title=definition["name"], unit=definition["unit"],
                          headline_value=headline, headline_label=label, rows=rows,
                          assumptions=assumptions, quality_notes=notes, quality_counts=counts)


def make_chart_spec(result: AnalysisResult, plan: AnalysisPlan) -> ChartSpec | None:
    useful_by_default = result.metric_id == "top_10_cases_per_population" or plan.grouping == ["continent"]
    if plan.chart_intent == "no" or not result.rows or (plan.chart_intent == "unspecified" and not useful_by_default):
        return None
    if result.metric_id == "top_10_cases_per_population":
        chart_type, x, y = "bar", "country", "value"
        rationale = "Compare the ten highest country-level cases/population rates."
    elif plan.grouping == ["continent"]:
        chart_type, x, y = "bar", "continent", "value"
        rationale = "Compare average deaths per day across the requested continents."
    else:
        chart_type, x, y = "bar", "country", "value"
        rationale = "Show the requested country metric and its unit."
    code = (
        "import pandas as pd\nimport matplotlib.pyplot as plt\nimport seaborn as sns\n\n"
        f"rows = {result.rows!r}\n"
        "data = pd.DataFrame(rows)\n"
        "fig, ax = plt.subplots(figsize=(9, 5))\n"
        f"sns.barplot(data=data, x='{x}', y='{y}', ax=ax, color='#3977a8')\n"
        f"ax.set(title='{result.title} ({result.unit})', xlabel='{x.title()}', ylabel='{result.unit}')\n"
        "fig.tight_layout()\nplt.show()"
    )
    return ChartSpec(
        chart_type=chart_type, title=f"{result.title} ({result.unit})", x_field=x, y_field=y,
        unit=result.unit, rationale=rationale,
        plotting_code=code,
        rows=result.rows,
    )


def write_answer_draft(result: AnalysisResult, query_id: str) -> AnswerDraft:
    if result.metric_id == "average_deaths_per_day" and result.rows and result.headline_value is None:
        answer = "Average deaths per day by continent: " + "; ".join(
            f"{row['continent']} ({row['start_date']} to {row['end_date']}): {row['value']:.2f} deaths/day"
            for row in result.rows
        ) + "."
    elif not result.rows or result.headline_value is None:
        answer = f"{result.title} could not be calculated for this request."
    elif result.metric_id == "top_10_cases_per_population":
        answer = "Top countries by cases per population: " + "; ".join(
            f"{row['rank']}. {row['country']} ({row['value']:.2f}%)" for row in result.rows
        ) + "."
    elif result.metric_id == "average_deaths_per_day":
        row = result.rows[0]
        answer = (f"{row['country']} averaged {result.headline_value:.2f} deaths per day from "
                  f"{row['start_date']} through {row['end_date']} ({row['elapsed_days']} elapsed days).")
    else:
        answer = (f"{result.headline_label}: {result.headline_value:.2f}{result.unit} "
                  f"({result.rows[0]['cases']:.0f} cumulative cases, "
                  f"{result.rows[0]['deaths']:.0f} cumulative deaths).")
    return AnswerDraft(answer=answer, metric_id=result.metric_id, value=result.headline_value,
                       query_id=query_id, caveats=result.assumptions + result.quality_notes +
                       ["Synthetic demo data only; not real Covid statistics."])


def verify_answer_draft(
    result: AnalysisResult,
    draft: AnswerDraft,
    source: QueryResult,
    plan: AnalysisPlan,
) -> VerifiedAnswer:
    if draft.metric_id != result.metric_id or draft.query_id != source.query_id:
        raise VerificationError("Draft metric/query ID does not match the analysis result.")
    fresh = analyze(source, plan)
    if result.rows != fresh.rows:
        raise VerificationError("Analysis rows differ from the source's deterministic recomputation.")
    expected_draft = write_answer_draft(result, source.query_id)
    if draft.answer != expected_draft.answer:
        raise VerificationError("Draft narrative does not match the deterministic findings.")
    if "synthetic" not in source.source_label.casefold():
        raise VerificationError("This demo verifier is configured only for the synthetic fixture.")
    if "Synthetic demo data only; not real Covid statistics." not in draft.caveats:
        raise VerificationError("Draft omitted the required synthetic-data provenance caveat.")
    expected = fresh.headline_value
    if not values_match(result.metric_id, draft.value, expected):
        raise VerificationError("Draft headline value failed canonical metric recomputation.")
    if not values_match(result.metric_id, result.headline_value, expected):
        raise VerificationError("Analysis headline value failed canonical metric recomputation.")
    if result.metric_id == "top_10_cases_per_population":
        values = [float(row["value"]) for row in fresh.rows]
        if values != sorted(values, reverse=True) or len(values) > 10 or result.rows != fresh.rows:
            raise VerificationError("Top-10 rows are not correctly ranked or bounded.")
    return VerifiedAnswer(answer=draft.answer, metric_id=draft.metric_id, value=expected,
                          query_id=draft.query_id, verified=True, caveats=draft.caveats)
