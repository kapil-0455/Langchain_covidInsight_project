import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from langchain_covidinsight_project import answer_cache
from langchain_covidinsight_project.schemas import AnalysisPlan, VerifiedAnswer, WorkflowResult


def _verified_result() -> WorkflowResult:
    return WorkflowResult(
        plan=AnalysisPlan(metric="death_percentage", country="Asteria"),
        verified_answer=VerifiedAnswer(
            answer="Asteria: 1.00%",
            metric_id="death_percentage",
            value=1.0,
            query_id="test-query",
            verified=True,
        ),
    )


class WorkflowVersionCacheTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.cache_path = self.root / "cache.sqlite3"
        self.data_path = self.root / "fixture.csv"
        self.data_path.write_text("synthetic fixture version A\n", encoding="utf-8")
        self.path_patches = [
            patch.object(answer_cache, "CACHE_PATH", self.cache_path),
            patch.object(answer_cache, "DATA_PATH", self.data_path),
        ]
        for patcher in self.path_patches:
            patcher.start()

    def tearDown(self):
        for patcher in reversed(self.path_patches):
            patcher.stop()
        self.temp_dir.cleanup()

    def test_new_cache_entries_record_and_require_current_workflow_version(self):
        result = _verified_result()
        answer_cache.cache_verified_result("Example question", result)

        self.assertEqual(
            answer_cache.get_cached_result("Example question"), result
        )
        with closing(sqlite3.connect(self.cache_path)) as connection:
            stored_version = connection.execute(
                "SELECT workflow_version FROM verified_answers WHERE normalized_question = ?",
                ("example question",),
            ).fetchone()[0]
            connection.execute(
                "UPDATE verified_answers SET workflow_version = ? WHERE normalized_question = ?",
                ("2.0.4", "example question"),
            )
            connection.commit()
        self.assertEqual(stored_version, answer_cache.WORKFLOW_VERSION)
        self.assertIsNone(answer_cache.get_cached_result("Example question"))

    def test_legacy_cache_schema_migrates_and_old_entries_are_stale(self):
        with closing(sqlite3.connect(self.cache_path)) as connection:
            connection.execute(
                "CREATE TABLE verified_answers ("
                "normalized_question TEXT PRIMARY KEY, dataset_version TEXT NOT NULL, "
                "metric_version TEXT NOT NULL, payload TEXT NOT NULL, "
                "created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
            )
            connection.execute(
                "INSERT INTO verified_answers(normalized_question,dataset_version,metric_version,payload) "
                "VALUES (?,?,?,?)",
                ("example question", answer_cache._dataset_version(),
                 answer_cache.METRIC_DEFINITION_VERSION, _verified_result().model_dump_json()),
            )
            connection.commit()

        self.assertIsNone(answer_cache.get_cached_result("Example question"))
        with closing(sqlite3.connect(self.cache_path)) as connection:
            columns = {row[1] for row in connection.execute("PRAGMA table_info(verified_answers)")}
            version = connection.execute(
                "SELECT workflow_version FROM verified_answers WHERE normalized_question = ?",
                ("example question",),
            ).fetchone()[0]
        self.assertIn("workflow_version", columns)
        self.assertEqual(version, "")


if __name__ == "__main__":
    unittest.main()
