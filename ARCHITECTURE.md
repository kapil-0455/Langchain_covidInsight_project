# CovidInsight Architecture

## End-to-end flow

```mermaid
flowchart TD
    U[User asks a public-health question] --> P[Question Planner]
    P --> C{Question clear?}
    C -- No --> Q[Ask one clarification]
    Q --> U
    C -- Yes --> AP[Typed AnalysisPlan]
    AP --> S[SQL Analyst proposes parameterized SQL]
    S --> G[Fixed application SQL gate]
    G -- Reject --> R[Explain rejection]
    G -- Accept --> DB[(Read-only Covid database)]
    DB --> QR[Bounded QueryResult]
    QR --> A[Pandas Analyst]
    A --> AR[AnalysisResult with quality notes]
    AR --> V{Chart useful?}
    V -- Yes --> VA[Visualization agent]
    VA --> CH[Reproducible chart]
    V -- No --> W[Insight Writer]
    CH --> W
    AR --> W
    W --> D[AnswerDraft with caveats]
    D --> X[Verifier plus deterministic checks]
    X -- Unsupported or mismatch --> FIX[Revise or report limitation]
    FIX --> X
    X -- Verified --> O[Answer, query, chart and assumptions]
```

## Agent handoffs

| Stage | Role | Output |
|---|---|---|
| Plan | Question Planner | `AnalysisPlan`: metric, country/grouping, filters, dates, ambiguity |
| Query | SQL Analyst | `SQLProposal`: parameterized SELECT, bound values, expected columns |
| Gate and fetch | Fixed application code | `ValidatedQuery` then bounded `QueryResult` |
| Analyze | Pandas Analyst | `AnalysisResult`: canonical metrics, assumptions and data-quality notes |
| Visualize | Visualization agent | Optional reproducible `ChartSpec` and chart |
| Explain | Insight Writer | `AnswerDraft` with findings and caveats |
| Verify | Verifier plus fixed checks | `VerifiedAnswer` or a specific limitation |

## Safety and correctness boundaries

- Agents propose plans, queries and explanations. They never execute SQL.
- Fixed code validates one read-only statement, binds parameters, enforces row/time limits and executes with read-only database permissions.
- Canonical metrics and verification numbers are calculated again in application code.
- Country rows stay separate from aggregate rows such as World and continents.
- Missing or non-positive population, duplicates and missing values are handled explicitly and recorded.
- Charts use analyzed data only; plotting code cannot access the database or general filesystem.
- Answers include the executed query, date window, aggregation level and relevant assumptions.

## First build slice

Start with one country infection-rate question:

`cumulative reported cases / population * 100`

The first complete slice should return a guarded parameterized query, bounded result, recomputed percentage and caveated explanation. Then add failure cases, remaining metrics, charting, and conversation memory/cache.
