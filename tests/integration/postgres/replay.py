"""An invented catalogue in PostgreSQL, for replaying whole conversations over HTTP. Nothing in it is real.

The films of "复仇者联盟" are made up as well. They only have that name because somebody asked for it, and one of the
two catalogues does not have them.
"""
import itertools
import json
from datetime import datetime, timezone

from app.catalog.titles import import_titles

SNAPSHOT = "synthetic-replay-1"
NOW = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)
CONDITIONS = ("推荐科幻或犯罪电影", "换成动漫频道", "换成电影频道")
LATEST = "复仇者联盟的最新电影是哪个"
#      number: (Chinese, English, year, genres, minutes)
FILMS = {
    1: ("星门守卫", "Stargate Keepers", 2019, ["科幻", "动作"], 128), 2: ("深空回声", "Deep Echo", 2014, ["科幻", "剧情"], 110),
    3: ("第九码头", "Pier Nine", 2012, ["犯罪", "悬疑"], 96), 4: ("金色账本", "The Golden Ledger", 2015, ["犯罪", "剧情"], 118),
    5: ("月球邮局", "Moon Post", 2018, ["科幻", "喜剧"], 92), 6: ("回声湾", "Echo Bay", 2013, ["惊悚"], 94),
    7: ("面包店的下午", "Bakery Afternoon", 2016, ["喜剧", "恋爱"], 88), 8: ("旧城疑案", "The Old Town Case", 1998, ["推理", "犯罪"], 112),
}
SERIES = {21: ("复仇者联盟：合成样例甲", "Synthetic Sample A", 2019, ["动作"], 120), 22: ("复仇者联盟：合成样例乙", "Synthetic Sample B", 2023, ["动作"], 125),
          23: ("复仇者联盟：合成样例丙", "Synthetic Sample C", 2029, ["动作"], None)}
SHOWS = {1: ("放学后观测站", 2020, ["校园", "科幻"], 13), 2: ("银河邮差", 2008, ["科幻", "冒险"], 26), 3: ("云端车站", 2019, ["治愈", "日常"], 12)}


def key(number, domain="movie"):
    return f"{domain}:wikidata:Q{number}"


def stock(shop, *, series=False):
    films = FILMS | (SERIES if series else {})
    shop.publish(*({"schema_version": 1, "item_key": key(n), "title": zh, "release_year": year, "genres": genres,
                    "provenance": {"snapshot": SNAPSHOT}, **({"minutes": minutes} if minutes else {})}
                   for n, (zh, _, year, genres, minutes) in films.items()),
                 *({"schema_version": 1, "item_key": key(n, "anime"), "title": title, "release_year": year, "themes": themes, "episodes": episodes,
                    "provenance": {"snapshot": SNAPSHOT}} for n, (title, year, themes, episodes) in SHOWS.items()))
    import_titles(shop.engine, json.dumps({"schema_version": 1, "source": "wikidata", "snapshot": SNAPSHOT, "items": [
        {"item_key": key(n), "title_zh_cn": zh, "title_en": en} for n, (zh, en, *_) in films.items()]}, ensure_ascii=False).encode())
    return shop


def sequence():
    """Names for what the server makes up, so that a replay is the same every time."""
    counters = {}
    return lambda kind: f"{kind}{next(counters.setdefault(kind, itertools.count(1)))}"


def application(shop, storage="memory", **settings):
    return shop.boot(storage=storage, settings={"personalization": "structured", **settings}, clock=lambda: NOW, new_id=sequence())
