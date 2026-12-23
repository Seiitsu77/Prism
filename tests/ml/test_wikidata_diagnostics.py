import unittest
from datetime import date

from ml.wikidata_diagnostics import diagnose, ratings, score_format
from ml.wikidata_fixture import SNAPSHOT, claim, film, samples

DAY = date(2026, 12, 22)


class DiagnosticTests(unittest.TestCase):
    def test_statement_denominators_and_zero_votes(self):
        result = diagnose(samples(), snapshot=SNAPSHOT, as_of=DAY)
        self.assertEqual(result["films"], 6)
        self.assertEqual(result["coverage"]["has_statement"]["films"], 4)
        self.assertEqual(result["coverage"]["rated"], dict(films=3, fraction=.5))
        self.assertEqual(result["coverage"]["votes"]["films"], 2)
        self.assertEqual(result["coverage"]["ambiguous"]["films"], 2)
        self.assertEqual(result["providers"]["Q930002"]["films"], 2)
        self.assertEqual(result["methods"]["audience"]["films"], 2)
        self.assertEqual(result["methods"]["approval"]["films"], 1)
        self.assertEqual(result["methods"]["critic"]["films"], 1)
        self.assertEqual(result["freshness_statements"],
                         {"within_365_days": 3, "older": 1, "undated": 1})
        self.assertEqual(result["by_genre"]["悬疑"]["rated"], 1)
        self.assertEqual(result["by_year"]["2019"]["rated"], 2)
        self.assertEqual(result["observed_awards"], {"0": 5, "1": 1})
        self.assertEqual(result["wikipedia_editions"], {"0": 5, "2": 1})
        self.assertEqual(result["issues"]["duplicate"], 1)
        self.assertEqual(result["issues"]["inconsistent_same_context"], 1)

    def test_do_not_guess_provider_method_or_votes(self):
        entity = film(6)["entity"]
        entity["claims"]["P444"] = [
            claim("P444", "9/10", "deprecated", P447=["Q12"]),
            claim("P444", "80%", P447=["Q13", "Q14"], P7887=[{"amount": "+1.5"}],
                  P585=[{"time": "+2029-01-01T00:00:00Z", "precision": 11}])]
        flags, providers, methods, issues, ages = ratings(entity, DAY)
        self.assertFalse(providers or methods)
        self.assertEqual(flags, {"has_statement", "ambiguous", "rated"})
        self.assertTrue(issues["ambiguous_P447"] and issues["ambiguous_P7887"])
        self.assertEqual(ages["future"], 1)
        for v in ("0/0", "101%", "11/10", "5", "-30%", None):
            self.assertIsNone(score_format(v))

    def test_synthetic_only_and_empty(self):
        with self.assertRaises(ValueError):
            diagnose([], snapshot="live", as_of=DAY)
        self.assertIsNone(diagnose([], snapshot=SNAPSHOT, as_of=DAY)["coverage"]["rated"]["fraction"])
