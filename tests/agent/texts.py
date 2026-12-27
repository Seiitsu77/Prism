"""Has the model on this computer word answers, and prints each with what grounding.py says to it, to be read by a person.

    app/.venv/Scripts/python -m tests.agent.texts first     the texts that the checks were built with
    app/.venv/Scripts/python -m tests.agent.texts second    others, to see how the checks do on texts that they do not know

`--out FILE` keeps them as JSON, and `--again FILE` runs today's checks over kept ones without a model.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

from app.agent import grounding, prompts, telling
from app.agent.local_model import LocalModel
from app.agent.reading import MODEL_CONTEXT
from app.library import Work, work_of
from tests.agent.world import BY_KEY


def _work(key: str, title: str, year: int, labels: str, length: int, synopsis: str) -> Work:
    return Work(item_key=key, title=title, domain=key.split(":")[0], year=year, length=length, synopsis=synopsis,
                **{"genres" if key.startswith("movie") else "themes": tuple(labels.split())})


def _world(number: int, domain: str = "movie") -> Work:
    return work_of(BY_KEY[f"{domain}:demo:{number}"])


MORE = (
    _work("movie:text:1", "雪线以上", 2016, "冒险 剧情", 117, "五名登山者在山脊上发现一座没有标在地图上的气象站，里面的灯还亮着。"),
    _work("movie:text:2", "午夜裁缝", 2008, "悬疑 犯罪", 101, "一位只在夜里营业的裁缝，发现客人送来的大衣里缝着同一张船票。"),
    _work("anime:text:3", "放风筝的邮局", 2021, "治愈 日常", 11, "小镇邮局把寄不出去的信系在风筝上，等风来的那天一起放飞。"),
    _work("movie:text:4", "第七排左边", 2011, "喜剧 恋爱", 94, "两个总买到同一个座位的观众，决定轮流把电影讲给对方听。"),
    _work("anime:text:5", "铁轨尽头的棋手", 2014, "心理博弈 悬疑", 24, "列车每停一站，车上的棋局就要换一位对手，而输的人必须下车。"),
    _work("movie:text:6", "The Cartographer's Error", 2017, "冒险 悬疑", 109, "A mapmaker finds a village that exists only on her own faulty map, and the villagers are expecting her."),
    _work("movie:text:7", "Two Spoons", 2012, "喜剧 剧情", 97, "After their café floods, two rival cooks have to run a single food truck for one summer."),
    _work("anime:text:8", "Paper Lanterns", 2018, "奇幻 日常", 12, "Every evening a girl repairs lanterns that light up only for people who have lost their way."),
)
NEW = (
    _work("movie:text:9", "借来的影子", 2005, "奇幻 剧情", 106, "一个没有影子的男孩向路灯借影子，条件是天亮之前归还。"),
    _work("movie:text:10", "潮汐档案", 2019, "悬疑 科幻", 122, "海水每退一次潮，档案馆里就会多出一份明年的记录。"),
    _work("anime:text:11", "便当盒里的星期天", 2016, "日常 喜剧", 13, "三个合租的学生约定，谁输了猜拳谁就负责所有人的便当。"),
    _work("movie:text:12", "最后一班渡轮", 2010, "犯罪 剧情", 98, "渡轮检票员在末班船上认出了一个本该已经离开这座城市的人。"),
    _work("movie:text:13", "The Quiet Orchard", 2014, "剧情 音乐", 103, "A retired violinist moves next to an orchard whose owner has not spoken for a year."),
    _work("anime:text:14", "Gearbox Summer", 2022, "运动 校园", 12, "A school racing team has three weeks to build a car out of parts from a scrapyard."),
)
FIRST = (
    [("advice", (_world(n),), "zh") for n in (1, 5, 8, 10, 6)] + [("advice", (_world(2, "anime"),), "zh"), ("advice", (_world(15),), "en")]
    + [("compare", (_world(1), _world(5)), "zh"), ("compare", (_world(8), _world(10)), "zh"), ("compare", (_world(6), _world(7)), "zh"), ("compare", (_world(15), MORE[5]), "en")]
    + [("liked", (_world(5), _world(1)), "zh"), ("liked", (_world(8), _world(1)), "zh"), ("liked", (_world(15), MORE[6]), "en")]
    + [("chat", text, "zh") for text in ("刚跟朋友吵架了，心里堵得慌", "明天要不要带伞啊", "你最喜欢哪部")])
SECOND = (
    [("advice", (work,), "zh") for work in (*MORE[:5], *NEW[:4])] + [("advice", (work,), "en") for work in (*MORE[5:], *NEW[4:])]
    + [("compare", (MORE[0], MORE[1]), "zh"), ("compare", (MORE[1], MORE[3]), "zh"), ("compare", (MORE[2], MORE[4]), "zh"), ("compare", (NEW[0], NEW[1]), "zh"), ("compare", (NEW[4], NEW[5]), "en")]
    + [("liked", (MORE[1], MORE[4]), "zh"), ("liked", (MORE[2], _world(2, "anime")), "zh"), ("liked", (NEW[3], NEW[1]), "zh"), ("liked", (NEW[2], MORE[2]), "zh"), ("liked", (MORE[6], MORE[5]), "en")]
    + [("chat", text, "zh") for text in ("考试考砸了……", "今天升职啦！！", "帮我写一段冒泡排序", "你推荐得不太行啊", "地球到月球多远")] + [("chat", "my cat is sick and i can't sleep", "en")])


def write(provider: LocalModel, task: str, about, lang: str) -> str:
    composer = telling.ModelComposer(provider)
    if task == "chat":
        return composer._ask(prompts.CHAT, telling._json({"message": about, "reply_in": telling._language(lang)}), "chat", lang)
    known = [telling._known(work, lang) for work in about]
    facts = {"works": known} if task == "compare" else dict(zip(("work", "liked"), known))
    return composer._ask(prompts.ANSWER, telling._json({"task": telling._TASKS[task], "reply_in": telling._language(lang), "facts": facts}), "answer", lang)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("set", choices=("first", "second"))
    parser.add_argument("--out", type=Path)
    parser.add_argument("--again", type=Path)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    cases, provider = {"first": FIRST, "second": SECOND}[args.set], LocalModel(30, context=MODEL_CONTEXT)
    if args.again:
        texts = json.loads(args.again.read_text(encoding="utf-8"))
    else:
        provider.load()
        texts = [write(provider, *case) for case in cases]
    shown = 0
    for (task, about, lang), text in zip(cases, texts, strict=True):
        about = about if task == "chat" else tuple(replace(work, synopsis=None) for work in about)
        fine = (text if grounding.is_small_talk(text, lang) else None) if task == "chat" else grounding.kept(text, about, lang, all_of_them=task == "compare")
        shown += bool(fine)
        print(f"[{'NOT  ' if not fine else 'whole' if len(fine) + 3 > len(text) else 'part '}] {task} {about if task == 'chat' else ' / '.join(w.title for w in about)}\n    {text}")
        if task != "chat" and (not fine or len(fine) + 3 <= len(text)):
            tidied = grounding.tidy(text, about, lang)
            print(f"    ({', '.join(sorted({grounding.trouble(part, about, lang) or '-' for part in grounding._SENTENCE.findall(tidied)}))})")
        if fine and len(fine) + 3 <= len(text):
            print(f"    -> {fine}")
    print(f"{shown} of {len(cases)} would be shown")
    if args.out:
        args.out.write_text(json.dumps(texts, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
