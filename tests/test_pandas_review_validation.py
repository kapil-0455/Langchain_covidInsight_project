import unittest

from langchain_covidinsight_project.agent_review_validation import pandas_review_is_accepted
from langchain_covidinsight_project.schemas import PandasReview


class PandasReviewValidationTests(unittest.TestCase):
    def test_accepts_expected_filter_and_aggregation_row_count_changes(self):
        examples = [
            ("infection_rate", 158, 1),
            ("death_percentage", 158, 1),
            ("average_deaths_per_day", 42, 1),
            ("top_10_cases_per_population", 21, 10),
        ]
        for metric_id, source_rows, analysis_rows in examples:
            with self.subTest(metric_id=metric_id):
                review = PandasReview(
                    metric_id=metric_id,
                    source_row_count=source_rows,
                    analysis_row_count=analysis_rows,
                )
                self.assertTrue(pandas_review_is_accepted(
                    review,
                    expected_metric_id=metric_id,
                    source_row_count=source_rows,
                    analysis_row_count=analysis_rows,
                ))

    def test_rejects_wrong_stage_counts_or_unhandled_issues(self):
        review = PandasReview(
            metric_id="infection_rate",
            source_row_count=158,
            analysis_row_count=1,
        )
        kwargs = {
            "expected_metric_id": "infection_rate",
            "source_row_count": 158,
            "analysis_row_count": 1,
        }
        self.assertFalse(pandas_review_is_accepted(
            review.model_copy(update={"source_row_count": 157}), **kwargs
        ))
        self.assertFalse(pandas_review_is_accepted(
            review.model_copy(update={"analysis_row_count": 2}), **kwargs
        ))
        self.assertFalse(pandas_review_is_accepted(
            review.model_copy(update={"issues": ["Unexplained mismatch"]}), **kwargs
        ))


if __name__ == "__main__":
    unittest.main()
