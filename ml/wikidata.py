"""Wikibase statement readers. No network, catalog writes or inferred factual labels."""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from fractions import Fraction
from math import ceil
from types import MappingProxyType

from backend.domains.media import Media, clean

ADAPTER_VERSION = "wikidata-movie-3"
ZH = ("zh-hans", "zh-cn", "zh-sg", "zh-my", "zh", "zh-hant", "zh-tw", "zh-hk", "zh-mo")
LANGUAGE = re.compile(r"[a-z]{2,3}(?:-[A-Z][a-z]{3})?(?:-(?:[A-Z]{2}|[0-9]{3}))?")
RESEARCH = re.compile(r"movielens|myanimelist|mal([ 0-9_:-]|$)|anime[ _-]?compass", re.I)

# Vocabulary v1. These IDs belong only to the invented fixtures, never a global QID map.
GENRES = ("悬疑", "推理", "科幻", "奇幻", "冒险", "恋爱", "喜剧", "运动", "音乐", "历史",
          "战争", "犯罪", "恐怖", "动作", "纪录", "剧情", "动画")
REVIEWABLE_GENRES = (*GENRES, "惊悚")
THEMES = ("心理博弈", "悬疑", "推理", "科幻", "奇幻", "冒险", "热血", "治愈", "恋爱",
          "喜剧", "日常", "校园", "运动", "音乐", "历史", "战争", "犯罪", "恐怖")
FIXTURE_GENRES = {f"Q{900200+i}": word for i, word in enumerate(GENRES)}
FIXTURE_THEMES = {f"Q{900600+i}": word for i, word in enumerate(THEMES)}


def distinct_keys(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("duplicate JSON key")
        result[k] = v
    return result


@dataclass(frozen=True)
class Vocabulary:
    """Trusted local configuration, never accepted from an entity or its claims."""

    genres: MappingProxyType
    themes: MappingProxyType
    adapter: str
    proposals: frozenset[tuple[str, str]] = frozenset()

    @classmethod
    def load(cls, path):
        data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=distinct_keys)
        return cls.from_data(data)

    @classmethod
    def from_data(cls, data):
        if not isinstance(data, dict):
            raise ValueError("expected vocabulary object")
        legacy = set(data) == {"P136", "P921"}
        if not legacy and (set(data) != {"version", "P136", "P921"}
                           or type(data["version"]) is not int or data["version"] < 1):
            raise ValueError("expected positive vocabulary version and property maps")
        verified = {"P136": {}, "P921": {}}
        proposals = set()
        for prop, words in (("P136", REVIEWABLE_GENRES), ("P921", THEMES)):
            if not isinstance(data[prop], dict):
                raise ValueError("expected property map")
            for key, entry in data[prop].items():
                # Legacy trusted maps contain only approved strings, never review objects.
                if legacy:
                    term = entry
                else:
                    entry = obj(entry)
                    status = entry.get("status")
                    required = {"term", "status", "basis"}
                    if status == "verified":
                        required.add("reviewer")
                    if (status not in ("proposed", "verified") or set(entry) != required
                            or not all(text(entry[k]) for k in required)):
                        raise ValueError("missing mapping review information")
                    term = entry["term"]
                    if status == "proposed":
                        proposals.add((prop, key))
                if not qid(key) or term not in words:
                    raise ValueError("unknown vocabulary term or invalid QID")
                if (prop, key) not in proposals:
                    verified[prop][key] = term
        digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
        revision = "" if legacy else f"+v{data['version']}"
        return cls(MappingProxyType(verified["P136"]), MappingProxyType(verified["P921"]),
                   ADAPTER_VERSION + revision + "+" + digest, frozenset(proposals))


FIXTURE = Vocabulary(MappingProxyType(FIXTURE_GENRES), MappingProxyType(FIXTURE_THEMES), ADAPTER_VERSION)
EMPTY = Vocabulary(MappingProxyType({}), MappingProxyType({}), ADAPTER_VERSION)
HANDOFF = Vocabulary(MappingProxyType({"Q900200": "悬疑"}), EMPTY.themes, ADAPTER_VERSION)


def vocabulary(row):
    if row["provenance"]["snapshot"].startswith("synthetic-"):
        return FIXTURE
    # The only example association supplied by the handoff. Check both ID and
    # label so that a real item with the same placeholder ID cannot be mislabeled.
    ref = obj(row.get("referenced")).get("Q900200")
    if label(obj(ref), ZH) == "悬疑片":
        return HANDOFF
    return EMPTY


def obj(value):
    return value if isinstance(value, dict) else {}


def array(value):
    return value if isinstance(value, list) else []


