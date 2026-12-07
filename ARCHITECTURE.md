# CovidInsight: CrewAI agents with LangChain tools.

## Project goal

Turn a public-health question in plain English into a reproducible Covid-data analysis: a guarded SQL query, cleaned results, a chart when useful, and a concise explanation with caveats.

![CovidInsight workflow diagram](CovidInsight_CrewAI_Workflow.svg)

## Framework choice

- **CrewAI:** agents, tasks, and orchestration for the planner, SQL analyst, Pandas analyst, visualization agent, insight writer, and verifier.
- **LangChain:** tools, conversation memory, and structured output used by the CrewAI workflow.

CrewAI owns the multi-agent workflow; LangChain supplies the tool and structured-data integrations the agents call.

## End-to-end workflow

```mermaid
flowchart TD
    U[User asks a question] --> CACHE[Cache lookup<br/>key: normalized question]
    CACHE -->|Hit| CACHED[Cached VerifiedAnswer]
    CACHED --> U
    CACHE -->|Miss| P[Question Planner agent]
    P --> C{Question clear?}
    C -->|No| Q[Ask one clarifying question]
    Q --> U
    C -->|Yes| PLAN[AnalysisPlan]

    METRICS[Canonical Metric Definitions<br/>death % · infection rate / population<br/>average deaths / day · top 10 cases / population]
    PLAN --> SQL[SQL Analyst agent]
    METRICS --> SQL
    SQL --> SQLQ[SQLQuery<br/>SQL text + bound parameters]
    SQLQ --> GUARD[Fixed SQL Guard<br/>parser / allow-list · one SELECT<br/>no DDL or DML · verify bound parameters<br/>row limit · statement timeout]
    GUARD -->|Reject| REFUSE[Explain why query was blocked]
    GUARD -->|Accept| DISPLAY[Show query and bound parameters to user]
    DISPLAY --> DB[(Covid database<br/>read-only role)]
    DB --> QR[QueryResult<br/>rows · types · query ID · timing]
    QR --> PA[Pandas Analyst agent<br/>clean and aggregate]
    PA --> QUALITY[Data-quality rules<br/>missing populations · World / continents mixed with countries<br/>duplicates · divide-by-zero]
    QUALITY --> AR[AnalysisResult<br/>values + assumptions + quality notes]

    AR --> VIZ{Chart useful?}
    VIZ -->|Yes| VA[Visualization agent]
    VA --> CS[ChartSpec<br/>chart type · rationale · reproducible code]
    CS --> WRITER[Insight Writer agent]
    VIZ -->|No| WRITER
    AR --> WRITER
    WRITER --> AD[AnswerDraft<br/>findings + caveats]
    AD --> VERIFY[Verifier agent + deterministic checks]
    METRICS --> VERIFY
    VERIFY -->|Mismatch / unsupported claim| REVISE[Revise or report limitation]
    REVISE --> VERIFY
    VERIFY -->|Verified| FINAL[VerifiedAnswer<br/>answer + query + chart/code + caveats]
    FINAL --> STORE[Store verified answer in cache<br/>key: normalized question]
    STORE --> U
```

### Flow notes

- Check the cache immediately after each user question. A hit returns the previously verified answer; a miss continues to planning. Cache entries use the normalized question and retain the answer's query and assumptions so a reused answer remains explainable.
- Conversation memory supplies context to the planner for follow-ups such as “now show only Asia.” Memory does not bypass planning or SQL validation.
- The SQL guard is fixed application code, not an LLM decision. It parses or allow-lists the statement, permits one read-only `SELECT`, rejects DDL/DML, verifies separate bound parameters, enforces a row limit and statement timeout, and uses a database read-only role. Show the query and bound parameters to the user.
- Charts are optional. When a chart is not useful, the `AnalysisResult` goes straight to the Insight Writer.

## Typed agent hand-offs

| Stage | Owner | Receives | Produces |
| --- | --- | --- | --- |
| Cache lookup | Fixed cache tool | Normalized question | Cache hit with `VerifiedAnswer`, or miss |
| Plan | Question Planner | `UserQuestion` and relevant conversation memory | `AnalysisPlan`: metric, grouping, filters, date range, comparison, chart intent, ambiguities |
| Query | SQL Analyst | `AnalysisPlan`, schema, canonical metric definitions | `SQLQuery`: SQL text, separately bound parameter values, metric ID, expected columns |
| Gate | Fixed SQL guard | `SQLQuery` | `ValidatedSQL` or rejection reason; query and bound parameters prepared for display |
| Fetch | Read-only database tool | `ValidatedSQL` | `QueryResult`: rows, column types, query ID, elapsed time, truncation status |
| Analyze | Pandas Analyst | `QueryResult` and `AnalysisPlan` | `AnalysisResult`: cleaned/aggregated data, assumptions, quality counts, headline metrics |
| Visualize | Visualization agent | `AnalysisResult` and `AnalysisPlan` | `ChartSpec`: chart type, rationale, labels, plotting code, artifact reference |
| Explain | Insight Writer | `AnalysisResult`, optional `ChartSpec` | `AnswerDraft`: findings, caveats, and references to query/chart |
| Verify | Verifier | `AnswerDraft`, `AnalysisResult`, `ValidatedSQL`, canonical metric definitions | `VerifiedAnswer` or specific corrections/limitations |
| Cache write | Fixed cache tool | Normalized question and `VerifiedAnswer` | Cache entry for a future normalized-question lookup |

