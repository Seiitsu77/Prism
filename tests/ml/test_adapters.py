import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from backend.domains.media import Media
from ml.adapters import BangumiArchiveAdapter, MovieLensAdapter, TMDBMovieAdapter
from ml.ingest import ingest


def run(source, text, after=0):
    output, errors = io.StringIO(), io.StringIO()
    stats = ingest(io.StringIO(text), source=source, snapshot="fixture-v1",
                   output=output, errors=errors, after=after)
    return stats, [json.loads(row) for row in output.getvalue().splitlines()], errors.getvalue()


class AdapterTests(unittest.TestCase):
    def test_local_cli_handles_utf8_and_exit_status(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic input.jsonl"
            command = [sys.executable, "-S", "-m", "ml.ingest", "tmdb", str(path),
                       "--snapshot", "synthetic-v1"]
            good = '{"id":99,"title":"纸山"}\n'
            for text, status in ((good, 0), (good + "invalid\n", 1)):
                path.write_text(text, encoding="utf-8-sig")
                proc = subprocess.run(command, capture_output=True, encoding="utf-8",
                                      cwd=Path(__file__).resolve().parents[2])
                self.assertEqual(proc.returncode, status, proc.stderr)
                self.assertEqual(json.loads(proc.stdout)["title"], "纸山")
                self.assertEqual(json.loads(proc.stderr.splitlines()[-1])["malformed"], status)

    def test_bangumi_subject_and_domain_collision(self):
        item = BangumiArchiveAdapter().normalize({
            "id": 42, "type": 2, "name": "銀の盤", "name_cn": " 银色棋盘 ",
            "summary": "一局\n棋", "date": "2024-02-29", "score": 7.5,
            "tags": [{"name": "试验", "count": 4}], "meta_tags": ["推理", "试验"],
            "series": True,
        }, snapshot="v1")
        other = TMDBMovieAdapter().normalize({"id": 42, "title": "棋"}, snapshot="v1")
        self.assertNotEqual(item.item_key, other.item_key)
        self.assertEqual(item.item_key, "anime:bangumi:42")
        self.assertEqual((item.title, item.original_title), ("银色棋盘", "銀の盤"))
        self.assertEqual((item.description, item.release_year), ("一局 棋", 2024))
        self.assertEqual(item.tags, ("推理", "试验"))
        self.assertEqual(item.quality_prior, 0.75)
        self.assertIsNone(item.family_id)
        self.assertIsNone(item.episodes)
        self.assertIsNone(item.semantic_text)

    def test_tmdb_details_and_missing_metadata(self):
        item = TMDBMovieAdapter().normalize({
            "id": 55, "original_title": "Paper Hill", "title": "",
            "overview": "纸山", "release_date": "", "runtime": 0, "vote_count": 0,
            "vote_average": 0, "genres": [{"id": 1, "name": "悬疑"}],
            "production_companies": [{"id": 1, "name": "纸山工作室"}],
            "belongs_to_collection": {"id": 42, "name": "纸山系列"},
            "semantic_fields": ["overview"],
        }, snapshot="local-1")
        self.assertEqual(item.family_id, "42")
        self.assertEqual(item.studios, ("纸山工作室",))
        self.assertEqual(item.genres, ("悬疑",))
        self.assertEqual(item.title, "Paper Hill")
        self.assertEqual((item.rating_count, item.minutes, item.quality_prior), (0, 0, 0))
        self.assertIsNone(item.popularity)
        self.assertIsNone(item.release_year)
        self.assertIsNone(item.semantic_text)
        self.assertEqual(item.provenance.snapshot, "local-1")

    def test_research_csv_only(self):
        text = ('movieId,title,genres\n1,"Moon, Paper (2020)",Drama|Mystery\n'
                '2,青纸,(no genres listed)\n1,Duplicate,Drama\n3,Bad\n')
        stats, rows, _ = run("movielens", text)
        self.assertEqual((stats["duplicate"], stats["malformed"]), (1, 1))
        self.assertTrue(rows[0]["research_only"])
        self.assertEqual(rows[0]["title"], "Moon, Paper")
        self.assertEqual(rows[0]["release_year"], 2020)
        self.assertEqual(rows[1]["genres"], [])
        self.assertNotIn("semantic_text", rows[0])
        self.assertNotIsInstance(MovieLensAdapter().normalize(
            {"movieId": "8", "title": "X", "genres": ""}, snapshot="s"
        ), Media)
        with self.assertRaises(ValueError):
            run("movielens", "userId,movieId,rating,timestamp\n")

    def test_bad_records_are_isolated_and_not_logged(self):
        text = '\n'.join([
            "{broken", "[]", '{"id":true,"title":"hidden"}',
            '{"id":1,"title":"hidden","runtime":-1}',
            '{"id":1,"title":"hidden","release_date":"2024-02-30"}',
            '{"id":1,"title":"hidden","genres":"bad"}',
            '{"id":1,"title":"ok"}',
        ])
        stats, rows, errors = run("tmdb", text)
        self.assertEqual(stats["malformed"], 6)
        self.assertEqual(rows[0]["item_key"], "movie:tmdb:1")
        self.assertNotIn("hidden", errors)
        self.assertIn('"record": 6', errors)

    def test_resume_rebuilds_duplicate_state(self):
        text = ('{"id":1,"name":"A","type":2}\n{"type":4}\n'
                '{"id":"001","name":"B","type":2}\n{"id":2,"name":"C","type":2}\n')
        stats, rows, errors = run("bangumi", text)
        self.assertEqual(stats, {"accepted": 2, "skipped": 1, "malformed": 0, "duplicate": 1})
        self.assertEqual(rows[0]["title"], "A")
        self.assertEqual(run("bangumi", text, after=2)[1:], (rows[1:], errors))
        with self.assertRaises(ValueError):
            run("bangumi", text, after=5)

    def test_synthetic_whitelist(self):
        text = ('{"item_key":"tv:synthetic:1","title":" 雨 ","episodes":3}\n'
                '{"item_key":"movie:tmdb:1","title":"A"}\n')
        stats, rows, _ = run("synthetic", text)
        self.assertEqual(stats["malformed"], 1)
        self.assertEqual(rows[0]["semantic_text"], "title: 雨")
        self.assertEqual(rows[0]["episodes"], 3)
