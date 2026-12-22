"""Integration boundary regressions using only synthetic, source-shaped records."""

import io
import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from backend.domains import MODEL_VERSION, recommend, recommend_from
from backend.domains.media import Media, Provenance
from backend.domains.ranking import TagSimilarity, match_themes
from ml.adapters import BangumiArchiveAdapter, MovieLensAdapter, TMDBMovieAdapter
from ml.ingest import ingest


class AdapterPipelineTests(unittest.TestCase):
    def setUp(self):
        self.anime = BangumiArchiveAdapter().normalize({
            "id": 8, "type": 2, "name": "棋盘岛", "tags": [{"name": " 心理博弈 "}],
            "meta_tags": ["群像", "心理博弈"],
        }, snapshot="archive-test")
        self.movie = TMDBMovieAdapter().normalize({
            "id": 8, "title": "纸风车", "runtime": 90, "genres": [
                {"id": 5, "name": "悬疑"}, {"id": 2, "name": "Café  noir"},
            ],
        }, snapshot="details-test")

    def test_public_pipeline_matches_source_labels_and_keeps_v2_shape(self):
        with patch("backend.domains.CATALOG", (self.anime, self.movie)):
            anime = recommend(filters={"domain": "anime", "themes": ["心理博弈", "悬疑"]},
                              limit=10, excluded=["movie:tmdb:8"])
            movies = recommend(filters={"domain": "movie", "themes": ["悬疑"],
                                        "max_minutes": 90}, limit=10, excluded=[])
        self.assertEqual(anime, [{"item_key": "anime:bangumi:8", "title": "棋盘岛",
                                  "score": 0.0, "evidence": ["心理博弈"], "episodes": None}])
        self.assertEqual(movies, [{"item_key": "movie:tmdb:8", "title": "纸风车",
                                   "score": 0.0, "evidence": ["悬疑"], "minutes": 90}])
        self.assertEqual((self.anime.themes, self.anime.genres, self.movie.themes,
                          self.movie.tags), ((), (), (), ()))
        self.assertIn("心理博弈", self.anime.tags)
        self.assertIn("悬疑", self.movie.genres)

    def test_normalized_exact_matches_only_and_no_duplicate_evidence(self):
        item = replace(self.movie, themes=("谜题", "悬疑"), tags=("悬疑", "棋局"))
        terms = ["谜题", " Cafe\u0301\tnoir ", "悬疑", "悬疑", "未知"]
        self.assertEqual(match_themes(item, terms), ("Café noir", "悬疑", "谜题"))
        self.assertEqual(match_themes(item, ["悬", "推理", "纸风车", "café noir"]), ())
        hits = recommend_from(
            catalog=lambda: [item], filters={"domain": "movie", "themes": terms},
            limit=1, excluded=[], score=TagSimilarity(frozenset({"棋局"})),
        )
        self.assertEqual(hits[0]["evidence"], ["Café noir", "悬疑", "谜题"])

    def test_matching_labels_do_not_bypass_constraints(self):
        for filters, excluded in (
            ({"domain": "movie", "themes": ["悬疑"], "max_minutes": 89}, []),
            ({"domain": "anime", "themes": ["群像"], "max_episodes": 10}, []),
            ({"domain": "movie", "themes": ["悬疑"]}, [self.movie.item_key]),
            ({"domain": "anime", "themes": ["悬疑"]}, []),
            ({"domain": "movie", "themes": ["推理"]}, []),
        ):
            with self.subTest(filters=filters, excluded=excluded):
                self.assertEqual(recommend_from(
                    catalog=lambda: [self.movie, self.anime], filters=filters,
                    excluded=excluded, limit=10,
                ), [])

    def test_version_available_for_snapshots(self):
        self.assertEqual(MODEL_VERSION, "prism-prior-2.1.1")