## Canonical metric definitions

Keep one versioned definitions component and pass it to both the SQL Analyst and Verifier. SQL and verification must use the same numerator, denominator, date range, and aggregation level.

| Metric | Definition to finalize against the dataset schema |
| --- | --- |
| Death percentage | Deaths divided by cases, multiplied by 100 |
| Infection rate relative to population | Cases divided by population, multiplied by 100 |
| Average deaths per day | Change in cumulative deaths divided by elapsed days for the selected period |
| Top 10 by cases per population | Countries ranked by cases divided by population; exclude aggregate rows |

## Data-quality rules

- **Missing or non-positive population:** do not calculate a population rate; mark it unavailable and report the exclusion.
- **Aggregate rows mixed with countries:** identify rows such as `World` and continents, and keep them out of country-level rankings and comparisons.
- **Duplicates:** detect using the dataset's agreed natural key, then apply a documented deterministic de-duplication rule.
- **Divide-by-zero:** return an unavailable metric rather than infinity or a fabricated zero.
- Record affected row counts and each cleaning decision in `AnalysisResult`. Charts must be reproducible from the displayed query and plotting code, and label units, time window, and aggregation level.

## Fixed code, model, and human decisions

- **Model-led:** interpret the question, ask for clarification, propose an `AnalysisPlan`, draft a `SQLQuery`, choose a chart, and explain findings.
- **Fixed code:** perform normalized cache lookup/write, validate SQL and bind parameters, enforce database permissions/limits/timeouts, execute queries, apply data-quality rules and canonical calculations, and recompute verification numbers.
- **Human decision:** approve metric definitions and ambiguous business meaning during design; clarify a question when a required filter or comparison cannot be inferred.
- Plotting code runs in a constrained plotting path; it receives analyzed data and cannot access the database or general filesystem.

## Assumptions and trade-offs

- **Choice:** CrewAI orchestrates agents and tasks; LangChain supplies tools, memory, and structured output.
- **Reason 1:** the project has distinct specialist roles and explicit hand-offs, which map cleanly to CrewAI agents and tasks.
- **Reason 2:** SQL, database, plotting, and cache integrations can be exposed as reusable tools through LangChain.
- **Reason 3:** conversation memory and typed structured outputs support follow-ups and reliable hand-offs between the agents.
- **Trade-off:** using two frameworks adds integration code, dependencies, and version-compatibility work. Keep the boundary narrow: CrewAI invokes LangChain-backed tools and structured contracts; do not run two competing orchestration layers.
- **Cache assumption:** only verified answers are cached, keyed by normalized question. If data freshness or permissions vary by user, include those dimensions in the cache key before enabling shared cache reuse.
- **Metric assumption:** definitions above are provisional until checked against the actual Covid dataset columns and reporting conventions.
- **Performance target:** aim for answers under 30 seconds; use bounded queries and cache hits, and measure latency per stage.

## Build order from the PDF's nine-step lifecycle

1. **Restate:** agree on user, input, output, and what counts as done.
2. **Constraints and risks:** record data access, latency, SQL abuse, data-quality, cache freshness, and model-error risks.
3. **Flow:** use the diagram above; identify model steps, fixed-code gates, cache behavior, and human clarification.
4. **Contracts:** settle the typed hand-offs above, then refine their Pydantic schemas and tool signatures.
5. **Smallest slice:** implement one end-to-end question (recommended: country infection rate relative to population) against a small known dataset; write its expected answer first.
6. **Build and evaluate:** run that slice and compare actual output with the prediction.
7. **Failure handling:** exercise unsafe SQL, timeout, cache miss/hit, empty results, missing population, aggregate rows, duplicate rows, divide-by-zero, and verifier mismatch.
8. **Evaluate:** create a golden question set and measure SQL correctness, metric correctness, routing/clarification, cache behavior, and latency separately.
9. **Trade-offs:** document assumptions, limits, what changes at 100x volume, and the next improvements.

## Definition of done for the first slice

For one golden question, the system returns a validated parameterized `SELECT`, shows the query and bound parameters, produces a bounded `QueryResult`, correctly recomputes the infection-rate figure using the shared definition, and explains the population/date assumptions. The shown query and result must reproduce the answer. An unsafe query must stop before database execution. A repeat normalized question must return only a previously verified cache entry.
