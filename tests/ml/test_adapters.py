import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from backend.domains.media import Media, Provenance
from ml.adapters import BangumiArchiveAdapter, MovieLensAdapter
from ml.ingest import ingest
from ml.wikidata_fixture import film


def run(source, text, after=0):
    output, errors = io.StringIO(), io.StringIO()
    stats = ingest(io.StringIO(text), source=source, snapshot="fixture-v1",
                   output=output, errors=errors, after=after)
    return stats, [json.loads(row) for row in output.getvalue().splitlines()], errors.getvalue()


class AdapterTests(unittest.TestCase):
    def test_local_cli_handles_utf8_and_exit_status(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic input.jsonl"
            command = [sys.executable, "-S", "-m", "ml.ingest", "synthetic", str(path),
                       "--snapshot", "synthetic-v1"]
            good = '{"item_key":"movie:test:99","title":"纸山"}\n'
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
        other = Media(item_key="movie:test:42", title="棋", provenance=Provenance("v1"))
        with self.assertRaises(ValueError):
            item.to_database_record()
        self.assertNotEqual(item.item_key, other.item_key)
        self.assertEqual(item.item_key, "anime:bangumi:42")
        self.assertEqual((item.title, item.original_title), ("银色棋盘", "銀の盤"))
        self.assertEqual((item.description, item.release_year), ("一局 棋", 2024))
        self.assertEqual(item.tags, ("推理", "试验"))
        self.assertEqual(item.quality_prior, 0.75)
        self.assertIsNone(item.family_id)
        self.assertIsNone(item.episodes)
        self.assertIsNone(item.semantic_text)

    def test_disallowed_sources_rejected_before_reading_input(self):
        for source in ("tmdb", "movielens", "bangumi", "mal", "anime_compass", "other"):
            for database in (False, True):
                with self.subTest(source=source, database=database), self.assertRaisesRegex(ValueError, "not enabled"):
                    ingest(None, source=source, database=database, snapshot="fixture",
                           output=io.StringIO(), errors=io.StringIO())
        command = [sys.executable, "-B", "-S", "-m", "ml.ingest", "tmdb", "absent.jsonl",
                   "--snapshot", "fixture", "--database"]
        proc = subprocess.run(command, capture_output=True, cwd=Path(__file__).resolve().parents[2])
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, b"")
        self.assertIn(b"invalid choice", proc.stderr)

    def test_research_is_separate_from_catalog(self):
        adapter = MovieLensAdapter()
        record = adapter.normalize({"movieId": "1", "title": "Moon, Paper (2020)",
                                    "genres": "Drama|Mystery"}, snapshot="fixture")
        self.assertTrue(record.record()["research_only"])
        self.assertEqual((record.title, record.release_year), ("Moon, Paper", 2020))
        self.assertNotIn("semantic_text", record.record())
        self.assertNotIsInstance(record, Media)
        self.assertEqual(adapter.normalize({"movieId": "2", "title": "青纸", "genres": "(no genres listed)"},
                                           snapshot="fixture").genres, ())
        with self.assertRaises(ValueError):
            adapter.normalize({"userId": "1", "movieId": "2", "rating": "4"}, snapshot="fixture")

    def test_blocked_sources_relations_and_external_images(self):
        fields = dict(item_key="movie:synthetic:42", title="自编", provenance=Provenance("fixture"))
        for source in ("tmdb", "themoviedb", "tmdb_cache", "mal", "anime-compass", "myanimelist", "movielens"):
            key = f"movie:{source}:42"
            for change in (dict(item_key=key), dict(relations=[key])):
                with self.assertRaises(ValueError):
                    Media(**{**fields, **change})
        for metadata in ({"extra": [{"tmdb_id": 4}]}, {"poster_url": "/asset"},
                         {"art": "https://example.invalid/cover"}, {"src": "data:image/png;base64,AAAA"}):
            with self.assertRaises(ValueError):
                Media(**fields, metadata_json=json.dumps(metadata))
        with self.assertRaises(ValueError):
            Media(**fields, description="https://example.invalid/cover.png")

    def test_no_third_party_metadata_in_either_export(self):
        for change in ({"url": "https://example.invalid/image.jpg"}, {"cache": [{"source": "TMDB"}]},
                       {"page": "https://image.tmdb.org/invented.jpg"},
                       {"page": "https://example.invalid/file.jpg"},
                       {"extra": [{"license": "https://example.invalid/file.jpg"}]},
                       {"nested": {"poster_url": "https://example.invalid/cover"}}):
            row = film(7)
            row["provenance"].update(change)
            output, presentations, errors = io.StringIO(), io.StringIO(), io.StringIO()
            stats = ingest(io.StringIO(json.dumps(row)), source="wikidata", output=output,
                           presentations=presentations, errors=errors, snapshot=row["provenance"]["snapshot"])
            self.assertEqual(stats["malformed"], 1)
            self.assertEqual((output.getvalue(), presentations.getvalue()), ("", ""))
            self.assertNotIn("example.invalid", errors.getvalue())

    def test_bad_records_are_isolated_and_not_logged(self):
        good = {"item_key": "movie:test:1", "title": "ok"}
        rows = [dict(good, title="hidden", **bad) for bad in (
            {"minutes": -1}, {"genres": "bad"}, {"release_year": -1}, {"poster_url": "https://example.invalid"},
        )]
        text = "\n".join(["{broken", "[]", *map(json.dumps, rows), json.dumps(good)])
        stats, rows, errors = run("synthetic", text)
        self.assertEqual(stats["malformed"], 6)
        self.assertEqual(rows[0]["item_key"], "movie:test:1")
        self.assertNotIn("hidden", errors)
        self.assertIn('"record": 6', errors)

    def test_resume_rebuilds_duplicate_state(self):
        text = '\n'.join(json.dumps(dict(item_key=f"movie:test:{key}", title=title))
                         for key, title in ((1, "A"), (1, "B"), (2, "C")))
        stats, rows, errors = run("synthetic", text)
        self.assertEqual(stats, {"accepted": 2, "skipped": 0, "malformed": 0, "duplicate": 1})
        self.assertEqual(rows[0]["title"], "A")
        self.assertEqual(run("synthetic", text, after=1)[1:], (rows[1:], errors))
        with self.assertRaises(ValueError):
            run("synthetic", text, after=5)

    def test_synthetic_whitelist(self):
        text = ('{"item_key":"tv:synthetic:1","title":" 雨 ","episodes":3}\n'
                '{"item_key":"movie:tmdb:1","title":"A"}\n')
        stats, rows, _ = run("synthetic", text)
        self.assertEqual(stats["malformed"], 1)
        self.assertEqual(rows[0]["semantic_text"], "title: 雨")
        self.assertEqual(rows[0]["episodes"], 3)
