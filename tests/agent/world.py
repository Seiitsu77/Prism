"""An invented catalogue that is large enough to talk about, and a fixed day to talk on. Nothing in it is real.

One series has a part of every kind: some that are out, one from this year without a date, and one still to come.
"""
from __future__ import annotations

from datetime import datetime, timezone

from backend.domains import recommend_from
from backend.domains.media import Media, Provenance

from app.library import MediaLibrary

TODAY = datetime(2026, 12, 27, 12, tzinfo=timezone.utc)


def _media(key: str, title: str, year: int | None, labels: str, length: int | None, *, synopsis: str | None = None, cleared: bool = True,
           creators: tuple[str, ...] = (), prior: float = 0.5) -> Media:
    movie = key.startswith("movie")
    return Media(
        item_key=key, title=title, release_year=year, description=synopsis, creators=creators, quality_prior=prior,
        provenance=Provenance("synthetic", ("title", "genres", "themes", *(("description",) if synopsis and cleared else ()))),
        **{"genres" if movie else "themes": tuple(labels.split()), "minutes" if movie else "episodes": length})


WORLD = (
    _media("movie:demo:1", "星门守卫", 2019, "科幻 动作", 128, synopsis="一支失去母舰的小队守着一座废弃的星门，等待也许不会来的援军。", prior=0.95),
    _media("movie:demo:2", "星门守卫：长夜", 2023, "科幻 冒险", 135, prior=0.9),
    _media("movie:demo:3", "星门守卫：归途", 2026, "科幻 冒险", 141, prior=0.6),
    _media("movie:demo:4", "星门守卫：新纪元", 2028, "科幻", None, prior=0.1),
    _media("movie:demo:5", "雾港来信", 2001, "悬疑 剧情", 104, synopsis="邮差在停航的港口收到一封寄给自己的信，落款日期是明天。", creators=("某甲", "某乙"), prior=0.88),
    _media("movie:demo:6", "第九码头", 2012, "犯罪 悬疑", 96, prior=0.86),
    _media("movie:demo:7", "金色账本", 2015, "犯罪 剧情", 118, prior=0.84),
    _media("movie:demo:8", "深空回声", 2014, "科幻 剧情", 110, synopsis="返航途中，飞船收到了自己十年前发出的求救信号。", prior=0.92),
    _media("movie:demo:9", "月球邮局", 2018, "科幻 喜剧", 92, prior=0.8),
    _media("movie:demo:10", "面包店的下午", 2016, "喜剧 恋爱", 88, synopsis="两个互相看不顺眼的面包师，被迫共用一只烤箱。", prior=0.83),
    _media("movie:demo:11", "夏天的收音机", 2010, "剧情 音乐", 99, prior=0.7),
    _media("movie:demo:12", "午夜电台", 2017, "恐怖 悬疑", 91, prior=0.72),
    _media("movie:demo:13", "旧城疑案", 1998, "推理 犯罪", 112, prior=0.78),
    _media("movie:demo:14", "纸鸢", None, "剧情", None, prior=0.3),
    _media("movie:demo:15", "Quiet Harbor", 2020, "剧情", 101, synopsis="A lighthouse keeper starts to answer calls from a ship that sank before he was born.", prior=0.75),
    _media("movie:demo:16", "Echo Bay", 2013, "惊悚", 94, synopsis="这份简介没有获准展示。", cleared=False, prior=0.68),
    _media("movie:demo:17", "龙与灯塔", 2021, "奇幻 冒险", 120, prior=0.74),
    _media("movie:demo:18", "归途", 2009, "战争 剧情", 130, prior=0.66),
    _media("anime:demo:1", "纸上迷局", 2011, "心理博弈 悬疑", 12, prior=0.9),
    _media("anime:demo:2", "云端车站", 2019, "治愈 日常", 12, synopsis="一座只在下雨天停靠的车站，站长替旅客保管他们不想带走的心事。", prior=0.88),
    _media("anime:demo:3", "剑与风琴", 2015, "热血 奇幻", 24, prior=0.82),
    _media("anime:demo:4", "放学后观测站", 2020, "校园 科幻", 13, prior=0.8),
    _media("anime:demo:5", "逆风球场", 2017, "运动 热血", 25, prior=0.78),
    _media("anime:demo:6", "猫咖日志", 2022, "日常 喜剧", 12, prior=0.76),
    _media("anime:demo:7", "银河邮差", 2008, "科幻 冒险", 26, prior=0.7),
    _media("anime:demo:8", "夜行侦探社", 2013, "推理 悬疑", 11, prior=0.86),
)
BY_KEY = {media.item_key: media for media in WORLD}


def recommend(*, filters, limit, excluded):
    return recommend_from(catalog=lambda: WORLD, filters=filters, limit=limit, excluded=excluded)


def library() -> MediaLibrary:
    return MediaLibrary(lambda: WORLD)


def clock() -> datetime:
    return TODAY
