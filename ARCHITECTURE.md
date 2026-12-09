# CovidInsight: CrewAI agents with LangChain tools.

## Goal

Convert a plain English public health question into a safely validated, reproducible Covid data analysis, with an optional chart and a verified answer. The current source is a deterministic synthetic fixture made from fictional countries; no result is a real Covid statistic.

## Reference workflow

![CovidInsight CrewAI workflow](docs/CovidInsight_CrewAI_Workflow.svg)

The checked-in diagram is the workflow source of truth. The steps below describe the same path in code terms.

1. **Question and cache:** normalize the question and look up a previously verified answer. A hit returns it immediately. A miss continues to planning. The key is the normalized question; context-dependent follow-ups combine it with the prior root question before normalization. Dataset content hash, metric-definition version, and workflow version invalidate stale entries.
2. **Plan and SQL proposal:** the CrewAI Question Planner produces `AnalysisPlan`; the CrewAI SQL Analyst produces `SQLQuery` with bound parameters. LangChain gives both agents canonical metric and fixture metadata tools. Conversation context is LangChain message memory and only helps interpret follow-ups.
3. **Guard and query:** fixed code checks the exact SQL allow-list and parameter set. It rejects anything outside the approved single-query shapes. The approved SQL and bound parameters are shown before execution. The SQLite fixture is put into query-only mode; execution has a 500-row cap and a two-second progress timeout.
4. **Analyze and answer:** deterministic Pandas code removes World/continent aggregates for country-level results, deduplicates country/date rows, records missing/non-positive populations and invalid counts, and prevents division by zero. The CrewAI Pandas Analyst reviews that typed result and its quality handling. A deterministic `ChartSpec` is reviewed by the CrewAI Visualisation Agent and rendered only by fixed Matplotlib/Seaborn code. The CrewAI Insight Writer produces `AnswerDraft`; the CrewAI Verifier reviews it. Finally, application code independently recomputes the metric and returns `VerifiedAnswer` only when values and caveats agree. Only verified results are cached.

## Framework choice

- **CrewAI:** six agents and six tasks: Question Planner, SQL Analyst, Pandas Analyst, Visualisation Agent, Insight Writer, and Verifier. A planning crew runs before the data gate; a specialist crew runs after deterministic analysis.
- **LangChain:** read-only catalog/metric tools called by the application before planning, conversation memory, and Pydantic parsers for the CrewAI task results.
- **Fixed application code:** SQL safety and execution, canonical Pandas cleaning and aggregation, chart construction/rendering, canonical answer fallback, final independent verification, and cache policy.

**Choice:** implement all six roles as CrewAI agents to match the PDF workflow, and use LangChain for metadata tools, memory, and typed output. The app calls LangChain tools and passes their shared results to CrewAI; LangChain parses each typed task output. Data-changing and safety-critical actions remain deterministic application code.

**Reasons:** (1) all six named PDF roles are visible as actual CrewAI agents/tasks; (2) role-specific typed hand-offs make each stage reviewable; (3) deterministic SQL, arithmetic, chart rendering, and final verification keep model output outside the trusted data boundary.

**Trade-off:** the four downstream specialist agents add provider calls, latency, and cost. If their review output is invalid, the application retains deterministic chart/answer artifacts. The offline path avoids all provider calls. No agent executes SQL or is trusted to certify its own answer.

## Typed hand-offs

| Step | Contract | Producer → consumer |
|---|---|---|
| Question | `UserQuestion` (plain text + conversation context) | UI → planner |
| Plan | `AnalysisPlan` | Question Planner → SQL Analyst and application |
| Proposal | `SQLQuery` (SQL text and bound parameters kept separate) | SQL Analyst → SQL guard |
| Gate | `ValidatedSQL` or rejection reason | Fixed SQL guard → repository |
| Read | `QueryResult` (rows, columns, query ID, timing, source) | Read-only repository → Pandas analysis and Pandas Analyst |
| Analyze | `AnalysisResult` (rows, assumptions, quality notes/counts) | Deterministic Pandas → Pandas Analyst, Visualization Agent, Insight Writer, Verifier |
| Analyst review | `PandasReview` (metric, row counts, checks, issues) | Pandas Analyst → application gate |
| Optional chart | `ChartSpec` (type, fields, rationale, rows, reproducible code) | Application → Visualisation Agent → application renderer |
| Chart review | `VisualizationReview` (render choice, chart type and fields) | Visualisation Agent → application chart gate |
| Draft | `AnswerDraft` | Insight Writer → Verifier and deterministic verifier |
| Agent review | `VerificationReview` (pass/fail, metric, checked value, issues) | Verifier → deterministic verifier |
| Final | `VerifiedAnswer` | Deterministic verifier → user and cache |

## Canonical metrics

`src/langchain_covidinsight_project/metric_definitions.py` is the single versioned formula source given to the SQL agent and used by calculations and the Verifier.

| Metric | Definition |
|---|---|
| Death percentage | cumulative deaths / cumulative cases × 100 |
| Infection rate per population | cumulative cases / population × 100 |
| Average deaths per day | (end cumulative deaths − start cumulative deaths) / elapsed calendar days; one country or by continent |
| Top 10 by cases per population | country-level cases / population × 100, descending; optional continent filter |

A zero denominator, missing/non-positive population, negative counts, or too few dated snapshots makes the affected metric unavailable; the system does not substitute zero.

## SQL and data-quality controls

- Exact normalized allow-listed statements are the SQL parser/allow-list check. The agent's proposal is never sent directly to SQLite.
- Values use named bound parameters; DDL/DML, altered statements, extra filters, and mismatched parameters are rejected.
- The fixture connection enables SQLite `query_only`; the 500-row cap and two-second statement timeout bound work. A future PostgreSQL adapter must use a database read-only role too.
- `QueryResult` records the executed SQL's result columns, rows, query ID, duration, and truncation status; the UI exposes the validated query and parameters.
- Country analysis removes `World` and continent aggregate rows. Continent-level average-death analysis deliberately keeps only continent aggregate rows. Duplicate country/date rows are deterministically resolved to the last source row.
- Missing populations, zero/negative populations, invalid counts, duplicate rows, aggregate rows, and divide-by-zero are surfaced in `AnalysisResult`.

## Fixture assumptions and limits

- Fourteen fictional countries are assigned to six continent labels. Weekly cumulative snapshots span 2020-01-01 through 2022-12-28.
- The fixture intentionally contains World and continent aggregates, duplicate keys, a missing population, and a zero population.
- An omitted average-deaths date range uses the full fixture window. A country-level average requires at least two snapshots. A continent-grouped average uses each continent's first and last available snapshots in the selected period.
- The synthetic demo is an offline development fixture. A real Covid-Data-Global source, provenance, schema mapping, refresh process, access control, multi-user cache scoping, and privacy policy are still future production work.

## Run

```powershell
uv sync
uv run python scripts/generate_synthetic_data.py
uv run streamlit run src/langchain_covidinsight_project/streamlit_app.py
```

Without an LLM provider credential the app runs the deterministic local planner and code-owned analysis path. Add `MODEL` and its matching API key in `.env` to enable all six CrewAI agents. Do not commit `.env`.