class DatabaseExportTests(unittest.TestCase):
    def test_media_items_columns_and_json_types(self):
        item = Media(
            item_key="tv:test:1", title="光之河", provenance=Provenance("rev-7", ("title",)),
            creators=("纸船工作室",), metadata_json='{"part": {"index": 0}}',
            episodes=12, minutes=40, relations=("tv:test:2",),
        )
        row = item.to_database_record()
        self.assertEqual(set(row), set(
            "item_key domain source external_id title original_title alternative_titles "
            "description genres themes tags creators studios release_year family_id "
            "quality_prior popularity rating_count episodes minutes platforms "
            "metadata_json provenance schema_version".split()
        ))
        self.assertEqual(json.loads(json.dumps(row, allow_nan=False)), row)
        self.assertEqual(row["creators"], ["纸船工作室"])
        self.assertEqual(row["metadata_json"], {"part": {"index": 0}})
        self.assertEqual((row["episodes"], row["minutes"]), (12, 40))
        self.assertEqual(row["provenance"], {
            "dataset": "test", "snapshot": "rev-7", "source_revision": "rev-7",
            "semantic_fields": ["title"], "untyped_relations": ["tv:test:2"],
        })
        row["creators"].clear()
        row["metadata_json"]["part"].clear()
        self.assertEqual(item.to_database_record()["metadata_json"]["part"], {"index": 0})
        self.assertEqual(item.creators, ("纸船工作室",))

    def test_zero_unknown_and_raw_snapshot(self):
        item = TMDBMovieAdapter().normalize({
            "id": 3, "title": "空白环", "runtime": 0, "vote_count": 0,
        }, snapshot="details-8")
        original = item.record()
        row = item.to_database_record()
        self.assertIsNone(row["episodes"])
        self.assertIsNone(row["minutes"])
        self.assertEqual(row["rating_count"], 0)
        self.assertEqual(row["metadata_json"], {})
        self.assertEqual(row["creators"], [])
        self.assertEqual(row["provenance"]["raw_durations"], {"minutes": 0})
        self.assertEqual(row["provenance"]["source_revision"], "details-8")
        self.assertEqual(original, item.record())
        self.assertEqual(item.minutes, 0)
        self.assertIsNone(item.metadata_json)
        unknown = replace(item, minutes=None).to_database_record()
        self.assertNotIn("raw_durations", unknown["provenance"])

    def test_cli_database_mode_is_opt_in(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fixture.jsonl"
            path.write_text('{"id":7,"title":"纸岛","runtime":0,"vote_count":0}\n',
                            encoding="utf-8")
            command = [sys.executable, "-S", "-m", "ml.ingest", "tmdb", str(path),
                       "--snapshot", "source-1"]
            for flags, expected in (([], 0), (["--database"], None)):
                proc = subprocess.run(command + flags, capture_output=True, encoding="utf-8",
                                      cwd=Path(__file__).resolve().parents[2])
                self.assertEqual(proc.returncode, 0, proc.stderr)
                row = json.loads(proc.stdout)
                self.assertEqual(row["minutes"], expected)
                self.assertEqual(row["rating_count"], 0)
                self.assertEqual(row["metadata_json"], {} if flags else None)

    def test_database_mode_handles_zero_episodes_and_rejects_research_rows(self):
        output = io.StringIO()
        ingest(io.StringIO('{"item_key":"anime:test:3","title":"纸岛","episodes":0}\n'),
               source="synthetic", snapshot="v1", database=True, output=output,
               errors=io.StringIO())
        row = json.loads(output.getvalue())
        self.assertIsNone(row["episodes"])
        self.assertEqual(row["provenance"]["raw_durations"], {"episodes": 0})
        original = output.getvalue()
        research = MovieLensAdapter().normalize(
            {"movieId": "1", "title": "风", "genres": ""}, snapshot="offline"
        )
        self.assertFalse(hasattr(research, "to_database_record"))
        with self.assertRaisesRegex(ValueError, "research-only"):
            ingest(io.StringIO("movieId,title,genres\n1,风,Drama\n"),
                   source="movielens", snapshot="offline", database=True,
                   output=output, errors=io.StringIO())
        self.assertEqual(output.getvalue(), original)
