import random
import unittest
from dataclasses import replace
from importlib.util import find_spec
from itertools import islice
from unittest.mock import patch

from backend.domains.media import Media, Provenance
from backend.domains.ranking import Hit, Score
from backend.domains.structured import StructuredTaste, mmr, recommend_movies, redundancy


def movie(key, **fields):
    return Media(item_key=f"movie:test:{key}", title=str(key),
                 provenance=Provenance("synthetic"), **fields)


def recommend(items, liked=(), *, themes=(), cap=None, excluded=(), **kwargs):
    filters = dict(domain="movie", themes=list(themes))
    if cap:
        filters["max_minutes"] = cap
    return recommend_movies(catalog=lambda: items, liked=liked, filters=filters, limit=10,
                            excluded=list(excluded), **kwargs)


class TasteTests(unittest.TestCase):
    @staticmethod
    def phase4_fixture():
        likes = [movie(7, genres=["科幻", "冒险"], creators=["甲"], studios=["乙"],
                       family_id="s", release_year=2000, minutes=90),
                 movie(8, genres=["喜剧", "冒险"], release_year=1990)]
        pool = [movie(1, genres=["科幻"], creators=["甲"], studios=["乙"],
                      family_id="s", release_year=2002, minutes=95),
                movie(2, genres=["喜剧"], release_year=1988),
                movie(3, genres=["冒险"]), movie(4, creators=["甲"]),
                movie(5, genres=["冒险"]), movie(6)]
        return likes, pool

    def test_phase4_preserves_v2_scores_and_order(self):
        likes, pool = self.phase4_fixture()
        taste = StructuredTaste(likes)
        # Captured on 9bbdec6 before adding reference attribution.
        scores = [0.39016666666666666, 0.2442348008385744, 0.21917808219178078,
                  0.15254237288135594, 0.21917808219178078, 0.0]
        self.assertEqual([taste.score(m).value for m in pool], scores)
        for diversify in (False, True):
            slate = recommend(pool, likes, diversify=diversify)
            order = [1, 2, 3, 5, 4, 6]
            self.assertEqual([r["item_key"] for r in slate], [f"movie:test:{i}" for i in order])
            self.assertEqual([r["score"] for r in slate],
                             [1 / rank if diversify else scores[i-1] for rank, i in enumerate(order, 1)])

    def test_multiple_interests_duplicates_and_support(self):
        a = movie(1, genres=["喜剧"], release_year=1970)
        b = movie(2, genres=["恐怖"], release_year=2020)
        c = movie(3, genres=["喜剧"], release_year=1970)
        target = movie(4, genres=["喜剧"], release_year=1970)
        one = StructuredTaste([a])
        both = StructuredTaste([b, a])
        self.assertEqual(one.score(target), StructuredTaste([a, a]).score(target))
        self.assertLessEqual(one.score(target).value, 1/3)
        self.assertGreater(both.score(target).value, one.score(target).value)
        self.assertGreater(StructuredTaste([a, c]).score(target).value, both.score(target).value)
        other = replace(b, item_key="movie:test:5")
        self.assertEqual(both.score(target).value, both.score(other).value)
        self.assertEqual(both.explain(target), StructuredTaste([a, b]).explain(target))
        self.assertGreater(both.score(target).value, both.score(replace(target, release_year=2020)).value)

    def test_contributions_and_missingness(self):
        liked = movie(1, genres=["喜剧"], creators=["甲"], studios=["乙"],
                      minutes=100, release_year=1999, family_id="42")
        taste = StructuredTaste([liked])
        full = replace(liked, item_key="movie:test:2")
        detail = taste.explain(full)
        self.assertTrue(all(x > 0 for x in detail.parts))
        self.assertAlmostEqual(sum(detail.parts), detail.relevance)
        self.assertEqual(detail.evidence, ("喜剧",))
        missing = movie(3, creators=["甲"])
        self.assertGreater(taste.score(missing).value, 0)
        self.assertEqual(taste.score(missing).evidence, ())
        self.assertLess(taste.score(missing).value, detail.relevance)
        self.assertEqual(taste.score(movie(4)).value, 0)
        self.assertEqual(taste.score(movie(5, minutes=0)).value, 0)
        unknown = replace(full, studios=())
        mismatch = replace(full, studios=("丙",))
        self.assertGreaterEqual(taste.score(unknown).value, taste.score(mismatch).value)
        self.assertEqual(taste.score(full), taste.score(replace(
            full, quality_prior=1.0, rating_count=99999, popularity=1e9, metadata_json='{"awards":999}')))
        self.assertEqual(taste.explain(replace(full, item_key="movie:other:2")).parts.family, 0)

    def test_minimal_state_and_domain(self):
        anime = Media(item_key="anime:test:a", title="a", genres=["喜剧"],
                      provenance=Provenance("test"))
        self.assertEqual(StructuredTaste([anime, movie(1)]).confidence, 0)
        self.assertEqual(StructuredTaste([movie(2, genres=["喜剧"])]).score(anime).value, 0)
        with self.assertRaises(ValueError):
            recommend_movies(catalog=lambda: (), filters={"domain": "anime", "themes": []},
                             limit=1, excluded=[], liked=[])


