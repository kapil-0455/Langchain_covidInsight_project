"""CrewAI orchestration with read-only LangChain tools and typed hand-offs."""

from __future__ import annotations

import os

from crewai import Agent, Crew, Process, Task
from crewai.agents.agent_builder.base_agent import BaseAgent
from crewai.project import CrewBase, agent, crew, task



def _model_name() -> str:
    configured = os.getenv("MODEL", "").strip()
    if configured:
        return configured
    if os.getenv("GROQ_API_KEY"):
        return "groq/llama-3.3-70b-versatile"
    return "openai/gpt-4o-mini"


@CrewBase
class LangchainCovidinsightProject:
    """CrewAI owns agent/task orchestration; application code owns execution gates."""

    agents: list[BaseAgent]
    tasks: list[Task]

    @agent
    def question_planner(self) -> Agent:
        return Agent(
            config=self.agents_config["question_planner"],
            llm=_model_name(),
        )

    @agent
    def sql_analyst(self) -> Agent:
        return Agent(
            config=self.agents_config["sql_analyst"],
            llm=_model_name(),
        )

    @agent
    def pandas_analyst(self) -> Agent:
        return Agent(config=self.agents_config["pandas_analyst"], llm=_model_name())

    @agent
    def visualization_agent(self) -> Agent:
        return Agent(config=self.agents_config["visualization_agent"], llm=_model_name())

    @agent
    def insight_writer(self) -> Agent:
        return Agent(config=self.agents_config["insight_writer"], llm=_model_name())

    @agent
    def verifier(self) -> Agent:
        return Agent(config=self.agents_config["verifier"], llm=_model_name())

    @task
    def plan_question(self) -> Task:
        return Task(config=self.tasks_config["plan_question"])

    @task
    def propose_sql(self) -> Task:
        return Task(config=self.tasks_config["propose_sql"])

    @task
    def review_analysis(self) -> Task:
        return Task(config=self.tasks_config["review_analysis"])

    @task
    def select_visualization(self) -> Task:
        return Task(config=self.tasks_config["select_visualization"])

    @task
    def write_insight(self) -> Task:
        return Task(config=self.tasks_config["write_insight"])

    @task
    def review_answer(self) -> Task:
        return Task(config=self.tasks_config["review_answer"])

    @crew
    def crew(self) -> Crew:
        return Crew(
            agents=[self.question_planner(), self.sql_analyst()],
            tasks=[self.plan_question(), self.propose_sql()],
            process=Process.sequential,
            verbose=True,
            cache=True,
        )

    def reporting_crew(self) -> Crew:
        """Run the four downstream reviewer/writer agents after trusted code stages."""

        return Crew(
            agents=[self.pandas_analyst(), self.visualization_agent(), self.insight_writer(), self.verifier()],
            tasks=[self.review_analysis(), self.select_visualization(), self.write_insight(), self.review_answer()],
            process=Process.sequential,
            verbose=True,
            cache=True,
        )
