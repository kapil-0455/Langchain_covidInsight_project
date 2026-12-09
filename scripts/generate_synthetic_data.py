"""Generate the deterministic, clearly fictional CovidInsight demo dataset."""

from __future__ import annotations

import csv
import math
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "synthetic_covid_global.csv"
START = date(2020, 1, 1)
END = date(2022, 12, 28)
COUNTRIES = [
    ("Asteria", 1_200_000, 0.17, 0.021, "Asia"),
    ("Borealis", 5_400_000, 0.12, 0.018, "Europe"),
    ("Cindara", 12_000_000, 0.08, 0.024, "Asia"),
    ("Demeria", 24_000_000, 0.21, 0.016, "Africa"),
    ("Estoria", 61_000_000, 0.15, 0.028, "Europe"),
    ("Faron", 3_200_000, 0.26, 0.013, "North America"),
    ("Galvia", 9_000_000, 0.06, 0.019, "South America"),
    ("Helion", 42_000_000, 0.10, 0.022, "Oceania"),
    ("Ilyria", 780_000, 0.32, 0.012, "Asia"),
    ("Juno", 18_000_000, 0.14, 0.017, "Africa"),
    ("Kandor", 7_500_000, 0.19, 0.026, "North America"),
    ("Lunaris", 105_000_000, 0.07, 0.020, "Europe"),
    ("Missingora", 4_000_000, 0.13, 0.018, "South America"),
    ("Zerovia", 0, 0.02, 0.01, "Asia"),
]


def logistic(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def cases_at(population: int, share: float, fraction: float) -> int:
    curve = 0.42 * logistic(11 * (fraction - 0.36)) + 0.58 * logistic(10 * (fraction - 0.72))
    normalizer = 0.42 * logistic(11 * (1 - 0.36)) + 0.58 * logistic(10 * (1 - 0.72))
    return max(0, round(population * share * curve / normalizer))


def main() -> None:
    dates = []
    current = START
    while current <= END:
        dates.append(current)
        current += timedelta(days=7)
    if dates[-1] != END:
        dates.append(END)

    country_rows: list[dict[str, str | int]] = []
    for country_index, (country, population, share, fatality, continent) in enumerate(COUNTRIES):
        prior_cases = 0
        prior_deaths = 0
        for index, snapshot in enumerate(dates):
            t = index / (len(dates) - 1)
            cases = cases_at(population or 1, share, t)
            # A fictional-country variation keeps the time series distinct.
            cases = round(cases * (0.94 + (country_index % 5) * 0.03))
            cases = max(prior_cases, cases)
            deaths = max(prior_deaths, round(cases * fatality))
            row = {
                "country": country,
                "continent": continent,
                "date": snapshot.isoformat(),
                "cases": cases,
                "deaths": deaths,
                "population": "" if country == "Missingora" else population,
            }
            # One temporary gap exercises population-quality reporting.
            if country == "Asteria" and index == len(dates) // 2:
                row["population"] = ""
            country_rows.append(row)
            prior_cases, prior_deaths = cases, deaths

    aggregates: list[dict[str, str | int]] = []
    continents = sorted({continent for *_rest, continent in COUNTRIES})
    for snapshot in dates:
        day_rows = [row for row in country_rows if row["date"] == snapshot.isoformat()]
        for name, selected in [("World", day_rows)] + [
            (continent, [r for r in day_rows if r["continent"] == continent])
            for continent in continents
        ]:
            aggregates.append({
                "country": name,
                "continent": "" if name == "World" else name,
                "date": snapshot.isoformat(),
                "cases": sum(int(r["cases"]) for r in selected),
                "deaths": sum(int(r["deaths"]) for r in selected),
                "population": sum(int(r["population"] or 0) for r in selected),
            })

    # Exact duplicate natural keys are intentional so the data-quality step can
    # report and deterministically remove them.
    duplicate = dict(next(r for r in reversed(country_rows) if r["country"] == "Asteria"))
    rows = country_rows + aggregates + [duplicate]
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=["country", "date", "cases", "deaths", "population", "continent"])
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows):,} synthetic rows to {OUTPUT}")


if __name__ == "__main__":
    main()