class EvidenceTests(unittest.TestCase):
    filters = {"domain": "movie", "themes": []}

    def test_best_reference_and_positive_parts_only(self):
        a = movie("a", genres=["奇幻"], creators=["甲"], studios=["丙"])
        b = movie("b", genres=["科幻"], creators=["乙"], studios=["丁"])
        item = movie("c", genres=["奇幻"], creators=["甲", "乙"], studios=["丁"])
        taste = StructuredTaste([b, a, a])
        detail = taste.explain(item)
        self.assertEqual(detail.reference_key, a.item_key)
        self.assertEqual(set(detail.positive), {"genres", "repetition", "creators"})
        self.assertAlmostEqual(sum(detail.positive.values()), detail.relevance)
        shown = taste.explain_shown([item], filters=self.filters, version="structured-movie-2")
        pref = shown[item.item_key].preference
        self.assertEqual((pref.reference_key, pref.genres, pref.creators, pref.studios),
                         (a.item_key, ("奇幻",), ("甲",), ()))
        self.assertNotIn("director", pref._fields)
        # A tie keeps the lexicographically first active key, regardless of recency.
        twin = replace(a, item_key="movie:test:z")
        for likes in ([twin, a], [a, twin]):
            self.assertEqual(StructuredTaste(likes).explain(item).reference_key, a.item_key)

    def test_weak_positive_is_not_a_display_reason(self):
        taste = StructuredTaste([movie("a", release_year=2000, minutes=100)])
        near = movie(1, release_year=2005, minutes=110)
        far = movie(2, release_year=1900, minutes=240)
        same = movie(3, minutes=100)
        blank = movie(4)
        self.assertEqual(set(taste.explain(far).positive), {"year", "minutes"})
        self.assertIsNone(taste.explain(blank).reference_key)
        shown = taste.explain_shown([near, far, same, blank], filters=self.filters, version="structured-movie-2")
        self.assertIsNone(shown[near.item_key].preference)
        self.assertIsNone(shown[far.item_key].preference)
        self.assertIsNone(shown[same.item_key].preference)
        self.assertIsNone(shown[blank.item_key].preference)
        self.assertFalse(shown[blank.item_key].exploration)

    def test_date_and_length_are_only_supplementary_even_with_filter_or_mmr(self):
        liked = movie("a", release_year=2000, minutes=100)
        item = movie(1, themes=["合成"], release_year=2000, minutes=100)
        filters = dict(domain="movie", themes=["合成"], max_minutes=100)
        taste = StructuredTaste([liked])
        raw = taste.explain(item)
        self.assertEqual(set(raw.positive), {"year", "minutes"})
        self.assertEqual(raw.reference_key, liked.item_key)
        self.assertEqual(taste.score(item).value, raw.relevance)
        for version in ("structured-movie-2", "structured-movie-2+mmr-1"):
            facts = taste.explain_shown([item], filters=filters, version=version)[item.item_key]
            self.assertEqual(facts.themes, ("合成",))
            self.assertIsNone(facts.preference)
            self.assertIsNone(facts.exploration)

    def test_each_substantive_match_allows_only_gaps_within_display_limits(self):
        for fields in (dict(genres=["喜剧"]), dict(creators=["甲"]), dict(studios=["乙"]), dict(family_id="s")):
            liked = movie("a", release_year=2000, minutes=100, **fields)
            taste = StructuredTaste([liked])
            for year, minutes, expected in ((2000, 100, (0, 0)), (1997, 110, (3, 10)),
                                            (2004, 90, (None, 10)), (2003, 89, (3, None)),
                                            (1995, 111, (None, None))):
                with self.subTest(fields=fields, year=year, minutes=minutes):
                    item = movie(1, release_year=year, minutes=minutes, **fields)
                    facts = taste.explain_shown([item], filters=self.filters, version="structured-movie-2")
                    pref = facts[item.item_key].preference
                    self.assertEqual((pref.year_gap, pref.minute_gap), expected)
                    self.assertEqual(pref.reference_key, liked.item_key)
                    self.assertGreater(taste.explain(item).parts.year, 0)

    def test_unavailable_winner_does_not_promote_a_tied_reference_until_new_ranking(self):
        a, b = (movie(key, genres=["奇幻"]) for key in ("a", "b"))
        item = movie(1, genres=["奇幻"])
        original = StructuredTaste([b, a])
        args = dict(filters=self.filters, version="structured-movie-2")
        self.assertEqual(original.explain(item).reference_key, a.item_key)
        for allowed in (set(), {b.item_key}):
            facts = original.explain_shown([item], **args, allowed_reference_keys=allowed)
            self.assertIsNone(facts[item.item_key].preference)
        # A single longer key must never grant a shorter key by substring membership.
        with self.assertRaises(ValueError):
            original.explain_shown([item], **args, allowed_reference_keys=a.item_key + "2")
        self.assertEqual(original.explain(item).reference_key, a.item_key)
        after_undo = StructuredTaste([b]).explain_shown([item], **args, allowed_reference_keys={b.item_key})
        self.assertEqual(after_undo[item.item_key].preference.reference_key, b.item_key)
        self.assertIsNone(StructuredTaste([]).explain_shown([item], **args)[item.item_key].preference)

    def test_filter_mmr_and_exploration_are_separate(self):
        liked = movie(1, genres=["喜剧"], studios=["乙"], family_id="s")
        item = movie(2, genres=["喜剧", "动作"], studios=["乙"], family_id="s", minutes=90, release_year=1992)
        filters = dict(domain="movie", themes=[" 动作 "], max_minutes=90)
        taste = StructuredTaste([liked])
        with patch.object(taste, "explain", wraps=taste.explain) as explain:
            taste.score(item)
            explain.assert_not_called()
            result = taste.explain_shown([item], filters=filters, version="structured-movie-2+mmr-1")
            explain.assert_called_once_with(item)
        info = result[item.item_key]
        self.assertEqual((info.themes, info.max_minutes), (("动作",), 90))
        self.assertTrue(info.mmr_applied and info.preference.same_family)
        self.assertEqual(info.preference.studios, ("乙",))
        self.assertEqual(info.preference.genres, ("喜剧",))
        cold = StructuredTaste([]).explain_shown([item], filters=filters, version="cold-start-1")[item.item_key]
        self.assertEqual(cold.exploration.genres, item.genres)
        self.assertEqual(cold.exploration.decade, 1990)
        self.assertFalse(cold.mmr_applied)
        self.assertEqual(cold.themes, ("动作",))
        self.assertIsNone(cold.preference)
        for invalid in ([item, item], [liked], [replace(item, minutes=None)], [replace(item, genres=())]):
            with self.assertRaises(ValueError):
                taste.explain_shown(invalid, filters=filters, version="structured-movie-2")
        with self.assertRaises(ValueError):
            taste.explain_shown([item], filters=filters, version="unknown")

    def test_out_of_pool_like_changes_first_and_undo_removes_reference(self):
        a, b = movie("a", genres=["科幻"]), movie("b", genres=["喜剧"])
        pool = [movie(1, genres=["科幻"]), movie(2, genres=["喜剧"]),
                movie(3, genres=["冒险"], release_year=2000)]
        initial = recommend(pool)
        self.assertEqual(initial[0]["item_key"], pool[2].item_key)
        for liked, target in ((a, pool[0]), (b, pool[1])):
            rows = recommend(pool, [liked])
            self.assertEqual(rows[0]["item_key"], target.item_key)
            self.assertEqual(rows, recommend(pool, [liked, liked]))
            self.assertEqual(StructuredTaste([liked]).explain(target).reference_key, liked.item_key)
            self.assertIsNone(StructuredTaste([]).explain(target).reference_key)
            self.assertEqual(recommend(pool, []), initial)


