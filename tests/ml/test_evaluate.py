import math
import unittest

from ml.evaluate import BUDGETS, Observation, benchmark, compare, metrics, synthetic


class EvaluationTests(unittest.TestCase):
    def test_metrics_at_cutoff_and_absent_labels(self):
        pool = frozenset("abcd")
        rows = [
            Observation(pool, frozenset("ad"), ("b", "a", "d")),
            Observation(pool, frozenset(), ("c",)),
            Observation(pool, frozenset("c"), ()),
        ]
        result = metrics(rows, k=2)
        self.assertEqual(result["without_labels"], 1)
        self.assertAlmostEqual(result["ndcg@2"], 0.5 / (math.log2(3) + 1))
        self.assertEqual(result["recall@2"], 0.25)
        self.assertEqual(result["coverage@2"], 0.75)
        self.assertAlmostEqual(result["empty_rate"], 1 / 3)
        self.assertIsNone(metrics([rows[1]])["ndcg@10"])

    def test_invalid_comparisons_fail(self):
        for ranked in (("a", "a"), ("unknown",)):
            with self.assertRaises(ValueError):
                metrics([Observation(frozenset("a"), frozenset("a"), ranked)])
        pool, cases = synthetic("anime")
        history, labels = cases[0]
        for bad in ((pool[:1], labels), (history, frozenset({"other"})), ((), labels)):
            with self.assertRaises(ValueError):
                compare(pool, [bad], domain="anime", budget=1)

    def test_future_feedback_does_not_influence_visible_prefix(self):
        pool, cases = synthetic("movie")
        history, labels = cases[0]
        modified = (history[:1] + cases[1][0][1:], labels)
        self.assertEqual(compare(pool, [cases[0]], domain="movie", budget=1),
                         compare(pool, [modified], domain="movie", budget=1))

    def test_reproducible_two_domain_baselines(self):
        report = benchmark()
        self.assertEqual(report, benchmark())
        self.assertEqual(set(report["domains"]), {"anime", "movie"})
        for results in report["domains"].values():
            self.assertEqual(set(results), {str(n) for n in BUDGETS})
            for row in results.values():
                self.assertEqual(row["prior"], results["0"]["prior"])
                self.assertEqual(row["jaccard"]["users"], 4)
            self.assertNotEqual(results["1"]["jaccard"], results["0"]["jaccard"])
            self.assertNotEqual(results["1"]["jaccard"], results["1"]["tags_only"])
