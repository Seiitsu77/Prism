"""Anime V1 behavior checks using only invented subjects and explicit likes."""

import json
import random
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.domains.anime import AnimeRanking, STRATEGIES
from ml.anime_pilot import demo, dry_run, inspect_results, normalize, subject

FILTERS = {"domain": "anime", "themes": [], "max_episodes": 12}
PREFIX = "anime:synthetic:"


def audit(rows, likes=(), **kwargs):
    return dry_run(rows, likes, **{"source": "synthetic", "filters": FILTERS, "excluded": [], **kwargs})


def ids(rows):
    return [r["item_key"].split(":")[-1] for r in rows]


class AnimeBehavior(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = demo()

    def rows(self, name, strategy="idf"):
        return self.cases[name]["results"][strategy]["items"]

    def test_swap_likes_outside_the_pool(self):
        for strategy in STRATEGIES:
            for name, first, reason in (("fantasy", "a1", "奇幻"), ("daily", "b1", "日常")):
                result = self.cases[name]
                rows = self.rows(name, strategy)
                self.assertEqual(result["stages"]["excluded"], 2)  # watched and skipped only
                self.assertEqual(ids(rows)[0], first)
                expected = [reason] if strategy == "idf" else ["动画", reason]
                self.assertEqual(rows[0]["evidence"], expected)
                self.assertEqual(result["results"][strategy]["trace"][PREFIX + first]["likes"][reason],
                                 [PREFIX + "like-" + first[0]])

    def test_three_mixed_and_withdrawn(self):
        for strategy in STRATEGIES:
            self.assertEqual(ids(self.rows("three", strategy))[0], "a3")
            self.assertIn("秘境", self.rows("three", strategy)[0]["evidence"])
            self.assertEqual(set(ids(self.rows("mixed", strategy))[:2]), {"a1", "b1"})
            for case in ("tagless", "withdrawn"):
                self.assertEqual(self.rows(case, strategy), self.rows("none", strategy))
        self.assertEqual(self.cases["three"]["stages"]["usable_likes"], 3)
        self.assertNotEqual(ids(self.rows("none")), sorted(ids(self.rows("none"))))

    def test_generic_alone_is_not_personal_evidence(self):
        self.assertEqual(self.rows("generic"), self.rows("none"))
        self.assertTrue(all(not r["evidence"] for r in self.rows("generic")))
        self.assertEqual(self.rows("generic", "jaccard")[0]["evidence"], ["动画"])
        self.assertEqual(ids(self.rows("contrast", "jaccard"))[0], "generic")
        self.assertEqual(ids(self.rows("contrast"))[0], "specific")
        self.assertEqual(self.rows("contrast")[0]["evidence"], ["奇幻"])

    def test_weak_support_and_document_counts(self):
        pool = [subject(str(i), "动画", "动画", "共用") for i in range(9)] + [subject("other", "音乐")]
        pool += [subject("missing")] * 3
        like = subject("seed", "动画", "未见")
        self.assertEqual(audit(pool, [like])["results"]["idf"], audit(pool)["results"]["idf"])
        items, _ = normalize(pool, "synthetic")
        plan = AnimeRanking(items, [])
        self.assertEqual(plan.documents, 10)
        self.assertEqual(plan.df["动画"], 9)
        self.assertEqual(plan.weights["动画"], 0)
        self.assertGreater(plan.weights["音乐"], 0)

    def test_idf_can_break_equal_overlap(self):
        pool = [subject("a", "校园"), subject("b", "侦探"), subject("c", "校园")]
        results = audit(pool, [subject("seed", "校园", "侦探")])["results"]
        self.assertEqual(ids(results["jaccard"]["items"]), ["a", "b", "c"])
        self.assertEqual(ids(results["idf"]["items"]), ["b", "a", "c"])

    def test_contract_eligibility_and_independent_checks(self):
        stages = self.cases["none"]["stages"]
        self.assertEqual([stages[k] for k in ("unique", "excluded", "unknown_episodes", "over_cap",
                                              "eligible", "family_repeats", "family_slots")], [13, 2, 1, 1, 9, 2, 7])
        for name, case in self.cases.items():
            for output in case["results"].values():
                self.assertEqual(output["violations"], dict(hard=0, duplicate=0, family=0, evidence=0))
                rows = output["items"]
                self.assertEqual(len(rows), min(case["stages"]["family_slots"], 5))
                self.assertEqual(rows, sorted(rows, key=lambda r: (-r["score"], r["item_key"])))
                if name == "uncapped":
                    continue
                self.assertFalse(set(ids(rows)) & {"watched", "skipped", "long", "unknown"})
                for family in ({"a1", "a2"}, {"b1", "b2"}):
                    self.assertLessEqual(len(set(ids(rows)) & family), 1)
                for row in rows:
                    self.assertEqual(set(row), {"title", "episodes", "item_key", "score", "evidence"})
                    self.assertTrue(0 < row["episodes"] <= 12)

    def test_archive_does_not_supply_episode_totals(self):
        self.assertEqual(self.cases["uncapped"]["stages"]["eligible"], 3)
        self.assertTrue(all(r["episodes"] is None for r in self.rows("uncapped")))
        stages = self.cases["capped"]["stages"]
        self.assertEqual((stages["unknown_episodes"], stages["over_cap"], stages["eligible"]), (3, 0, 0))
        self.assertEqual(self.rows("capped"), [])
        self.assertEqual(self.rows("capped", "jaccard"), [])

    def test_permutations_likes_dedup_and_user_isolation(self):
        pool = [subject(str(i), str(i % 4), "动画") for i in range(16)]
        pool.append(pool[0])
        likes = [subject("s", "2"), subject("t", "1"), pool[4]]
        expected = audit(pool, likes, limit=50)["results"]
        self.assertNotIn("4", ids(expected["idf"]["items"]))
        self.assertEqual(len(expected["idf"]["items"]), 15)  # unknown families are independent
        rng = random.Random(38)
        for _ in range(10):
            rng.shuffle(pool)
            rng.shuffle(likes)
            other = audit(pool, [subject("other", "3")], limit=50)
            self.assertEqual(other["results"]["idf"]["items"][0]["evidence"], ["3"])
            actual = audit(pool, likes * 2, limit=50)
            self.assertEqual(actual["results"], expected)
            self.assertEqual(actual["stages"]["usable_likes"], 3)

    def test_scoring_hook_uses_only_current_snapshot_and_explicit_likes(self):
        pool = [subject("a", "甲"), subject("b", "乙"), subject("c", "丙")]
        items, _ = normalize(pool, "synthetic")
        liked, _ = normalize([subject("a", "乙"), subject("s", "丙")], "synthetic")
        ranker = AnimeRanking(items, liked)
        self.assertEqual(ranker.score(items[1]).evidence, ())
        self.assertEqual(ranker.score(items[2]).evidence, ("丙",))
        with self.assertRaises(ValueError):
            ranker.score(liked[0])
        self.assertEqual(ids(ranker.recommend(filters=FILTERS, limit=5, excluded=[])), ["c", "b"])
        del pool[0]
        report = audit(pool, [subject("s", "丙"), subject("s", "乙")])
        self.assertEqual(report["stages"]["usable_likes"], 0)
        self.assertEqual(report["results"], audit(pool)["results"])

    def test_filter_evidence_has_priority_and_separate_origin(self):
        pool = [dict(subject("a", "奇幻"), themes=["森林"]), subject("b", "生活"), subject("c", "森林")]
        report = audit(pool, [subject("seed", "奇幻")], filters={**FILTERS, "themes": [" 森林 "]})
        self.assertEqual(report["stages"]["theme_mismatch"], 1)
        for out in report["results"].values():
            self.assertEqual(ids(out["items"]), ["a", "c"])
            self.assertEqual([r["evidence"] for r in out["items"]], [["森林"], ["森林"]])
            self.assertEqual(out["trace"][PREFIX + "a"]["likes"], {"奇幻": [PREFIX + "seed"]})
            self.assertEqual(out["trace"][PREFIX + "c"], {"filter": ["森林"], "likes": {}})

    def test_no_features_empty_pool_and_invalid_queries(self):
        blank = audit([])
        self.assertIsNone(blank["stages"]["features"]["rate"])
        self.assertEqual(blank["results"]["idf"]["items"], [])
        pool = [subject(str(i)) for i in range(12)]
        cold = audit(pool)["results"]["idf"]
        self.assertEqual(cold, audit(pool, [subject("seed", "不存在")])["results"]["idf"])
        self.assertNotEqual(cold["items"], audit(pool, seed="another")["results"]["idf"]["items"])
        for filters in ({**FILTERS, "domain": "movie"}, {**FILTERS, "max_episodes": 0},
                        {**FILTERS, "max_minutes": 20}):
            with self.assertRaises(ValueError):
                audit(pool, filters=filters)

    def test_conflicts_invalid_titles_and_zero(self):
        pool = [None, subject("a", "甲"), subject("a", "乙"), subject("zero", episodes=0),
                dict(subject("bad"), title="  "), {"item_key": "movie:demo:1", "title": "电影"}]
        report = audit(pool, [subject("a", "甲")])
        self.assertEqual(report, audit(pool[::-1], [subject("a", "甲")]))
        self.assertEqual(report["catalog"], dict(input=6, malformed=2, other_domain=1, normalized=3,
                                                titles=dict(n=4, missing=1, rate=0.25), duplicate_rows=1))
        stages = report["stages"]
        self.assertEqual((stages["conflicting_keys"], stages["usable_likes"], stages["unknown_episodes"]),
                         (1, 0, 1))
        self.assertEqual(stages["eligible"], 0)

    def test_inspector_detects_corrupted_rows(self):
        items, _ = normalize([subject("a", "甲", family="x")], "synthetic")
        plan = AnimeRanking(items, [])
        row = {"item_key": PREFIX + "a", "evidence": ["编造"]}
        result = inspect_results(plan, "idf", [row, row, {"item_key": "bad"}], plan.items, [])
        self.assertEqual(result["violations"], dict(hard=1, duplicate=1, family=1, evidence=2))

    def test_cli_invented_archive(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "in.jsonl"
            likes = Path(temp) / "likes.jsonl"
            rows = [{"type": 2, "id": i, "name": str(i), "tags": [{"name": str(i % 2)}]} for i in range(1, 5)]
            path.write_text("broken\n" + "\n".join(map(json.dumps, rows)), encoding="utf-8")
            likes.write_text(json.dumps(rows[0]), encoding="utf-8")
            args = [sys.executable, "-B", "-S", "-m", "ml.anime_pilot", "audit", str(path),
                    "--source", "bangumi", "--likes", str(likes), "--exclude", "anime:bangumi:2"]
            report = json.loads(subprocess.check_output(args, cwd=Path(__file__).resolve().parents[2]))
            self.assertEqual(report["catalog"]["malformed"], 1)
            self.assertEqual(report["stages"]["excluded"], 2)
            self.assertEqual(ids(report["results"]["idf"]["items"]), ["3", "4"])