class SlateTests(unittest.TestCase):
    def test_hard_constraints_before_selection(self):
        liked = movie(1, genres=["喜剧"], creators=["甲"], minutes=100)
        valid = [replace(liked, item_key=f"movie:test:{i}", family_id=f"family{i//2}")
                 for i in range(2, 30)]
        invalid = [
            movie(30, genres=["喜剧"], minutes=101), movie(31, genres=["喜剧"]),
            movie(32, genres=["喜剧", "恐怖"], minutes=90), movie(33, minutes=90),
            movie(34, genres=["动作"], minutes=90),
            replace(liked, item_key="anime:test:35"),
        ]
        hidden = [x.item_key for x in valid[:4]]
        for likes, diversify in (([liked], False), ([liked], True), ([], False)):
            result = recommend([liked, *invalid, *valid, *valid], likes, cap=100,
                               themes=[" 喜剧 "], avoided=[" 恐怖 "],
                               excluded=hidden + [liked.item_key], diversify=diversify)
            self.assertEqual(len(result), 10)
            self.assertEqual(result, sorted(result, key=lambda r: (-r["score"], r["item_key"])))
            families = {m.item_key: m.family_id for m in valid[4:]}
            self.assertEqual(len({families[r["item_key"]] for r in result}), 10)
            for row in result:
                self.assertEqual(row["evidence"], ["喜剧"])
                self.assertEqual(set(row), {"item_key", "score", "evidence", "minutes", "title"})

    def test_automatic_liked_exclusion_and_avoid_unknown(self):
        a, b = movie(1, genres=["喜剧"]), movie(2, genres=["动作"])
        self.assertEqual([r["item_key"] for r in recommend(
            [a, b, movie(3)], [a], avoided=["恐怖"])], [b.item_key])
        self.assertEqual(recommend([a], [a]), [])
        self.assertEqual(recommend([a, b], themes=["犯罪"]), [])

    def test_cold_and_no_match_replay(self):
        items = [movie(i, genres=[str(i % 4)], release_year=1960+10*(i % 5)) for i in range(100)]
        original = recommend(items, seed="a")
        self.assertEqual(original, recommend(reversed(items), seed="a", diversify=True))
        self.assertEqual(original, recommend(items, [movie(101, creators=["甲"])], seed="a"))
        self.assertNotEqual(original, recommend(items, seed="b"))
        self.assertTrue(all(not r["evidence"] for r in original))

    def test_explicit_match_takes_precedence_over_preference(self):
        liked = movie(1, genres=["喜剧"])
        item = movie(2, genres=["喜剧", "恐怖"])
        result = recommend([item], [liked], themes=["恐怖"], diversify=True)[0]
        self.assertEqual(result["evidence"], ["恐怖"])
        self.assertEqual(result["score"], 1.0)
        self.assertLess(StructuredTaste([liked]).explain(item).relevance, 1.0)

    def test_mmr_reaches_beyond_top_k_and_prefers_novel_items(self):
        ordered = [Hit(movie(i, genres=["喜剧"]), Score(1)) for i in range(80)]
        last = Hit(movie(99, genres=["恐怖"]), Score(0.95))
        slate = list(islice(mmr([*ordered, last]), 2))
        self.assertEqual(slate[1].item, last.item)
        self.assertEqual(last.score.value, 0.95)
        self.assertEqual(slate[1].score.value, 0.5)

    def test_lazy_mmr_matches_full_greedy(self):
        rng = random.Random(2501)
        for _ in range(100):
            pool = []
            for i in range(rng.randrange(1, 35)):
                m = movie(i, genres=rng.sample(["a", "b", "c"], rng.randrange(4)),
                          family_id=rng.choice([None, "f", "g"]),
                          creators=[str(rng.randrange(4))], studios=[str(rng.randrange(3))],
                          release_year=rng.choice([None, 1988, 1992]))
                pool.append(Hit(m, Score(rng.randrange(6)/5)))
            pool.sort(key=lambda h: (-h.score.value, h.item.item_key))
            actual = [h.item for h in mmr(pool)]
            selected = []
            penalty = pool[0].score.value / 3

            def priority(h):
                sim = max((redundancy(h.item, s) for s in selected), default=0.0)
                return (penalty * sim - h.score.value, -h.score.value, h.item.item_key)

            while pool:
                best = min(pool, key=priority)
                selected.append(best.item)
                pool.remove(best)
                if best.item.family_id:
                    pool = [h for h in pool if h.item.family_id != best.item.family_id]
            self.assertEqual(actual, selected)


