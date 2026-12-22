"""Differential checks against the unchanged full-sort implementation."""

import json
import random
import unittest
from unittest.mock import patch

from backend.domains import ranking
from backend.domains.media import Media, Provenance

SOURCE = Provenance("topk-test")
LABELS = ("心 理", "悬疑", "Café", "Drama", "DRAMA", "星", "さくら", "棋局")
REQUESTS = LABELS + ("Cafe\u0301", " 心\t理  ", "  Drama ", "幻", " ")


def generate(rng):
    domain = rng.choice(("movie", "anime"))
    n = rng.choice((0, 1, 3, 12, 40, 80, 150))
    keys = rng.randint(1, max(n, 1))
    items = []
    for i in range(n):
        current = domain if rng.random() < 0.85 else rng.choice(("movie", "anime", "tv", "game"))
        key = f"{current}:test:{rng.randrange(keys)}"
        length = rng.choice((None, 0, 1, 12, 13, 90, 120, 121))
        items.append(Media(
            item_key=key, title=f"样本 {i}", provenance=SOURCE,
            episodes=length if current == "anime" else None,
            minutes=length if current == "movie" else None,
            quality_prior=rng.choice((None, 0, -0.0, 0.25, 0.5, 1, rng.random())),
            themes=rng.sample(LABELS, rng.randrange(4)),
            genres=rng.sample(LABELS, rng.randrange(4)),
            tags=rng.sample(LABELS, rng.randrange(4)),
        ))
    rng.shuffle(items)
    return items, dict(
        domain=domain, themes=set(rng.sample(REQUESTS, rng.choice((0, 0, 1, 3, 6)))),
        excluded={item.item_key for item in items if rng.random() < 0.07},
        maximum=rng.choice((None, None, 1, 12, 90, 120)),
        limit=rng.choice((1, 2, 5, 10, 50, rng.randint(1, 50))),
    )


class TopKTests(unittest.TestCase):
    def test_randomized_equivalence(self):
        for seed in range(1500):
            with self.subTest(seed=seed):
                items, options = generate(random.Random(seed))
                expected = ranking._rank_general(iter(items), **options)
                actual = ranking.rank(iter(items), **options)
                # Also distinguish 0, -0.0 and 0.0 in the API's JSON representation.
                self.assertEqual(json.dumps(actual), json.dumps(expected))

    def test_late_winner_duplicate_and_cutoff_ties(self):
        def movie(key, title, score, tag):
            return Media(item_key=f"movie:test:{key}", title=title, quality_prior=score,
                         tags=(tag,), provenance=SOURCE)

        candidates = [movie(i, str(i), 0.5, "A") for i in range(99, 0, -1)]
        candidates.extend((movie(99, "excluded by theme", 1, "C"),
                           movie(99, "winner", 0.9, "B"),
                           movie(99, "later tie", 0.9, "A")))
        hits = ranking.rank(iter(candidates), domain="movie", themes={"A", "B"},
                            maximum=None, excluded=set(), limit=3)
        self.assertEqual([hit["title"] for hit in hits], ["winner", "1", "10"])
        self.assertEqual(hits[0]["evidence"], ["B"])

    def test_normalization_once_and_evidence_only_for_winners(self):
        items = [Media(item_key=f"anime:test:{i}", title=str(i), provenance=SOURCE,
                       tags=("Café",), themes=("心 理",), genres=("心 理",))
                 for i in range(100)]
        with (patch.object(ranking, "clean", wraps=ranking.clean) as clean,
              patch.object(ranking, "features", wraps=ranking.features) as features,
              patch.object(ranking, "Score", wraps=ranking.Score) as score,
              patch.object(ranking, "Hit", wraps=ranking.Hit) as hit):
            result = ranking.rank(items, domain="anime", themes={"Cafe\u0301", " 心\t理 "},
                                  maximum=None, excluded=set(), limit=3)
        self.assertEqual(clean.call_count, 2)
        self.assertEqual(features.call_count, 3)
        self.assertLessEqual(score.call_count, 3)
        hit.assert_not_called()
        self.assertEqual(result[0]["evidence"], ["Café", "心 理"])

    def test_no_theme_validation_before_first_eligible_item(self):
        item = Media(item_key="movie:test:1", title="片", provenance=SOURCE)
        options = dict(domain="movie", themes={"\ud800"}, excluded=set(), limit=1)
        for fn in (ranking._rank_general, ranking.rank):
            self.assertEqual(fn([item], maximum=120, **options), [])
            with self.assertRaises(UnicodeEncodeError):
                fn([item], maximum=None, **options)

    def test_custom_scoring_and_reranking_see_all_eligible_items(self):
        items = [Media(item_key=f"movie:test:{i}", title=str(i), provenance=SOURCE,
                       quality_prior=i / 10) for i in range(10)]
        options = dict(domain="movie", themes=set(), maximum=None,
                       excluded={"movie:test:5"}, limit=1)
        calls = []

        def scorer(item):
            calls.append(item.title)
            return ranking.Score(-item.quality_prior)

        def reverse(hits):
            self.assertEqual(len(hits), 9)
            return reversed(hits)

        with patch.object(ranking, "nsmallest", side_effect=AssertionError):
            self.assertEqual(ranking.rank(items, score=scorer, **options)[0]["title"], "0")
            self.assertEqual(calls, [item.title for item in items if item.title != "5"])
            self.assertEqual(ranking.rank(items, rerank=reverse, **options)[0]["title"], "0")
            self.assertEqual(ranking.rank(items, score=scorer, rerank=reverse,
                                          **options)[0]["title"], "9")
