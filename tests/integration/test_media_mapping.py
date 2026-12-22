"""media_items rows as the recommendation module's Media. No database needed, every record is invented."""
import json

import pytest

from app.catalog.media import to_media
from backend.domains.media import TEXT_FIELDS, Media, Provenance

ROW = {
    "item_key": "anime:synthetic:1", "domain": "anime", "source": "synthetic", "external_id": "1", "schema_version": 1,
    "title": "光之匣", "original_title": "ひかりの匣", "alternative_titles": ["Box of Light"], "description": "自编简介",
    "genres": ["悬疑"], "themes": ["心理博弈", "群像"], "tags": ["谜题"], "creators": ["甲", {"name": "乙", "role": "导演"}],
    "studios": ["合成工作室"], "platforms": ["tv"], "release_year": 2024, "family_id": "f1", "quality_prior": 0.8,
    "popularity": 12.5, "rating_count": 3, "episodes": 12, "minutes": 24, "metadata_json": {"season": {"part": [1, None]}},
    "relations": [{"relation": "sequel_of", "item_key": "anime:synthetic:0"}],
    "provenance": {"snapshot": "fixture-1", "license": "CC0-1.0", "untyped_relations": ["movie:synthetic:9"]},
}
BARE = {**dict.fromkeys(ROW), "item_key": "movie:synthetic:2", "domain": "movie", "source": "synthetic",
        "external_id": "2", "schema_version": 1, "title": "空白环", "metadata_json": {}, "provenance": {"snapshot": "s"},
        **{name: [] for name, value in ROW.items() if isinstance(value, list)}}


def test_every_field_is_carried_over():
    assert to_media(ROW) == Media(
        item_key="anime:synthetic:1", title="光之匣", original_title="ひかりの匣", alternative_titles=("Box of Light",),
        description="自编简介", genres=("悬疑",), themes=("心理博弈", "群像"), tags=("谜题",), creators=("甲", "乙"),
        studios=("合成工作室",), platforms=("tv",), release_year=2024, family_id="f1", quality_prior=0.8, popularity=12.5,
        rating_count=3, episodes=12, minutes=24, metadata_json='{"season": {"part": [1, null]}}',
        relations=("anime:synthetic:0", "movie:synthetic:9"), provenance=Provenance("fixture-1"))


def test_unknown_stays_unknown():
    media = to_media(BARE)
    assert media == Media(item_key="movie:synthetic:2", title="空白环", provenance=Provenance("s"))
    assert (media.minutes, media.quality_prior, media.metadata_json, media.family_id) == (None, None, None, None)


@pytest.mark.parametrize("media", [to_media(ROW), to_media(BARE), to_media({**ROW, "relations": []})])
def test_the_modules_own_export_reads_back_as_the_same_record(media):
    exported = json.loads(json.dumps(media.to_database_record()))
    assert to_media({**exported, "relations": []}) == media


def test_a_record_cannot_clear_its_own_text_for_semantic_use():
    claims = {**ROW, "provenance": {"snapshot": "s", "semantic_fields": list(TEXT_FIELDS)}}
    assert to_media(claims).semantic_text is None
    cleared = to_media(claims, ["title"])
    assert (cleared.provenance.semantic_fields, cleared.semantic_text) == (("title",), "title: 光之匣")
    with pytest.raises(ValueError, match="unsupported semantic field"):
        to_media(ROW, ["metadata_json"])


@pytest.mark.parametrize("change", [
    {"schema_version": 2}, {"provenance": {}}, {"provenance": {"snapshot": 1}}, {"provenance": "fixture-1"},
    {"provenance": {"snapshot": "s", "untyped_relations": "anime:synthetic:2"}},
    {"provenance": {"snapshot": "s", "untyped_relations": ["not a key"]}},
    {"creators": [{"role": "导演"}]}, {"creators": [None]}, {"creators": "甲"}, {"creators": {"name": "甲"}},
    {"metadata_json": []}, {"metadata_json": None}, {"title": " "}, {"quality_prior": 1.5}, {"quality_prior": "NaN"},
    {"release_year": 0}, {"genres": [" "]}, {"external_id": "2"}, {"domain": "movie"},
    {"item_key": "anime:synthetic:a:b", "external_id": "a:b"}, {"item_key": "anime:Synthetic:1", "source": "Synthetic"},
    {"item_key": "movie:movielens:1", "domain": "movie", "source": "movielens", "episodes": None},
])
def test_what_cannot_be_represented_is_refused(change):
    with pytest.raises(ValueError):
        to_media({**ROW, **change})
