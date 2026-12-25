import unittest
from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
from unittest.mock import patch

from backend.domains import media
from backend.domains import recommend_from
from backend.domains.catalog import SyntheticCatalogAdapter
from backend.domains.media import Media, Provenance, build_semantic_text
from backend.domains.ranking import Score, TagSimilarity, distinct_families


def movie(index, **kwargs):
    return Media(item_key=f"movie:test:{index}", title=f"片 {index}",
                 provenance=Provenance("v1"), **kwargs)


def query(items, **kwargs):
    return recommend_from(
        catalog=lambda: items, filters={"domain": "movie", "themes": []},
        limit=5, excluded=[], **kwargs,
    )


class MediaTests(unittest.TestCase):
    def test_fields_and_normalization(self):
        item = movie(1, studios=["工作室", " 工作室 "], rating_count=0, popularity=0,
                     relations=["tv:test:1"], metadata_json='{"z":2,"a":"a  b"}')
        self.assertEqual((item.domain, item.source, item.external_id), ("movie", "test", "1"))
        self.assertIsNone(item.minutes)
        self.assertEqual(item.rating_count, 0)
        self.assertIsNone(item.quality_prior)
        self.assertEqual(item.metadata_json, '{"a": "a  b", "z": 2}')
        self.assertEqual(item.studios, ("工作室",))
        self.assertEqual(item.schema_version, 1)
        with self.assertRaises(FrozenInstanceError):
            item.title = "改写"

    def test_invalid_media(self):
        for change in (
            {"item_key": "movie:noid"}, {"item_key": "game:foo:bad id"},
            {"item_key": "movie:movielens:4"}, {"title": " "}, {"minutes": True},
            {"episodes": 3}, {"release_year": -1}, {"quality_prior": float("nan")},
            {"quality_prior": 1.01}, {"rating_count": 1.5}, {"popularity": -1},
            {"relations": ("partial",)}, {"tags": "片"}, {"genres": [None]},
            {"metadata_json": "[]"}, {"metadata_json": '{"a":NaN}'}, {"provenance": None},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                replace(movie(1), **change)

    def test_extensions_are_internal_only(self):
        game = replace(movie(2), item_key="game:test:2", platforms=("PC",))
        tv = replace(movie(2), item_key="tv:test:2", episodes=8, minutes=42)
        self.assertEqual(query([game, tv]), [])
        for item in (game, tv):
            with self.assertRaises(ValueError):
                recommend_from(catalog=lambda: (item,), limit=1, excluded=[],
                               filters={"domain": item.domain, "themes": []})

    def test_semantic_text_is_opt_in_and_stable(self):
        item = movie(1, alternative_titles=("冬", "Cafe\u0301", "冬"),
                     original_title="物語", description="仅展示", tags=("乙", "丙"),
                     metadata_json='{"other":"hidden"}')
        self.assertIsNone(item.semantic_text)
        grants = Provenance("v1", ("tags", "title", "alternative_titles"))
        granted = replace(item, provenance=grants)
        self.assertEqual(granted.semantic_text,
                         "title: 片 1\nalternative_titles: Café | 冬\ntags: 丙 | 乙")
        reordered = replace(granted, tags=("丙", "乙", "丙"))
        self.assertEqual(granted.semantic_text, build_semantic_text(reordered))
        with self.assertRaises(ValueError):
            Provenance("v1", ("metadata_json",))
        with self.assertRaises(ValueError):
            SyntheticCatalogAdapter().normalize(
                {"item_key": "movie:test:1", "title": "样本", "semantic_text": "伪造"},
                snapshot="v1",
            )


class RawRecordTests(unittest.TestCase):
    def setUp(self):
        self.record = movie(1).to_database_record()
        self.record["provenance"].update(url="https://www.wikidata.org/wiki/Q900001",
                                         license="https://creativecommons.org/publicdomain/zero/1.0/")

    def test_approved_link_slots_are_preserved_without_fetching(self):
        original = deepcopy(self.record)
        with patch("socket.getaddrinfo", side_effect=AssertionError("unexpected DNS")), \
                patch("socket.socket.connect", side_effect=AssertionError("unexpected network")):
            media.check_catalog_record(self.record)
        self.assertEqual(original, self.record)
        self.record["provenance"]["license"] = "CC0-1.0"
        media.check_catalog_record(self.record)

    def test_reject_each_raw_address_before_lossy_conversion(self):
        for address in ("https://image.tmdb.org/invented.jpg", "https://example.invalid/photo.JPG?size=2"):
            for change in (dict(description="见 " + address),
                           dict(provenance={"snapshot": "v1", "page": address}),
                           dict(provenance={"snapshot": "v1", "extra": [{"url": address}]}),
                           dict(metadata_json={"details": [{"link": address}]}),
                           dict(creators=[{"name": "甲", "extra": {"license": address}}]),
                           dict(extra=[{"provenance": {"url": address}}])):
                with self.subTest(field=next(iter(change)), address=address):
                    with self.assertRaises(ValueError) as caught:
                        media.check_catalog_record({**self.record, **change})
                    self.assertNotIn(address, str(caught.exception))

    def test_only_direct_provenance_links_are_exempt(self):
        link = self.record["provenance"]["url"]
        for extra in ({"url": link}, {"provenance": {"page": link}}, {"metadata_json": {"license": link}},
                      {"provenance": {"extra": [{"url": link}]}}, {"provenance": {"url": [link]}},
                      {"provenance": {"nested": [{"poster_path": "/local"}]}},
                      {"provenance": {"nested": [{link: "hidden"}]}}):
            with self.assertRaises(ValueError):
                media.check_catalog_record({**self.record, **extra})

    def test_provenance_link_slots_cannot_carry_images_or_multiple_addresses(self):
        for address in ("https://example.invalid/file.jpg", "https://example.invalid/file%2Ewebp?size=1",
                        "https://example.invalid/ok https://example.invalid/image", "https://image.tmdb.org/p",
                        "https://example.invalid/?target=https://example.invalid/cover",
                        "https:///missing-host", "//example.invalid/image", "data:image/png;base64,AAAA"):
            for field in ("url", "license"):
                with self.subTest(field=field, address=address), self.assertRaises(ValueError):
                    media.check_catalog_metadata({field: address}, provenance=True)


class PipelineTests(unittest.TestCase):
    def test_tag_overlap_without_prior_or_embedding(self):
        a = movie(1, genres=("悬疑",), quality_prior=1)
        b = movie(2, themes=("悬疑",), tags=("反转", "夜景"), quality_prior=0)
        strategy = TagSimilarity(frozenset({"悬疑", "反转"}))
        hits = query([a, b], score=strategy)
        self.assertEqual(hits, query([b, a], score=strategy))
        self.assertEqual(hits[0]["item_key"], b.item_key)
        self.assertAlmostEqual(hits[0]["score"], 2 / 3)
        self.assertEqual(hits[0]["evidence"], ["反转", "悬疑"])
        self.assertEqual(TagSimilarity(frozenset())(movie(3)), Score(0.0))
        self.assertEqual(query([a], score=lambda _: Score(1, ("未知",)))[0]["evidence"], [])

    def test_family_selection_is_optional_scoped_and_after_exclusions(self):
        a = movie(1, quality_prior=0.8, family_id="7")
        b = movie(2, quality_prior=0.9, family_id="7")
        c = replace(a, item_key="movie:demo:1")
        items = (a, c, b, movie(4), movie(5))
        self.assertEqual(len(query(items)), 5)
        hits = query(items, rerank=distinct_families)
        self.assertEqual([h["item_key"] for h in hits],
                         [b.item_key, c.item_key, "movie:test:4", "movie:test:5"])
        remaining = recommend_from(
            catalog=lambda: items, filters={"domain": "movie", "themes": []},
            excluded=[b.item_key], limit=2, rerank=distinct_families,
        )
        self.assertEqual([h["item_key"] for h in remaining], [c.item_key, a.item_key])

    def test_retriever_cannot_bypass_filters_or_leak_fields(self):
        items = (replace(movie(1), item_key="anime:test:1"), movie(1, minutes=0),
                 movie(2, minutes=100), movie(3, minutes=120), movie(4, minutes=101))
        hits = recommend_from(
            catalog=lambda: (), retrieve=lambda catalog, domain: items,
            filters={"domain": "movie", "themes": [], "max_minutes": 101},
            limit=1, excluded=["movie:test:2"],
        )
        self.assertEqual(hits, [{"item_key": "movie:test:4", "title": "片 4",
                                 "evidence": [], "minutes": 101, "score": 0.0}])
        self.assertEqual(items[1].minutes, 0)
        self.assertIsNone(query([items[1]])[0]["minutes"])
