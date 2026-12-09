# Implementation notes

This note follows [`ARCHITECTURE.md`](../ARCHITECTURE.md) and its supplied workflow diagram.

## Executed workflow

The Streamlit UI and CLI use the same `run_workflow` function. Before planning, the UI checks the normalized-question cache. Cache writes happen only after a `VerifiedAnswer` exists. The dataset content hash and canonical metric version participate in cache freshness.

With provider credentials, the planning Crew runs Question Planner and SQL Analyst. After the SQL gate and deterministic Pandas analysis, a specialist Crew runs Pandas Analyst, Visualisation Agent, Insight Writer, and Verifier. All six PDF roles are actual CrewAI agents with their own tasks and typed outputs. Without credentials, deterministic local planning produces the same `AnalysisPlan` and application-owned SQL template, and the specialist review crew is skipped. LangChain metadata tools provide the shared catalog/formulas; LangChain also supplies per-session conversation memory and Pydantic parsers for each task output.

After SQL validation, the fixture adapter executes a parameterized SELECT with query-only mode, a 500-row limit and a two-second timeout. Pandas performs cleanup and metric calculation before the Pandas Analyst reviews those results. The Visualisation Agent may accept only the application-built `ChartSpec`. The Insight Writer must preserve the deterministic answer, and the Verifier reviews it. The code-owned verifier then recomputes from `QueryResult` before the answer is returned or cached. Inconsistent agent outputs fall back to deterministic artifacts.

## Chart path

Charts are omitted for a one-value country result unless the user asks for one. The top-ten ranking and continent comparison have useful default charts. `ChartSpec` includes the analyzed rows, field names, rationale and a standalone Matplotlib/Seaborn recipe. The UI renders only the fixed chart recipe and shows the reproducible code; model-generated code is never executed.

## Fixture

`scripts/generate_synthetic_data.py` deterministically creates fictional country rows and World/continent aggregates. Quality edge cases are included intentionally: duplicate country/date key, missing population, and zero population. The fixture must not be described as real Covid evidence.

## Choice and trade-off

**Choice:** CrewAI runs all six PDF roles in two sequential stages; LangChain supplies tools, memory and structured output.

**Reasons:** specialist prompts clarify separate jobs; shared read-only tools expose one metric/catalog source; typed hand-offs and deterministic computation make failures inspectable.

**Trade-off:** six provider calls increase latency and cost, and two frameworks require compatibility work. Code still controls database authority, canonical arithmetic, plot rendering, and final verification.
