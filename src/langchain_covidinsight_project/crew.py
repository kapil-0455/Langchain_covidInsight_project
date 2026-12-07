from crewai import Agent, Crew, Process, Task
from crewai.project import CrewBase, agent, crew, task
from crewai.agents.agent_builder.base_agent import BaseAgent

from .schemas import AnalysisPlan, SQLProposal


@CrewBase
class LangchainCovidinsightProject:
    """CrewAI crew for the CovidInsight workflow."""

    agents: list[BaseAgent]
    tasks: list[Task]

    @agent
    def question_planner(self) -> Agent:
        return Agent(
            config=self.agents_config["question_planner"],
            verbose=True,
        )

    @agent
    def sql_analyst(self) -> Agent:
        return Agent(
            config=self.agents_config["sql_analyst"],
            verbose=True,
        )

    @task
    def plan_question(self) -> Task:
        return Task(
            config=self.tasks_config["plan_question"],
            output_pydantic=AnalysisPlan,
        )

    @task
    def propose_sql(self) -> Task:
        return Task(
            config=self.tasks_config["propose_sql"],
            output_pydantic=SQLProposal,
        )

    @crew
    def crew(self) -> Crew:
        """Create the sequential question-planning and SQL-proposal crew."""
        return Crew(
            agents=self.agents,
            tasks=self.tasks,
            process=Process.sequential,
            verbose=True,
        )
