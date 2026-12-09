"""Local persistent cache for verified, explainable workflow results."""

from __future__ import annotations

import hashlib
import sqlite3
import re
from contextlib import closing
from pathlib import Path

from .metric_definitions import METRIC_DEFINITION_VERSION
from .schemas import WorkflowResult

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_PATH = PROJECT_ROOT / "data" / "synthetic_covid_global.csv"
CACHE_PATH = PROJECT_ROOT / ".covidinsight_cache.sqlite3"
WORKFLOW_VERSION = "2.0.6"


def normalize_question(question: str) -> str:
    return re.sub(r"\s+", " ", question).strip().casefold()


def question_cache_key(question: str, conversation_context: str = "") -> str | None:
    """Normalize a standalone question or a context-resolved follow-up for caching."""

    normalized = normalize_question(question)
    if not normalized:
        return None
    is_follow_up = re.search(r"\b(now|only|just|same|that|those|these|there|it|them|above|follow[- ]?up)\b", normalized)
    if not is_follow_up:
        return normalized
    prior_questions = re.findall(r"(?im)^human:\s*(.+)$", conversation_context)
    root_question = next(
        (q.strip() for q in reversed(prior_questions)
         if q.strip() and not re.search(r"\b(now|only|just|same|that|those|these|there|it|them|above|follow[- ]?up)\b", q.casefold())),
        None,
    )
    if root_question is None:
        return None
    return normalize_question(f"{root_question} {question}")


def _dataset_version() -> str:
    digest = hashlib.sha256()
    with DATA_PATH.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _connect() -> sqlite3.Connection:
    connection = sqlite3.connect(CACHE_PATH, timeout=2.0)
    connection.execute(
        "CREATE TABLE IF NOT EXISTS verified_answers ("
        "normalized_question TEXT PRIMARY KEY, dataset_version TEXT NOT NULL, "
        "metric_version TEXT NOT NULL, workflow_version TEXT NOT NULL DEFAULT '', "
        "payload TEXT NOT NULL, created_at TEXT "
        "NOT NULL DEFAULT CURRENT_TIMESTAMP)"
    )
    columns = {row[1] for row in connection.execute("PRAGMA table_info(verified_answers)")}
    if "workflow_version" not in columns:
        connection.execute(
            "ALTER TABLE verified_answers ADD COLUMN workflow_version TEXT NOT NULL DEFAULT ''"
        )
    connection.commit()
    return connection


def get_cached_result(question: str, conversation_context: str = "") -> WorkflowResult | None:
    key = question_cache_key(question, conversation_context)
    if key is None:
        return None
    with closing(_connect()) as connection:
        row = connection.execute(
            "SELECT payload FROM verified_answers WHERE normalized_question = ? "
            "AND dataset_version = ? AND metric_version = ? AND workflow_version = ?",
            (key, _dataset_version(), METRIC_DEFINITION_VERSION, WORKFLOW_VERSION),
        ).fetchone()
    if row is None:
        return None
    try:
        result = WorkflowResult.model_validate_json(row[0])
    except ValueError:
        return None
    if not result.verified_answer or not result.verified_answer.verified:
        return None
    return result


def cache_verified_result(question: str, result: WorkflowResult, conversation_context: str = "") -> None:
    if not result.verified_answer or not result.verified_answer.verified:
        return
    key = question_cache_key(question, conversation_context)
    if key is None:
        return
    with closing(_connect()) as connection:
        connection.execute(
            "INSERT INTO verified_answers(normalized_question,dataset_version,metric_version,workflow_version,payload) "
            "VALUES (?,?,?,?,?) ON CONFLICT(normalized_question) DO UPDATE SET "
            "dataset_version=excluded.dataset_version,metric_version=excluded.metric_version,"
            "workflow_version=excluded.workflow_version,payload=excluded.payload,created_at=CURRENT_TIMESTAMP",
            (key, _dataset_version(), METRIC_DEFINITION_VERSION, WORKFLOW_VERSION,
             result.model_dump_json()),
        )
        connection.commit()