@unittest.skipUnless(all(find_spec(p) for p in ("pydantic", "sqlalchemy", "fastapi", "pgvector")),
                     "requires the offline app adapter dependencies")
class BenchmarkTests(unittest.TestCase):
    def test_aggregate_metrics_and_missing_labels(self):
        from ml.structured_benchmark import Case, Stats, ild, summary

        case = Case("one", 0, (), ())
        self.assertIsNone(ild([movie(1), movie(2, genres=["a"])]))
        self.assertEqual(ild([movie(1), movie(2, genres=["a"]), movie(3, genres=["b"])]), 1)
        first = Stats(case, frozenset(range(10)), 7, None, None, None, 1, 1, 0, 2)
        second = replace(first, keys=frozenset(range(5, 15)), diversity=0.3, repeats=0, ms=4)
        result = summary([first, second])
        self.assertEqual(result["overlap"], 0.5)
        self.assertEqual(result["distinct"], 15)
        self.assertEqual(result["repeat"], 0.05)
        self.assertEqual(result["known"], 1)
        self.assertEqual(result["ild"], 0.3)
        self.assertIsNone(result["hit"])
        self.assertEqual((result["p50"], result["p95"]), (2, 4))

    def test_actual_adapter_and_raw_ties(self):
        from ml.structured_benchmark import Case, eligible, observe, raw_ties, run

        items = [movie(n, genres=["喜剧"], minutes=85, release_year=1980+n) for n in range(15)]
        case = Case("test", 0, (items[0],), ("喜剧",), (items[1].item_key,), True)
        by_key = {m.item_key: m for m in items}
        pool = list(eligible(case, items))
        ties = raw_ties(case, pool)
        self.assertEqual(ties, {"A": 13, "B": 1, "C": 1})
        for method in "ABC":
            slate = run(method, case, items)
            row = observe(case, slate, {m.item_key for m in pool}, by_key, ties[method], 0)
            self.assertEqual(row.violations, 0)
            self.assertEqual(row.hit, 1.0)
            self.assertEqual(slate, run(method, case, list(reversed(items))))
