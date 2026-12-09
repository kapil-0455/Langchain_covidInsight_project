"""Read-only LangChain tools made available to CrewAI agents."""

from __future__ import annotations

import json

from langchain_core.tools import tool

from .fixture_metadata import FIXTURE_CONTINENTS, FIXTURE_COUNTRIES
from .metric_definitions import METRIC_DEFINITION_VERSION, METRIC_DEFINITIONS


@tool
def get_canonical_metric_definitions() -> str:
    """Return the versioned CovidInsight formulas the plan and SQL must follow."""

    return json.dumps(
        {"version": METRIC_DEFINITION_VERSION, "metrics": METRIC_DEFINITIONS},
        sort_keys=True,
    )


@tool
def list_fixture_countries() -> str:
    """Return the fictional countries available in the synthetic demo dataset."""

    return ", ".join(FIXTURE_COUNTRIES)


@tool
def list_fixture_continents() -> str:
    """Return the continent values available in the synthetic fixture."""

    return ", ".join(FIXTURE_CONTINENTS)


@tool
def get_covidinsight_catalog() -> str:
    """Return fixture countries, continents, metric formulas, and their version."""

    return json.dumps({
        "countries": list_fixture_countries.invoke({}),
        "continents": list_fixture_continents.invoke({}),
        "metric_definitions": json.loads(get_canonical_metric_definitions.invoke({})),
    }, sort_keys=True)
