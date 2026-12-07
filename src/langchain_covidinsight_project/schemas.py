from typing import Literal

from pydantic import BaseModel, Field


class AnalysisPlan(BaseModel):
    """Structured plan returned by the CovidInsight question planner."""

    metric: Literal["infection_rate", "unsupported"] = Field(
        description="The requested metric, or unsupported when outside the first slice."
    )
    country: str | None = Field(
        default=None,
        description="The single country requested, or null when not identified."
    )
    needs_clarification: bool = Field(
        default=False,
        description="Whether the planner needs one clarification before analysis."
    )
    clarification_question: str | None = Field(
        default=None,
        description="A short question to ask when clarification is needed."
    )


class SQLProposal(BaseModel):
    """Parameterized SQL proposed by the SQL Analyst; it is not executable yet."""

    sql: str | None = Field(
        default=None,
        description="The proposed parameterized SELECT, or null if clarification is needed."
    )
    parameters: list[str] = Field(
        default_factory=list,
        description="Values supplied separately to the SQL placeholders."
    )
    expected_columns: list[str] = Field(
        default_factory=list,
        description="Columns expected in the query result."
    )
