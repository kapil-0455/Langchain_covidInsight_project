"""CovidInsight interactive analytics copilot."""

from __future__ import annotations

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns
import streamlit as st

from langchain_covidinsight_project.answer_cache import get_cached_result
from langchain_covidinsight_project.main import crewai_is_enabled, run_workflow
from langchain_covidinsight_project.metric_definitions import METRIC_DEFINITIONS
from langchain_covidinsight_project.schemas import WorkflowResult
from langchain_covidinsight_project.session_memory import LangChainSessionMemory
from langchain_covidinsight_project.sql_guard import FIXTURE_END_DATE, FIXTURE_START_DATE

st.set_page_config(page_title="CovidInsight analytics copilot", page_icon=":material/insights:", layout="wide")

EXAMPLES = [
    "What is Asteria's infection rate?",
    "Show death percentage for Borealis",
    "Average deaths per day in Cindara",
    "Top 10 countries by cases per population",
]


def _conversation_context(history: LangChainSessionMemory) -> str:
    return "\n".join(
        f"{message.type}: {message.content}"
        for message in history.messages[-8:]
    )


def _show_result(result: WorkflowResult, cache_hit: bool) -> None:
    st.caption(f"Answer cache: {'HIT' if cache_hit else 'MISS'} · key uses normalized question")
    if result.clarification:
        st.info(result.clarification, title="One detail needed")
        return
    if result.rejection:
        st.error(result.rejection, title="SQL safety gate rejected the proposal")
        return
    if not result.verified_answer or not result.analysis_result or not result.query_result:
        st.error("The workflow ended before a verified answer was produced.", title="Incomplete workflow")
        return

    analysis = result.analysis_result
    verified = result.verified_answer
    st.success("Verified by deterministic recomputation", icon=":material/verified:")
    if result.agent_reviews:
        with st.expander("CrewAI specialist agent reviews"):
            st.json(result.agent_reviews)
    if analysis.headline_label == "continent":
        metric_value = f"{len(analysis.rows)} continents"
    else:
        metric_value = "Unavailable" if verified.value is None else f"{verified.value:,.2f} {analysis.unit}"
    st.metric(analysis.title, metric_value, border=True)
    st.markdown(verified.answer)

    if result.chart_spec and result.chart_spec.rows:
        chart = result.chart_spec
        frame = pd.DataFrame(chart.rows)
        fig, ax = plt.subplots(figsize=(9, 5))
        sns.barplot(data=frame, x=chart.x_field, y=chart.y_field, ax=ax, color="#3977a8")
        ax.set(title=chart.title, xlabel=chart.x_field.title(), ylabel=chart.unit)
        fig.tight_layout()
        st.pyplot(fig, alt=f"{chart.title}: {chart.rationale}")
        plt.close(fig)
        st.caption(f"Chart rationale: {chart.rationale}")
        with st.expander("Reproducible Matplotlib / Seaborn code"):
            st.code(chart.plotting_code, language="python")

    with st.expander("Data quality and assumptions"):
        st.json({"assumptions": analysis.assumptions,
                 "quality_counts": analysis.quality_counts,
                 "quality_notes": analysis.quality_notes,
                 "answer_caveats": verified.caveats}, expanded=True)

    with st.expander("SQL shown to the user"):
        if result.validated_sql:
            st.code(result.validated_sql.sql, language="sql")
            st.json({"bound_parameters": result.validated_sql.parameters,
                     "query_id": result.query_result.query_id,
                     "elapsed_ms": result.query_result.elapsed_ms,
                     "row_count": len(result.query_result.rows),
                     "truncated": result.query_result.truncated})
        st.caption("Only the validated, parameterized SELECT is executed. The model's draft never runs directly.")

    with st.expander("Rows used in the analysis"):
        table = pd.DataFrame(analysis.rows)
        st.dataframe(table, hide_index=True, alt=f"Rows used to calculate {analysis.title}")
        csv_data = table.to_csv(index=False).encode("utf-8")
        st.download_button("Download analyzed rows", csv_data,
                           file_name="covidinsight_analysis.csv", mime="text/csv")


def main() -> None:
    st.title("CovidInsight analytics copilot", anchor=False)
    st.caption("CovidInsight: CrewAI agents with LangChain tools")
    st.warning(
        "DEMO DATA ONLY — this project generates fictional countries and synthetic counts. "
        "It does not report real Covid statistics.",
        icon=":material/science:",
    )
    with st.sidebar:
        st.subheader("Framework roles")
        st.markdown("**CrewAI** — agents, tasks, orchestration")
        st.markdown("**LangChain** — read-only tools, session memory, structured output")
        if crewai_is_enabled():
            st.caption("Planner mode: CrewAI agents are enabled from the local .env configuration.")
        else:
            st.info("Planner mode: offline rule-based fallback. Add MODEL and its provider key in .env to enable CrewAI LLM agents.")
        st.divider()
        st.subheader("Canonical metrics")
        for definition in METRIC_DEFINITIONS.values():
            st.markdown(f"**{definition['name']}**  \n`{definition['formula']}`")
        st.caption(f"Synthetic data window: {FIXTURE_START_DATE} to {FIXTURE_END_DATE}")

    if "covidinsight_history" not in st.session_state:
        st.session_state.covidinsight_history = LangChainSessionMemory()
    if "covidinsight_result" not in st.session_state:
        st.session_state.covidinsight_result = None
    if "covidinsight_cache_hit" not in st.session_state:
        st.session_state.covidinsight_cache_hit = False

    example = st.selectbox("Example question", ["Choose an example…", *EXAMPLES], key="example_question")
    default_question = "" if example == "Choose an example…" else example
    question = st.text_area("Public-health question", value=default_question, height=90,
                            placeholder="Ask about one of the four supported metrics",
                            key="question_text")
    submitted = st.button("Analyze question", type="primary", key="analyze_question")

    if submitted:
        if not question.strip():
            st.error("Enter a question before running the analysis.", title="Question required")
        else:
            history = st.session_state.covidinsight_history
            context = _conversation_context(history)
            with st.spinner("Planning, validating SQL, and verifying the answer…"):
                cached = get_cached_result(question, context)
                if cached is not None:
                    result, cache_hit = cached, True
                else:
                    result = run_workflow(question, context)
                    cache_hit = False
                    from langchain_covidinsight_project.answer_cache import cache_verified_result
                    cache_verified_result(question, result, context)
            history.add_user_message(question)
            if result.verified_answer:
                history.add_ai_message(result.verified_answer.answer)
            elif result.clarification:
                history.add_ai_message(result.clarification)
            st.session_state.covidinsight_result = result
            st.session_state.covidinsight_cache_hit = cache_hit

    result = st.session_state.covidinsight_result
    if result is not None:
        st.divider()
        _show_result(result, st.session_state.covidinsight_cache_hit)


main()

