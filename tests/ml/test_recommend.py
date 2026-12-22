import json
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.domains import recommend
from backend.domains.media import Media, Provenance
from backend.domains.ranking import Score, rank


def Item(key, title, themes, length, prior):
    field = "episodes" if key.startswith("anime:") else "minutes"
    return Media(item_key=key, title=title, themes=themes, quality_prior=prior,
                 provenance=Provenance("test"), **{field: length})


class ContractTests(unittest.TestCase):
    def test_flow_items(self):
        path = Path(__file__).resolve().parents[2] / "contracts" / "flow.json"
        flow = json.loads(path.read_text(encoding="utf-8"))
        watched = flow[1]["response"]["items"][1]["item_key"]
        # The API resolves the reference, keeps the exclusion and later undoes it.
        exclusions = [[], [], [watched], [watched], [], []]
        for step, excluded in zip(flow, exclusions, strict=True):
            state = step["response"]
            with self.subTest(snapshot=state["snapshot_id"], path=step["path"]):
                actual = recommend(
                    filters=state["filters"],
                    limit=step.get("request", {}).get("limit", 10),
                    excluded=excluded,
                )
                self.assertEqual(actual, state["items"])

    def test_exclusion_is_scoped_to_full_key(self):
        excluded = ["movie:demo:2", "movie:demo:2", "anime:other:2"]
        anime = recommend(
            filters={"domain": "anime", "themes": []}, limit=1, excluded=excluded
        )
        self.assertEqual([hit["item_key"] for hit in anime], ["anime:demo:2"])
        movies = recommend(
            filters={"domain": "movie", "themes": []}, limit=50, excluded=excluded
        )
        self.assertEqual([hit["item_key"] for hit in movies], ["movie:demo:1"])

    def test_empty_results(self):
        for filters, excluded in [
            ({"domain": "anime", "themes": [], "max_episodes": 11}, []),
            ({"domain": "movie", "themes": [], "max_minutes": 99}, []),
            ({"domain": "anime", "themes": ["太空"]}, []),
            ({"domain": "movie", "themes": []}, ["movie:demo:1", "movie:demo:2"]),
        ]:
            with self.subTest(filters=filters, excluded=excluded):
                self.assertEqual(recommend(filters=filters, limit=5, excluded=excluded), [])

    def test_evidence_and_result_isolation(self):
        filters = {"domain": "movie", "themes": ["太空", "心理博弈", "心理博弈"]}
        first = recommend(filters=filters, limit=1, excluded=[])
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0]["evidence"], ["心理博弈"])
        first[0]["evidence"].clear()
        again = recommend(filters=filters, limit=1, excluded=[])
        self.assertEqual(again[0]["evidence"], ["心理博弈"])
        self.assertEqual(filters["themes"], ["太空", "心理博弈", "心理博弈"])
        all_movies = recommend(
            filters={"domain": "movie", "themes": []}, limit=2, excluded=[]
        )
        self.assertEqual([hit["evidence"] for hit in all_movies], [[], []])

    def test_invalid_requests_raise_value_error(self):
        valid = {"domain": "anime", "themes": []}
        for limit in (0, 51, True, 1.5, "5"):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                recommend(filters=valid, limit=limit, excluded=[])
        for cap in (0, -1, False, True, 12.0, "12", None):
            with self.subTest(cap=cap), self.assertRaises(ValueError):
                recommend(filters={**valid, "max_episodes": cap}, limit=1, excluded=[])
        for filters in (
            None,
            {"domain": "anime"},
            {"domain": "game", "themes": []},
            {**valid, "themes": "心理博弈"},
            {**valid, "themes": [None]},
            {**valid, "max_minutes": 120},
            {"domain": "movie", "themes": [], "max_episodes": 12},
        ):
            with self.subTest(filters=filters), self.assertRaises(ValueError):
                recommend(filters=filters, limit=1, excluded=[])
        for excluded in (None, "anime:demo:2", [2]):
            with self.subTest(excluded=excluded), self.assertRaises(ValueError):
                recommend(filters=valid, limit=1, excluded=excluded)


class SyntheticCandidateTests(unittest.TestCase):
    def test_unknown_length_and_inclusive_cap(self):
        for domain, field in (("anime", "episodes"), ("movie", "minutes")):
            candidates = (
                Item(f"{domain}:test:a", "未知", (), None, 0.9),
                Item(f"{domain}:test:b", "超长", (), 11, 0.8),
                Item(f"{domain}:test:c", "刚好", (), 10, 0.7),
            )
            with self.subTest(domain=domain), patch("backend.domains.CATALOG", candidates):
                filters = {"domain": domain, "themes": []}
                uncapped = recommend(filters=filters, limit=10, excluded=[])
                self.assertEqual([hit[field] for hit in uncapped], [None, 11, 10])
                filters[f"max_{field}"] = 10
                capped = recommend(filters=filters, limit=10, excluded=[])
                self.assertEqual([hit[field] for hit in capped], [10])

    def test_best_duplicate_then_lexical_tie_break_before_truncation(self):
        candidates = (
            Item("movie:test:2", "乙", (), 90, 0.8),
            Item("movie:test:10", "甲", (), 90, 0.8),
            Item("movie:test:3", "丙", (), 90, 0.7),
            Item("movie:test:3", "丙", (), 90, 0.9),
            Item("movie:test:3", "丙", (), 90, 0.9),
        )
        for order in (candidates, candidates[::-1]):
            with patch("backend.domains.CATALOG", order):
                hits = recommend(
                    filters={"domain": "movie", "themes": []}, limit=2, excluded=[]
                )
                self.assertEqual(
                    [(hit["item_key"], hit["score"]) for hit in hits],
                    [("movie:test:3", 0.9), ("movie:test:10", 0.8)],
                )

    def test_scorer_sees_only_eligible_candidates(self):
        candidates = (
            Item("anime:test:1", "异域", ("星空",), 1, 0.9),
            Item("movie:test:1", "已看", ("星空",), 90, 0.9),
            Item("movie:test:2", "超长", ("星空",), 91, 0.9),
            Item("movie:test:3", "无关", ("森林",), 90, 0.9),
            Item("movie:test:4", "候选", ("星空", "森林"), 90, 0.1),
        )
        scores = {"movie:test:4": 0.6}
        hits = rank(
            candidates,
            domain="movie",
            themes={"星空"},
            maximum=90,
            excluded={"movie:test:1"},
            limit=1,
            score=lambda item: Score(scores[item.item_key]),
        )
        self.assertEqual(hits[0]["score"], 0.6)
        self.assertEqual(hits[0]["evidence"], ["星空"])

    def test_non_finite_scores_never_returned(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            candidates = (Item("anime:test:a", "样本", (), 12, 0.5),)
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    rank(candidates, domain="anime", themes=set(), maximum=None,
                         excluded=set(), limit=1, score=lambda item: Score(value))
