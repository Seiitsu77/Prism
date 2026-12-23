import unittest
from dataclasses import replace

from backend.domains import recommend_from
from backend.domains.cold_start import ColdStart
from backend.domains.media import Media, Provenance
from ml.cold_start_benchmark import evaluate


def movie(i, genre="悬疑", year=2001, **kw):
    return Media(item_key=f"movie:test:{i:03d}", title=f"纸城{i}", genres=(genre,),
                 release_year=year, provenance=Provenance("synthetic-1"), **kw)


def rank(items, n, policy, **options):
    return recommend_from(catalog=lambda: items, filters=options.get("filters", dict(domain="movie", themes=[])),
                          excluded=options.get("excluded", []), limit=n, score=policy.score,
                          rerank=policy.rerank)


class ColdStartTests(unittest.TestCase):
    def test_whole_pool_order_and_default(self):
        items = [movie(i) for i in range(30)]
        policy = ColdStart()
        items.sort(key=lambda x: -policy.score(x).value)
        last = items[-1] = replace(items[-1], genres=("喜剧",), release_year=1951)
        default = recommend_from(catalog=lambda: items, filters=dict(domain="movie", themes=[]),
                                 limit=2, excluded=[])
        self.assertEqual([x["item_key"] for x in default], ["movie:test:000", "movie:test:001"])
        result = rank(items, 2, policy)
        self.assertEqual(result[1]["item_key"], last.item_key)
        self.assertEqual(result, rank(items[::-1], 2, policy))
        self.assertEqual(result, rank(items, 5, policy)[:2])
        self.assertGreater(result[0]["score"], result[1]["score"])
        self.assertEqual(result[0]["evidence"], [])

    def test_filters_exclusions_franchise_and_evidence(self):
        items = [movie(1, minutes=91), movie(2), movie(3, "喜剧", minutes=75),
                 movie(4, minutes=90, family_id="A"), movie(5, minutes=70, family_id="A"),
                 movie(6, minutes=80), movie(7, minutes=80), movie(8, minutes=80),
                 Media(item_key="anime:test:1", title="异域", genres=("悬疑",),
                       provenance=Provenance("synthetic-1"))]
        out = rank(items+[items[6]], 10, ColdStart(), excluded=[items[5].item_key],
                   filters=dict(domain="movie", themes=[" 悬疑 "], max_minutes=90))
        self.assertEqual(len(out), 3)
        self.assertTrue(all(x["minutes"] <= 90 and x["evidence"] == ["悬疑"] for x in out))
        self.assertEqual(len({x["item_key"] for x in out} & {items[3].item_key, items[4].item_key}), 1)

    def test_prominence_is_soft_and_statistics_do_not_score(self):
        items = [movie(i) for i in range(10)]
        keys = frozenset(i.item_key for i in items[:6])
        policy = ColdStart(prominent_keys=keys)
        results = rank(items, 10, policy)
        self.assertEqual(sum(x["item_key"] in keys for x in results[:5]), 1)
        self.assertEqual(len(results), 10)
        self.assertEqual(results, rank([replace(x, popularity=999, rating_count=111,
                                                metadata_json='{"awards":999}') for x in items], 10, policy))
        with self.assertRaises(ValueError):
            ColdStart(genre_weight=float("nan"))

    def test_synthetic_scenarios(self):
        for order in ("clustered", "interleaved"):
            result = evaluate(order, repeats=1)
            cold = result["cold"]
            self.assertEqual((cold["violations"], cold["franchise_duplicates"]), (0, 0))
            self.assertEqual(cold["returned"], result["prior_distinct"]["returned"])
            self.assertGreater(cold["diversity"], result["prior"]["diversity"])
            self.assertGreater(cold["decades"], result["prior"]["decades"])
