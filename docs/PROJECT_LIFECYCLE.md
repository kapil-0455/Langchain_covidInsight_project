# CovidInsight — PDF 9-Step Lifecycle Tracker

This file tracks the evidence requested by the project brief. Status reflects the current repository snapshot; steps 6–8 require actual runs/evaluation and are not marked complete in advance.

## Status at a glance

| Step | Status | Evidence / next action |
|---|---|---|
| 1. Restate | Complete | Three-sentence restatement below |
| 2. Constraints and risks | Drafted | Initial list below; revisit after dataset and database are selected |
| 3. Flow | Drafted | `ARCHITECTURE.md` and `docs/CovidInsight_CrewAI_Workflow.svg`; final visual inspection remains open |
| 4. Contracts | In progress | Architecture lists the hand-offs; code currently defines `AnalysisPlan`, `SQLQuery`, and `ValidatedSQL`. Add the other schemas and tool signatures |
| 5. Smallest slice | Defined | One-country infection-rate question and expected synthetic-fixture result below |
| 6. Build and test | Pending | Implement and record predicted-versus-actual first-slice run |
| 7. Failure handling | Pending | Run and record the failure drills listed below |
| 8. Evaluate | Pending | Build golden questions, measure components separately, and record results |
| 9. Trade-offs | In progress | CrewAI/LangChain choice is documented in `ARCHITECTURE.md`; add the 100x-volume plan |

## 1. Restate the problem

CovidInsight is for a public-health analyst who asks ad-hoc questions in plain English about Covid data. It should clarify ambiguity, plan the analysis, produce guarded parameterized SQL, analyze the returned data, optionally create a reproducible chart, and return an explained answer with caveats. The first slice is done when one supported country-level infection-rate question produces a validated query and the expected, reproducible percentage, while unsupported or unsafe requests stop safely.

## 2. Constraints and risks

### Constraints

- Initial slice: one country and the infection-rate metric only; the other canonical metrics remain unsupported for execution until their calculation paths are built.
- Latency target from the brief: under 30 seconds per answer.
- SQL must be parameterized, read-only, limited to one approved `SELECT`, bounded by a row limit and statement timeout, and shown to the user with its parameters.
- Country rows and aggregate rows such as `World` and continents must not be mixed in country-level results.
- A chart must be reproducible from the displayed query and plotting code.
- Repeated normalized questions may use only a previously verified cached answer; cache freshness and access scope still need a final policy.
- The real data source, schema, database connection, and read-only database role have not yet been selected or connected. The SQL task's `covid(country, date, cases, population)` schema is explicitly provisional.

### Risks and planned controls

| Risk | Planned control | Current status |
|---|---|---|
| Model proposes unsafe or altered SQL | Fixed, fail-closed SQL validation; named bound parameters; read-only DB role; row limit and timeout | A fixed guard accepts one exact query shape; DB execution and role are not connected |
| SQL or metric uses the wrong schema/meaning | Confirm source columns and metric semantics before enabling DB execution; keep versioned definitions shared by SQL and Verifier | Definitions exist, but are provisional |
| Missing/non-positive population | Mark population rate unavailable and record excluded rows | Design rule only; Pandas path not implemented |
| Aggregate rows mixed with countries | Separate World/continent aggregates from country rankings | Design rule only; Pandas path not implemented |
| Duplicate or zero-denominator rows | Apply deterministic de-duplication and return unavailable for divide-by-zero | Design rule only; cleaning path not implemented |
| Ambiguous or unsupported question | Ask one clarification or refuse unsupported metrics before SQL execution | Planner schema/task supports clarification; broader supported-metric routing is incomplete |
| Empty data, DB timeout, or malformed model output | Fail closed, bound execution, provide a concise safe failure response | Parser and SQL rejection paths exist; DB failures and end-to-end recovery are unimplemented |
| Stale or context-mismatched cached answer | Cache only verified answers; normalize the resolved question and include freshness/permission dimensions if they affect results | Cache not implemented |
| Chart code is not reproducible or accesses unsafe resources | Generate from `AnalysisResult` only; run in a constrained plotting path; retain query and plotting code | Visualization path not implemented |
| Latency exceeds 30 seconds | Measure each stage, bound SQL, cache verified repeats | Target documented; no timing evidence yet |

## 3. Flow

The intended data and control flow is documented in `ARCHITECTURE.md` and illustrated by `docs/CovidInsight_CrewAI_Workflow.svg`.

