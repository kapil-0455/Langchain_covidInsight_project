"""Single source of truth for displayed formulas and deterministic verification."""

from __future__ import annotations

import math

METRIC_DEFINITION_VERSION = "2.1.0"
METRIC_DEFINITIONS = {
    "death_percentage": {
        "name": "Death percentage",
        "formula": "cumulative deaths / cumulative cases * 100",
        "unit": "%",
        "requires": ["cases", "deaths", "country"],
    },
    "infection_rate": {
        "name": "Infection rate per population",
        "formula": "cumulative cases / population * 100",
        "unit": "% of population",
        "requires": ["cases", "population", "country"],
    },
    "average_deaths_per_day": {
        "name": "Average deaths per day",
        "formula": "(end cumulative deaths - start cumulative deaths) / elapsed calendar days",
        "unit": "deaths/day",
        "requires": ["deaths", "start_date", "end_date"],
        "grouping": "one country or continent",
    },
    "top_10_cases_per_population": {
        "name": "Top 10 by cases per population",
        "formula": "cumulative cases / population * 100; countries only, descending; optional continent filter",
        "unit": "% of population",
        "requires": ["cases", "population", "end_date"],
    },
}


def calculate_metric(
    metric_id: str,
    *,
    cases: float | None = None,
    deaths: float | None = None,
    population: float | None = None,
    deaths_delta: float | None = None,
    elapsed_days: float | None = None,
) -> float | None:
    """Compute a metric from its canonical definition; return None when undefined."""

    if metric_id == "death_percentage":
        if cases is None or deaths is None or cases <= 0 or deaths < 0:
            return None
        return deaths / cases * 100
    if metric_id in {"infection_rate", "top_10_cases_per_population"}:
        if cases is None or population is None or population <= 0 or cases < 0:
            return None
        return cases / population * 100
    if metric_id == "average_deaths_per_day":
        if deaths_delta is None or elapsed_days is None or elapsed_days <= 0 or deaths_delta < 0:
            return None
        return deaths_delta / elapsed_days
    raise ValueError(f"Unsupported metric: {metric_id}")


def values_match(metric_id: str, actual: float | None, expected: float | None) -> bool:
    if actual is None or expected is None:
        return actual is expected
    return math.isclose(actual, expected, rel_tol=0, abs_tol=1e-9)