def text(value):
    return (clean(value) or None) if isinstance(value, str) else None


def unique(values):
    distinct = {v for v in values if v is not None}
    return distinct.pop() if len(distinct) == 1 else None


def qid(value):
    if isinstance(value, str) and re.fullmatch(r"Q[1-9][0-9]{0,111}", value):
        return value
    return None


def item_id(value):
    value = obj(value)
    key = qid(value.get("id"))
    if not key or value.get("entity-type", "item") != "item":
        return None
    number = value.get("numeric-id")
    if "numeric-id" in value and (type(number) is not int or str(number) != key[1:]):
        return None
    return key


def statements(entity, prop):
    rows = [s for s in array(obj(entity.get("claims")).get(prop)) if isinstance(s, dict)]
    preferred = [s for s in rows if s.get("rank") == "preferred"]
    return preferred or [s for s in rows if s.get("rank", "normal") == "normal"]


def value(snak, prop):
    snak = obj(snak)
    if snak.get("snaktype") == "value" and snak.get("property", prop) == prop:
        return obj(snak.get("datavalue")).get("value")
    return None


def values(entity, prop):
    return [value(s.get("mainsnak"), prop) for s in statements(entity, prop)]


def ids(entity, prop):
    return sorted({key for v in values(entity, prop) if (key := item_id(v))})


def label(entity, languages):
    labels = obj(entity.get("labels"))
    for lang in languages:
        entry = obj(labels.get(lang))
        name = text(entry.get("value"))
        if name and entry.get("language", lang) == lang:
            return name
    return None


def label_code(code):
    """Wikimedia label key, not a language value for the presentation contract."""
    if (isinstance(code, str) and re.fullmatch(r"[a-z]{2,3}(?:-[a-zA-Z0-9]{1,8})*|simple", code)
            and code.partition("-")[0] not in ("und", "zxx")):
        return code.lower()
    return None


def valid_labels(entity):
    """Keep the original language keys, including Wikibase variant codes."""
    for code in sorted(obj(entity.get("labels"))):
        if label_code(code) and (name := label(entity, (code,))):
            yield code, name


def titles(entity, refs):
    """Separate the choice of display text from certainty about the original."""
    originals = []
    for claim in values(entity, "P1476"):
        if name := text(obj(claim).get("text")):
            originals.append((label_code(claim.get("language")), name))
    original = unique(name for _, name in originals)
    labels = {code.lower(): name for code, name in valid_labels(entity)}
    languages = title_languages(entity, refs)

    def preference(pair):
        code, name = pair
        # Code and NFC text break ties independently of source statement order.
        rank = languages.index(code) if code in languages else len(languages)
        return rank, code is None, code or "", name

    if not labels:
        return (min(originals, key=preference)[1] if originals else None), original

    chinese = (*ZH, *sorted(k for k in labels if k.startswith("zh-")))
    english = ("en", *sorted(k for k in labels if k.startswith("en-")))
    zh_originals = [(code, name) for code, name in originals
                    if code and code.partition("-")[0] == "zh"]
    display = (next((labels[k] for k in chinese if k in labels), None)
               or (min(zh_originals, key=preference)[1] if zh_originals else None)
               or next((labels[k] for k in english if k in labels), None)
               or original
               or next((labels[k] for k in languages if k in labels), None)
               or labels.get("mul") or labels[min(labels)])
    return display, original


def names(entity, refs, prop):
    for key in ids(entity, prop):
        name = label(obj(refs.get(key)), (*ZH, "mul", "en"))
        if name and (prop != "P272" or len(name) <= 200):
            yield name


def aliases(entity):
    for lang in ZH:
        for entry in array(obj(entity.get("aliases")).get(lang)):
            alias = text(obj(entry).get("value"))
            if alias and len(alias) <= 200 and entry.get("language", lang) == lang:
                yield alias


def language_ref(entity, refs):
    choices = values(entity, "P364")
    if not choices or not all(map(item_id, choices)):
        return None
    key = unique(map(item_id, choices))
    if not key:
        return None
    return obj(refs.get(key))


def standard_code(raw):
    codes = [text(v) for v in raw if v is not None]
    if not codes:
        return None
    code = unique(codes)
    if (code and all(codes) and LANGUAGE.fullmatch(code)
            and code.partition("-")[0] not in ("zxx", "und", "mul")):
        return code
    return None


def language(entity, refs):
    """Presentation metadata still requires an unambiguous standard language code."""
    ref = language_ref(entity, refs)
    if ref:
        preferred = [v for v in values(ref, "P305") if v is not None]
        return standard_code(preferred or values(ref, "P218"))
    return None