- **Model-led:** interpret the question, request clarification, plan analysis, draft SQL, choose a chart, and write the narrative.
- **Fixed code:** normalized cache lookup, SQL validation and parameter binding, DB permissions/limits/timeouts, query execution, metric calculations, data cleaning, and verifier recomputation.
- **Human decision:** confirm metric conventions and dataset/schema; answer a clarification when the question is ambiguous.

The flow is designed. Visual inspection of the latest SVG rendering is still open.

## 4. Contracts

| Contract | Writer → reader | Status |
|---|---|---|
| `UserQuestion` | CLI/API → Question Planner | Input exists in `main.py`; dedicated Pydantic model pending |
| `AnalysisPlan` | Question Planner → SQL Analyst and orchestration | Implemented in `schemas.py` |
| `SQLQuery` | SQL Analyst → fixed SQL guard | Implemented in `schemas.py`; query and named values are separate |
| `ValidatedSQL` | SQL guard → future read-only DB tool | Implemented as a model; DB tool/execution is pending |
| `QueryResult` | DB tool → Pandas Analyst | Design only; model/tool pending |
| `AnalysisResult` | Pandas Analyst → visualization/writer/verifier | Design only; model/analysis code pending |
| `ChartSpec` | Visualization agent → Insight Writer | Design only; model/tool pending |
| `AnswerDraft` | Insight Writer → Verifier | Design only; model pending |
| `VerifiedAnswer` | Verifier → user/cache | Design only; model and cache pending |

CrewAI currently orchestrates two sequential tasks. The corresponding LangChain tools, memory adapter, and remaining structured outputs still need implementation.

## 5. Smallest slice and predicted output

### Slice

Question: **“What was Exampleland's infection rate on its latest report?”**

Use a deterministic synthetic fixture first, before connecting the real dataset:

| country | date | cases | population |
|---|---|---:|---:|
| Exampleland | 2020-07-01 | 250000 | 50000000 |

Expected metric: `250000 / 50000000 * 100 = 0.5%`.

Expected plan: `metric=infection_rate`, `country=Exampleland`, no clarification, no comparison, and no unsupported filters.

Expected query contract: one parameterized latest-snapshot `SELECT`, with `country=Exampleland` bound separately. The fixed guard should return `ValidatedSQL`; the query must not execute until the database adapter and read-only role are ready.

Expected user-facing result after the query/analyzer steps exist: **Exampleland — infection rate 0.5%** for the returned report date, with the query and the assumption that `cases` is cumulative reported cases and `population` is positive and valid.

## 6. Build and test record

Pending. Before the first end-to-end run, record the predicted plan, SQL, query row, and `0.5%` result above. After the run, append the actual outputs, differences, and explanation. No execution evidence is claimed yet.

## 7. Failure drills

Pending. Run and record each after the first slice is executable:

- Missing country / ambiguous question → one clarification, no SQL execution.
- Unsupported metric or grouping → safe refusal, no SQL execution.
- DDL, DML, multiple statements, interpolated values, or altered SQL → SQL guard rejects.
- DB timeout, empty result, or malformed output → bounded safe error; no fabricated metric.
- Missing/zero population, aggregate row, and duplicate row → documented cleaning decision and correct unavailable/exclusion behavior.
- Verifier mismatch → revise or report limitation, then verify again.
- Cache miss and verified cache hit → hit returns only the matching verified answer.

## 8. Evaluation set and results

Pending. Build a small golden set for supported, ambiguous, unsupported, and failure questions. Track separately:

- Plan/routing and clarification correctness.
- SQL shape, parameter binding, and guard accept/reject correctness.
- Query result and metric calculation correctness.
- Data-quality behavior and chart reproducibility.
- Verifier agreement and end-to-end latency.

Add measured results here only after running the evaluation.

## 9. Assumptions and trade-offs

- **Framework choice:** CrewAI coordinates specialist agents and tasks; LangChain supplies tools, memory, and structured-output integration.
- **Reasons:** the problem has distinct hand-offs; LangChain-backed tools can be reused; structured outputs and memory help carry typed state and follow-up context.
- **Trade-off:** two frameworks add integration code, dependencies, and version-compatibility work. Keep CrewAI as the only orchestration layer.
- **Current simplification:** first support only one-country infection rate and one approved query shape. This narrows the first release while the real dataset/schema is confirmed.
- **At 100x volume:** not yet designed. Revisit connection pooling, query workload isolation, cache invalidation/tenancy, job queueing, and chart artifact storage after measuring the first implementation.
- **Next:** confirm the real dataset and schema, implement the bounded read-only query adapter, then complete and measure the first vertical slice.
