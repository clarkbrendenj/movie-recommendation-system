"""Independent numerical and leakage-boundary checks for the TV upgrade study."""

import ast
import json
from pathlib import Path
import unittest

import numpy as np
import pandas as pd
from scipy import sparse

from scripts import filmaffinity_tv_upgrade as study


class EaseTests(unittest.TestCase):
    def test_coefficients_match_direct_inverse_and_have_no_self_signal(self):
        interactions = sparse.csr_matrix([[1., 1, 0], [0, 1, 1], [1, 0, 0]])
        penalty = 2.
        inverse = np.linalg.inv((interactions.T @ interactions).toarray() + penalty * np.eye(3))
        expected = -inverse / np.diag(inverse)[None, :]
        np.fill_diagonal(expected, 0.)
        actual = study.fit_ease(interactions, penalty)
        np.testing.assert_allclose(actual, expected, atol=1e-12)
        np.testing.assert_array_equal(np.diag(actual), np.zeros(3))
        for invalid in (0, -1, np.inf, np.nan):
            with self.subTest(regularization=invalid), self.assertRaises(ValueError):
                study.fit_ease(interactions, invalid)


class ChronologyTests(unittest.TestCase):
    def test_complete_equal_days_stay_together_and_labels_do_not_choose_boundary(self):
        training = pd.DataFrame({"user_id": ["a"] * 6 + ["b"],
                                 "item_id": list("abcdefg"), "rating": [1, 10, 2, 9, 8, 3, 8],
                                 "rated_at": ["2020-01-01", "2020-01-01", "2020-02-01", "2020-03-01", "2020-04-01", "2020-04-01", "2020-01-01"]})
        early, future = study.inner_chronological_split(training)
        self.assertLess(early.loc[early.user_id == "a", "rated_at"].max(), future.rated_at.min())
        self.assertEqual(set(future.item_id), {"e", "f"})
        self.assertIn("g", set(early.item_id))
        flipped = training.assign(rating=11 - training.rating)
        changed_early, changed_future = study.inner_chronological_split(flipped)
        self.assertEqual(early.item_id.tolist(), changed_early.item_id.tolist())
        self.assertEqual(future.item_id.tolist(), changed_future.item_id.tolist())


class SignalTests(unittest.TestCase):
    def test_percentiles_keep_ties_and_ignore_seen_scores(self):
        scores = np.array([[1000., 0., 2., 2., 4.]])
        seen = np.array([[True, False, False, False, False]])
        np.testing.assert_allclose(study.percentile_rows(scores, seen), [[0., 0., .5, .5, 1.]])
        np.testing.assert_array_equal(scores, [[1000., 0., 2., 2., 4.]])

    def test_downweighted_movie_profile_does_not_mutate_likes(self):
        likes = sparse.csr_matrix([[1., 1, 1, 0]])
        units = ["movie", "whole_series", "movie", "whole_series"]
        np.testing.assert_allclose(study.weighted_profile(likes, units, .1).toarray(), [[.1, 1, .1, 0]])
        np.testing.assert_array_equal(study.weighted_profile(likes, units, 0).toarray(), [[0, 1, 0, 0]])
        np.testing.assert_array_equal(likes.toarray(), [[1, 1, 1, 0]])


class NotebookTests(unittest.TestCase):
    def test_notebook_has_valid_python_and_does_not_load_reserved_labels(self):
        root = Path(__file__).resolve().parents[1]
        path = root / "notebooks/20_tv_model_upgrades.ipynb"
        notebook = json.loads(path.read_text(encoding="utf-8"))
        code = "\n".join("".join(cell["source"]) for cell in notebook["cells"] if cell["cell_type"] == "code")
        ast.parse(code)
        self.assertNotIn("reserved_test.csv", code)


if __name__ == "__main__":
    unittest.main()