def title_languages(entity, refs):
    """Look up labels using Wikimedia keys first, then standard language aliases."""
    ref = language_ref(entity, refs)
    if not ref:
        return ()
    codes = sorted({code for raw in values(ref, "P424")
                    if (code := label_code(raw)) and code.partition("-")[0] != "mul"})
    for prop in ("P305", "P218"):
        if code := standard_code(values(ref, prop)):
            codes.append(code.lower())
    return tuple(dict.fromkeys([*codes, *(code.partition("-")[0] for code in codes)]))


def time_parts(v):
    v = obj(v)
    precision = v.get("precision")
    if type(precision) is not int or not 9 <= precision <= 14:
        return None
    match = re.fullmatch(r"\+([0-9]{4,16})-([0-9]{2})-([0-9]{2})T(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]Z", str(v.get("time")))
    if not match:
        return None
    y, m, d = map(int, match.groups())
    try:
        parsed = date(y, m or 1, d or 1)
    except (ValueError, OverflowError):
        return None
    return parsed if y <= 9999 and (m or not d) else None


def minutes(v):
    v = obj(v)
    amount = v.get("amount")
    unit = re.fullmatch(r"(?:https?://www\.wikidata\.org/entity/)?(Q11574|Q7727|Q25235)",
                        str(v.get("unit")))
    if not unit or not isinstance(amount, str) or not re.fullmatch(
            r"\+?[0-9]{1,32}(?:\.[0-9]{1,32})?", amount):
        return None
    scale = {"Q11574": Fraction(1, 60), "Q7727": 1, "Q25235": 60}
    result = ceil(Fraction(amount) * scale[unit[1]])
    return result if 0 < result < 2**31 else None


def validate(row, snapshot):
    if not isinstance(row, dict) or type(row.get("schema_version")) is not int or row["schema_version"] != 1:
        raise ValueError("invalid envelope")
    # Reject non-finite numbers, escaped surrogates and NUL, including in provenance.
    json.dumps(row, allow_nan=False, ensure_ascii=False).encode("utf-8")
    pending = [row]
    while pending:
        current = pending.pop()
        if isinstance(current, dict):
            pending.extend(current.keys())
            pending.extend(current.values())
        elif isinstance(current, list):
            pending.extend(current)
        elif isinstance(current, str) and "\x00" in current:
            raise ValueError("NUL")
    entity = obj(row.get("entity"))
    if (not qid(row.get("item_id")) or not qid(entity.get("id"))
            or entity.get("type") != "item" or "missing" in entity
            or not isinstance(row.get("referenced", {}), dict)):
        raise ValueError("invalid identity")
    source = obj(row.get("provenance"))
    if (not text(snapshot) or clean(snapshot) != snapshot or source.get("snapshot") != snapshot
            or source.get("research_only", False) is not False
            or any(isinstance(v, str) and RESEARCH.match(v) for v in source.values())):
        raise ValueError("invalid provenance")
    for key in ("url", "license", "content_hash"):
        if source.get(key) is not None and not text(source[key]):
            raise ValueError("invalid provenance field")
    raw = source.get("retrieved_at")
    if not isinstance(raw, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(Z|[+-][0-9]{2}:[0-5][0-9])", raw):
        raise ValueError("expected aware retrieval time")
    datetime.fromisoformat(raw.replace("Z", "+00:00"))
    return entity


def metadata(row):
    entity = row["entity"]
    data = {}
    if row["item_id"] != entity["id"]:
        data["entity_id"] = entity["id"]
    for key, prop in (("cast_ids", "P161"), ("award_ids", "P166")):
        if found := ids(entity, prop):
            data[key] = found
    imdb = unique(v for v in values(entity, "P345")
                  if isinstance(v, str) and re.fullmatch(r"tt[0-9]{7,}", v))
    if imdb:
        data["imdb_id"] = imdb
    return json.dumps(data) if data else None


def exports(row, media: Media, *, adapter=ADAPTER_VERSION):
    source = {**row["provenance"], "adapter": adapter}
    catalog = media.to_database_record()
    catalog["provenance"] = {**source, **catalog["provenance"]}
    original = media.original_title
    year = media.release_year
    fields = {
        "original_title": original if original and len(original) <= 300 else None,
        "original_language": language(row["entity"], row.get("referenced", {})),
        "release_year": year if year and 1870 <= year <= datetime.now(timezone.utc).year + 1 else None,
    }
    if not any(fields.values()):
        return catalog, None
    return catalog, dict(schema_version=1, item_key=media.item_key, source="wikidata",
                         provenance=source, **fields)
