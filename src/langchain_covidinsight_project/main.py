#!/usr/bin/env python
import json
import sys
import warnings

from langchain_covidinsight_project.crew import LangchainCovidinsightProject

warnings.filterwarnings("ignore", category=SyntaxWarning, module="pysbd")


def _question_inputs():
    question = input("Enter a Covid data question: ").strip()
    if not question:
        raise ValueError("Question cannot be empty.")
    return {"question": question}


def _print_results(result):
    labels = ["Analysis plan", "SQL proposal"]
    for label, task_output in zip(labels, result.tasks_output):
        print(f"\n{label}:")
        if task_output.pydantic is not None:
            print(task_output.pydantic.model_dump_json(indent=2))
        else:
            print(task_output.raw)
    print("\nThe SQL proposal has not been validated or executed.")


def run():
    """Ask a question and print the plan and proposed SQL."""
    result = LangchainCovidinsightProject().crew().kickoff(inputs=_question_inputs())
    _print_results(result)


def train():
    """Train the crew using a question entered by the user."""
    inputs = _question_inputs()
    try:
        LangchainCovidinsightProject().crew().train(
            n_iterations=int(sys.argv[1]),
            filename=sys.argv[2],
            inputs=inputs,
        )
    except Exception as exc:
        raise Exception(f"An error occurred while training the crew: {exc}") from exc


def replay():
    """Replay the crew execution from a task ID."""
    try:
        LangchainCovidinsightProject().crew().replay(task_id=sys.argv[1])
    except Exception as exc:
        raise Exception(f"An error occurred while replaying the crew: {exc}") from exc


def test():
    """Evaluate the crew using a question entered by the user."""
    inputs = _question_inputs()
    try:
        LangchainCovidinsightProject().crew().test(
            n_iterations=int(sys.argv[1]),
            eval_llm=sys.argv[2],
            inputs=inputs,
        )
    except Exception as exc:
        raise Exception(f"An error occurred while testing the crew: {exc}") from exc


def run_with_trigger():
    """Run the crew with a trigger payload containing a question."""
    if len(sys.argv) < 2:
        raise ValueError("A trigger payload is required.")

    try:
        trigger_payload = json.loads(sys.argv[1])
    except json.JSONDecodeError as exc:
        raise ValueError("The trigger payload must be valid JSON.") from exc

    question = str(trigger_payload.get("question", "")).strip()
    if not question:
        raise ValueError("The trigger payload must include a non-empty question.")

    inputs = {
        "question": question,
        "crewai_trigger_payload": trigger_payload,
    }
    try:
        return LangchainCovidinsightProject().crew().kickoff(inputs=inputs)
    except Exception as exc:
        raise Exception(f"An error occurred while running the crew with trigger: {exc}") from exc
