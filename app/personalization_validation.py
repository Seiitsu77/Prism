"""Does a ranking strategy do what it has to, what does it change, and what does it cost?

    python -m app.personalization_validation --strategies labels --output summary.json

Works in a database of its own on PRISM_TEST_DATABASE_URL and drops it afterwards. The films are
invented, but know as little about themselves as the real ones. With `--existing` it takes the approved
catalogue in PRISM_DATABASE_URL instead. The test people stay in there, so it has to be a copy that
nobody uses. Several strategies get the same people with the same likes, so that their summaries can be
compared line by line. docs/agent/ranking-strategies.md explains every field. The summary has numbers and
names from fixed sets, and never a film.

`checks` are promises that hold for every strategy. The exit code is 1 if one is broken. `lists` only
describes, and whether a number is good is not for this program to say: the genres were made up.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import random
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import cached_property
from itertools import combinations
from pathlib import Path
from statistics import mean
from time import perf_counter
from typing import Any

from backend.domains import MODEL_VERSION
from backend.domains.media import Media
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select

from app.catalog.approval import approve
from app.catalog.embeddings import import_embeddings
from app.catalog.importer import import_records
from app.catalog.serving import PostgresCatalog
from app.config import Settings
from app.db.connection import make_engine
from app.db.tables import sessions
from app.db.testing import temporary_database
from app.engine.catalog import CatalogEngine
from app.load_test import MOVIES, percentiles
from app.main import create_app
from app.persona_evaluation import SPACE
from app.personalization.replay import replay, strategy_of, summary
from app.personalization.strategies import STRATEGIES, Strategy
from app.personalization_benchmark import Lines
from app.synthetic import SEMANTIC_FIELDS, embeddings, films, permit

SCHEMA = "prism-personalization-validation/2"
LIKES = (0, 1, 3, 5)
SHOWN, SEEN = 10, 50  # A list as people get it, and the longest that there is.
# Whoever likes what is on the first page shows what hiding alone does. The others look for their genres.
FIRST_PAGE = "first page"
PEOPLE: dict[str, tuple[str, ...]] = {
    "科幻": ("科幻",), "喜剧": ("喜剧",), "恐怖": ("恐怖",), "恋爱+战争": ("恋爱", "战争"), "科幻+喜剧": ("科幻", "喜剧"),
    "恐怖+恋爱+历史": ("恐怖", "恋爱", "历史"), FIRST_PAGE: ()}
STEPS = ("catalog_ms", "profile_ms", "semantic_ms", "rank_ms", "rerank_ms", "engine_ms", "total_ms")
WARM_UP = 5
Build = Callable[[], Strategy]
Answer = dict[str, Any]


class Person:
    """A session, which can be continued in any application that uses the same database."""

    def __init__(self) -> None:
        self.cookies: dict[str, str] = {}
        self.version = self.asked = 0
        self.likes: dict[str, str] = {}  # The event for every film.
        self.hidden: dict[str, str] = {}  # The same for those that were watched or skipped.

    def post(self, http: TestClient, path: str, **body: Any) -> Any:
        http.cookies.clear()
        http.cookies.update(self.cookies)
        response = http.post(f"/api/v2/{path}", json={"state_version": self.version, **body})
        if response.status_code == 200:
            self.cookies, self.version = dict(http.cookies), response.json()["state_version"]
        return response

    def _done(self, response: Any) -> Answer:
        response.raise_for_status()
        return response.json()

    def top(self, http: TestClient, limit: int = SHOWN, **filters: Any) -> Answer:
        self.asked += 1
        return self._done(self.post(http, "recommend", request_id=f"r{self.asked}", limit=limit,
                                    filters={**MOVIES, **filters}))

    def like(self, http: TestClient, item_key: str, seen: Answer) -> None:
        self.asked += 1
        self.likes[item_key] = f"e{self.asked}"
        self._done(self.post(http, "feedback", event_id=self.likes[item_key], action="like", item_key=item_key,
                             snapshot_id=seen["snapshot_id"]))

    def hide(self, http: TestClient, action: str, item_key: str, seen: Answer) -> None:
        self.asked += 1
        self.hidden[item_key] = f"e{self.asked}"
        self._done(self.post(http, "feedback", event_id=self.hidden[item_key], action=action, item_key=item_key,
                             snapshot_id=seen["snapshot_id"]))

    def undo(self, http: TestClient, item_key: str) -> None:
        self.asked += 1
        event = self.hidden.pop(item_key) if item_key in self.hidden else self.likes.pop(item_key)
        self._done(self.post(http, "feedback", event_id=f"e{self.asked}", action="undo", target_event_id=event))

    def avoid(self, http: TestClient, genre: str, seen: Answer) -> Answer:
        self.asked += 1
        return self._done(self.post(http, "chat", request_id=f"r{self.asked}", domain="movie",
                                    message=f"不要{genre}片", snapshot_id=seen["snapshot_id"]))

    def session(self, http: TestClient) -> Answer:
        http.cookies.clear()
        http.cookies.update(self.cookies)
        return self._done(http.get("/api/v2/session?include=feedback"))


def keys(answer: Answer) -> list[str]:
    return [item["item_key"] for item in answer["items"]]


@contextmanager
def logged() -> Iterator[Lines]:
    """What the application writes about its requests, which then does not appear on the screen."""
    lines, logger = Lines(), logging.getLogger("prism.metrics")
    before = logger.level, logger.propagate
    logger.addHandler(lines)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    try:
        yield lines
    finally:
        logger.removeHandler(lines)
        logger.level, logger.propagate = before


class Site:
    """The application with one strategy, or without personalisation, on a database that others share."""

    def __init__(self, database: str, name: str = "off", build: Build | None = None) -> None:
        self._database, self.name, self._build = database, name, build
        self.app = self._start()
        self.http = TestClient(self.app).__enter__()

    def _start(self) -> FastAPI:
        # A strategy of its own needs no setting. Only `semantic` reads something else as well.
        chosen = {"personalization": "semantic" if self.name == "semantic" else "labels"} if self._build else {}
        return create_app(Settings(
            engine="domains", catalog="postgres", storage="postgres", database_url=self._database, **chosen,
            embedding_model=SPACE.model, embedding_version=SPACE.version, embedding_dimension=SPACE.dimension),
            strategy=self._build() if self._build else None)

    def restart(self) -> None:
        """Another application, connections and memory. What is left is in the database."""
        self.close()
        self.app = self._start()
        self.http = TestClient(self.app).__enter__()

    def close(self) -> None:
        self.http.__exit__(None, None, None)
        self.app.state.database.dispose()


@dataclass(frozen=True)
class World:
    """The catalogue, and what everybody sees who has said nothing. The same for every strategy."""

    off: Site
    films: dict[str, Media]
    ranks: CatalogEngine
    rounds: int

    @cached_property
    def default(self) -> list[dict[str, Any]]:
        return self.hiding(())

    @cached_property
    def choices(self) -> dict[tuple[str, int], list[str]]:
        """What each person likes in each round, the first one first. For two interests in turns."""
        found = {}
        for name, genres in PEOPLE.items():
            pools = [keys(Person().top(self.off.http, SEEN, themes=[genre])) for genre in genres] or [
                [item["item_key"] for item in self.default]]
            for turn in range(self.rounds):
                rng = random.Random(f"{name}/{turn}")
                shuffled = [rng.sample(pool, len(pool)) for pool in pools]
                chosen = dict.fromkeys(key for group in zip(*shuffled) for key in group)
                if len(chosen) < max(LIKES):
                    raise ValueError(f"not enough films of {name} in this catalogue: only {len(chosen)}")
                found[name, turn] = list(chosen)[:max(LIKES)]
        return found

    def seen(self, person: Person, item_key: str) -> Answer:
        """A list with this film in it. Nothing in it is personal, so it is the same for every strategy."""
        media = self.films[item_key]
        for filters in ({}, *({"themes": [genre]} for genre in media.genres)):
            answer = person.top(self.off.http, SEEN, **filters)
            if item_key in keys(answer):
                return answer
        raise ValueError("this film is not on any first page")

    def hiding(self, liked: Sequence[str], limit: int = SHOWN) -> list[dict[str, Any]]:
        """The list if a like only hid the film: the default one without it."""
        return self.ranks(filters=MOVIES, limit=limit, excluded=[*liked]).items


@dataclass
class Trial:
    """One strategy. Collects what it promises, and how its lists look."""

    world: World
    site: Site
    lines: Lines
    checks: dict[str, bool] = field(default_factory=dict)
    people: list[Person] = field(default_factory=list)

    def person(self) -> Person:
        self.people.append(Person())
        return self.people[-1]

    def check(self, name: str, passed: bool) -> None:
        """A promise may be put to the test many times, and is only kept if it always was."""
        self.checks[name] = self.checks.get(name, True) and bool(passed)

    def like(self, person: Person, item_key: str) -> None:
        person.like(self.site.http, item_key, self.world.seen(person, item_key))

    def top(self, person: Person, limit: int = SHOWN, **filters: Any) -> tuple[Answer, dict[str, Any]]:
        """The list and what was logged about it. Whatever was promised of every list is checked here."""
        answer = person.top(self.site.http, limit, **filters)
        line = self.lines.found[-1]
        shown = keys(answer)
        self.check("liked_films_are_hidden", not {*shown} & {*person.likes})
        self.check("watched_and_skipped_films_are_hidden", not {*shown} & {*person.hidden})
        self.check("a_full_list_without_repetitions", len({*shown}) == len(shown) and (bool(filters) or len(shown) == limit))
        # Whoever is told that nothing personal was found also gets the list that is not personal.
        honest = line["model_version"].startswith(MODEL_VERSION) and (line["strategy"] == "prior") == (
            line["model_version"] == MODEL_VERSION)
        if line["strategy"] == "prior":
            honest &= bool(line["fallback"])
            if not filters:
                honest &= answer["items"] == self.world.hiding([*person.likes, *person.hidden], limit)
        self.check("a_fallback_is_the_default_list_and_says_so", honest)
        return answer, line


def lists(trial: Trial) -> tuple[dict[str, Any], dict[str, Any]]:
    """Every person of every round, after 0, 1, 3 and 5 likes. In total, and for each interest."""
    world, found = trial.world, []
    for (name, turn), chosen in world.choices.items():
        person = trial.person()
        for count in range(max(LIKES) + 1):
            if count:
                trial.like(person, chosen[count - 1])
            if count in LIKES:
                fifty, _ = trial.top(person, SEEN)
                ten, line = trial.top(person)
                found.append((name, turn, count, ten["items"], fifty["items"], line, world.hiding(chosen[:count])))
        off = person.top(world.off.http)["items"]
        trial.check("without_personalisation_likes_change_nothing", off == world.default)
    in_total, by_interest = {}, {}
    for count in LIKES:
        now = [row for row in found if row[2] == count]
        lists_of = {(name, turn): keys({"items": ten}) for name, turn, _, ten, *_ in now}
        in_total[str(count)] = {
            "ranked": _average(world, [(name, ten) for name, _, _, ten, *_ in now], count),
            "only_hidden": _average(world, [(name, hidden) for name, *_, hidden in now], count),
            "changed_by_hiding": _mean(len(_new(hidden, world.default)) for *_, hidden in now),
            "changed_by_ranking": _mean(len(_new(ten, hidden)) for _, _, _, ten, _, _, hidden in now),
            "lists_in_another_order_only": sum(
                keys({"items": ten}) != keys({"items": hidden}) and not _new(ten, hidden) for _, _, _, ten, _, _, hidden in now),
            "tied_with_the_first_of_50": _mean(
                sum(item["score"] == fifty[0]["score"] for item in fifty) for *_, fifty, _, _ in now),
            "in_common_between_two_people": _mean(
                len({*lists_of[one, turn]} & {*lists_of[two, turn]}) for turn in range(world.rounds)
                for one, two in combinations([name for name in PEOPLE if name != FIRST_PAGE], 2)),
            "in_common_between_two_choices_of_one_interest": _mean(
                len({*lists_of[name, one]} & {*lists_of[name, two]}) for name in PEOPLE if name != FIRST_PAGE
                for one, two in combinations(range(world.rounds), 2)),
            "lists": len(now), "strategies": dict(Counter(line["strategy"] for *_, line, _ in now)),
            "fallbacks": dict(Counter(line["fallback"] for *_, line, _ in now if line["fallback"]))}
    for name, genres in PEOPLE.items():
        by_interest[name] = {
            "share_of_the_catalogue": _fits(world, world.films, genres),
            "default_list": _fits(world, [item["item_key"] for item in world.default], genres),
            **{str(count): _mean(_fits(world, [i["item_key"] for i in ten], genres) for one, _, n, ten, *_ in found
                                 if (one, n) == (name, count)) for count in LIKES}} if genres else {}
    return in_total, {name: shares for name, shares in by_interest.items() if shares}


def _mean(values: Iterator[float | None]) -> float | None:
    known = [value for value in values if value is not None]
    return round(mean(known), 3) if known else None


def _new(shown: Sequence[Mapping[str, Any]], before: Sequence[Mapping[str, Any]]) -> set[str]:
    return {item["item_key"] for item in shown} - {item["item_key"] for item in before}


def _fits(world: World, shown: Sequence[str] | Mapping[str, Any], genres: Sequence[str]) -> float | None:
    """Which share has at least one of these genres."""
    return round(sum(not {*genres}.isdisjoint(world.films[key].genres) for key in shown) / len(shown), 3) if genres else None


def _average(world: World, shown: Sequence[tuple[str, Sequence[Mapping[str, Any]]]], likes: int) -> dict[str, float | None]:
    genres = [[{*world.films[item["item_key"]].genres} for item in items] for _, items in shown]
    # For people with several interests, how much of the list each one has that they liked something of.
    several = [[sum(genre in own for own in one) / len(one) for genre in PEOPLE[name][:likes]]
               for (name, _), one in zip(shown, genres) if likes > 1 < len(PEOPLE[name])]
    series = [Counter((media.source, media.family_id) for media in (world.films[item["item_key"]] for item in items)
                      if media.family_id) for _, items in shown]
    return {
        "fits_the_interest": _mean(_fits(world, [i["item_key"] for i in items], PEOPLE[name]) for name, items in shown),
        "interests_shown": _mean(mean(share > 0 for share in each) for each in several),
        "share_of_the_weakest_interest": _mean(map(min, several)),
        "repeated_series": _mean(sum(one.values()) - len(one) for one in series),
        "different_decades": _mean(len({media.release_year // 10 for media in (
            world.films[item["item_key"]] for item in items) if media.release_year}) for _, items in shown),
        "different_genres": _mean(len(set().union(*one)) for one in genres),
        # Of two films in one list, from 0 to 1. The same genres everywhere would be 1.
        "alike_in_genres": _mean(mean(len(a & b) / len(a | b) if a | b else 0 for a, b in combinations(one, 2))
                                 for one in genres),
        "without_genre": _mean(sum(not own for own in one) / len(one) for one in genres),
        "with_evidence": _mean(sum(bool(item["evidence"]) for item in items) / len(items) for _, items in shown),
        "different_scores": _mean(len({item["score"] for item in items}) for _, items in shown)}


def one_history(trial: Trial) -> None:
    """Somebody who likes, takes back, comes back after a restart, and changes their mind again."""
    a, b, c = trial.world.choices["科幻", 0][:3]
    person, before = trial.person(), {}
    before[""] = trial.top(person)[0]["items"]
    for liked in (a, b, c):
        trial.like(person, liked)
        before[liked] = trial.top(person)[0]["items"]
    trial.check("asking_again_changes_nothing", trial.top(person)[0]["items"] == before[c])
    screen = person.session(trial.site.http)
    trial.site.restart()
    trial.check("a_restart_forgets_nothing", person.session(trial.site.http) == screen
                and trial.top(person)[0]["items"] == before[c])
    person.undo(trial.site.http, c)
    trial.check("undo_brings_back_the_list_from_before", trial.top(person)[0]["items"] == before[b])
    person.undo(trial.site.http, a)
    only_b = trial.person()
    trial.like(only_b, b)
    trial.check("undoing_an_older_like_leaves_the_others", trial.top(person)[0]["items"] == trial.top(only_b)[0]["items"])
    person.undo(trial.site.http, b)
    trial.check("without_likes_it_is_as_in_the_beginning", trial.top(person)[0]["items"] == before[""])
    for liked in (a, b, c):
        trial.like(person, liked)
    trial.check("the_same_likes_give_the_same_list", trial.top(person)[0]["items"] == before[c])


def watched_and_skipped(trial: Trial) -> None:
    """Which hides a film as a like does, but says nothing about taste."""
    person = trial.person()
    for liked in trial.world.choices["喜剧", 0][:3]:
        trial.like(person, liked)
    before = trial.top(person)[0]
    watched, skipped = keys(before)[0], keys(before)[4]
    now = before
    for action, item_key in (("watched", watched), ("skip", skipped)):
        while item_key not in keys(now):  # It may have moved, because another film is gone.
            now = trial.top(person, SEEN)[0]
        person.hide(trial.site.http, action, item_key, now)
        now = trial.top(person, SEEN)[0]
    trial.site.restart()
    again = trial.top(person, SEEN)[0]
    trial.check("a_restart_forgets_nothing", again["items"] == now["items"])
    for item_key in (watched, skipped):
        person.undo(trial.site.http, item_key)
    trial.check("undo_brings_back_the_list_from_before", trial.top(person)[0]["items"] == before["items"])


def several_people(trial: Trial) -> None:
    """On one server, at the same time, and with ids that belong to somebody else."""
    site, people, alone = trial.site, {name: trial.person() for name in PEOPLE}, {}
    new = trial.top(trial.person())[0]["items"]
    for name, person in people.items():
        for liked in trial.world.choices[name, 0][:3]:
            trial.like(person, liked)
        alone[name] = trial.top(person)[0]["items"]
    trial.check("likes_of_others_do_not_matter", trial.top(trial.person())[0]["items"] == new)
    twin = trial.person()
    for liked in trial.world.choices["喜剧", 0][:3]:
        trial.like(twin, liked)
    trial.check("the_same_likes_give_the_same_list", trial.top(twin)[0]["items"] == alone["喜剧"])

    one, other = people["科幻"], people["喜剧"]
    before = one.session(site.http), other.session(site.http)
    theirs = trial.world.choices["喜剧", 0][0]
    stranger = trial.person()
    stranger.asked = 1000  # Everybody counts their events, so that this one gets an id that nobody else has.
    trial.like(stranger, theirs)
    refused = [one.post(site.http, "feedback", event_id="x1", action="undo", target_event_id=stranger.likes[theirs]),
               one.post(site.http, "feedback", event_id="x2", action="like", item_key=before[1]["items"][0]["item_key"],
                        snapshot_id=before[1]["snapshot_id"])]
    trial.check("ids_of_others_are_refused", [r.status_code for r in refused] == [404, 404]
                and (one.session(site.http), other.session(site.http)) == before)

    def ask(name: str) -> bool:
        http = TestClient(site.app)
        return all(people[name].top(http)["items"] == alone[name] for _ in range(4))
    with ThreadPoolExecutor(len(people)) as pool:
        trial.check("nobody_gets_the_list_of_somebody_else", all(pool.map(ask, people)))


def without_genre(trial: Trial) -> dict[str, Any]:
    """Likes one film of which no genre is known, and then another one that has some."""
    first = trial.world.hiding((), SEEN)
    blank = next((item["item_key"] for item in first if not trial.world.films[item["item_key"]].genres), None)
    if blank is None:
        raise ValueError("every film on the first page has a genre, so nothing can be said about those without")
    person = trial.person()
    trial.like(person, blank)
    answer, line = trial.top(person)
    result = {"strategy": line["strategy"], "fallback": line["fallback"],
              "same_as_only_hidden": answer["items"] == trial.world.hiding([blank])}
    trial.like(person, trial.world.choices["科幻", 0][0])
    _, line = trial.top(person)
    return result | {"with_another_like": {"strategy": line["strategy"], "fallback": line["fallback"]}}


def filters_hold(trial: Trial) -> None:
    person = trial.person()
    for liked in trial.world.choices["科幻", 0][:3]:
        trial.like(person, liked)
    shown = [trial.world.films[key] for key in keys(trial.top(person, SEEN, themes=["喜剧"], max_minutes=120)[0])]
    trial.check("filters_apply_to_personal_lists", bool(shown) and all(
        "喜剧" in media.genres and media.minutes is not None and media.minutes <= 120 for media in shown))
    trial.top(person)
    person.avoid(trial.site.http, "恐怖", trial.top(person)[0])
    shown = [trial.world.films[key] for key in keys(trial.top(person, SEEN)[0])]
    trial.check("avoided_genres_stay_away", len(shown) == SEEN and all(
        media.genres and "恐怖" not in media.genres for media in shown))


def latency(trials: Sequence[Trial], samples: int) -> dict[str, dict[str, Any]]:
    """The strategies take turns, so that a slow moment of the machine does not count against one of them."""
    people = {}
    for trial in trials:
        for count in LIKES:
            person = people[trial.site.name, count] = trial.person()
            for liked in trial.world.choices["科幻", 0][:count]:
                trial.like(person, liked)
    asked: dict[tuple[str, int], list[dict[str, float]]] = {key: [] for key in people}
    for _ in range(WARM_UP + samples):
        for trial in trials:
            for count in LIKES:
                start = perf_counter()
                people[trial.site.name, count].top(trial.site.http)
                asked[trial.site.name, count].append(
                    {"client_ms": (perf_counter() - start) * 1000, **trial.lines.found[-1]})
    return {trial.site.name: {str(count): {
        step: percentiles([line[step] for line in asked[trial.site.name, count][WARM_UP:]], (50, 95))
        for step in (*STEPS, "client_ms") if step in asked[trial.site.name, count][-1]}
        for count in LIKES} for trial in trials}


def nothing_private(trial: Trial) -> bool:
    """The log of this strategy names no film, no genre and no session. Neither do the lines about conversations, which
    do not say which strategy they belong to."""
    written = "\n".join(json.dumps(line, ensure_ascii=False) for line in trial.lines.found
                        if "config_revision" not in line or strategy_of(line["config_revision"]) == trial.site.name)
    films = trial.world.films.values()
    words = {genre for media in films for genre in media.genres} | {
        f'"{name}"' for media in films for name in (media.title, *media.creators, *media.studios)}
    sessions = [token for person in trial.people for token in person.cookies.values()]
    return bool(written and sessions) and not any(word in written for word in ("movie:", *words, *sessions))


def validate(database: str, strategies: Mapping[str, Build], *, rounds: int = 3, samples: int = 40) -> dict[str, Any]:
    """`database` has an approved catalogue. Everybody who asks for something gets a session there."""
    if wrong := [name for name, build in strategies.items() if build().name != name]:
        raise ValueError(f"these strategies have another name: {', '.join(wrong)}")
    engine = make_engine(database)
    with engine.begin() as db:
        began = db.scalar(select(func.now()))  # Others may have left lists here, which are not of interest.
    catalog = PostgresCatalog(engine)
    approved = {media.item_key: media for media in catalog.candidates("movie").items}
    sites = [Site(database)]
    found: dict[str, Any] = {}
    try:
        with logged() as lines:
            world = World(sites[0], approved, CatalogEngine(catalog), rounds)
            trials = []
            for name, build in strategies.items():
                sites.append(Site(database, name, build))
                trials.append(trial := Trial(world, sites[-1], lines))
                in_total, by_interest = lists(trial)
                one_history(trial)
                watched_and_skipped(trial)
                several_people(trial)
                filters_hold(trial)
                found[name] = {"versions": dict(build().versions), "checks": trial.checks, "lists": in_total,
                               "share_of_the_interest": by_interest, "liked_without_genre": without_genre(trial)}
            again = summary(replay(engine, {**STRATEGIES, **strategies}, began))
            for trial in trials:
                outcomes = again[trial.site.name]
                found[trial.site.name]["computed_again"] = outcomes
                # Vectors are no part of what is recorded, so there it is not a promise.
                trial.check("past_lists_can_be_computed_again", {*outcomes} <= {"same", "vectors"})
            times = latency(trials, samples) if samples else {}
            for trial in trials:
                trial.check("the_log_names_no_film_genre_or_session", nothing_private(trial))
                found[trial.site.name]["latency"] = times.get(trial.site.name, {})
    finally:
        for site in sites:
            site.close()
        engine.dispose()
    failed = {name: [check for check, passed in one["checks"].items() if not passed] for name, one in found.items()}
    return {
        "schema": SCHEMA, "model_version": MODEL_VERSION, "passed": not any(failed.values()), "failed": failed,
        "catalogue": {"films": len(approved), "without_genre": sum(not m.genres for m in approved.values()),
                      "without_length": sum(m.minutes is None for m in approved.values())},
        "settings": {"rounds": rounds, "samples": samples, "people": list(PEOPLE), "shown": SHOWN},
        "strategies": found}


def prepare(engine: Engine, size: int, *, vectors: bool = False) -> None:
    lines = list(films(size))
    permit(engine)
    import_records(engine, lines, strict=True)
    approve(engine, source="synthetic", basis="invented", semantic_fields=SEMANTIC_FIELDS)
    if vectors:
        import_embeddings(engine, embeddings(SPACE, lines), SPACE)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--strategies", nargs="+", choices=STRATEGIES, default=["labels"])
    parser.add_argument("--films", type=int, default=2000, help="size of the invented catalogue")
    parser.add_argument("--rounds", type=int, default=3, help="how often everybody starts again with other likes")
    parser.add_argument("--samples", type=int, default=40, help="measured requests for each number of likes, or 0")
    parser.add_argument("--output", type=Path, help="a file for the summary, instead of the screen")
    parser.add_argument("--existing", action="store_true", help=(
        "use the approved catalogue in PRISM_DATABASE_URL instead of invented films. The test people stay in there, "
        "so this is refused if anybody has a session"))
    args = parser.parse_args()
    chosen = {name: STRATEGIES[name] for name in args.strategies}
    if args.existing:
        if "semantic" in chosen:
            parser.error("--existing does not work with semantic, which needs invented vectors")
        result = validate(unused(os.environ.get("PRISM_DATABASE_URL")), chosen, rounds=args.rounds, samples=args.samples)
    else:
        result = invented(chosen, args)
    written = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(written + "\n", encoding="utf-8")
    else:
        print(written)
    if not result["passed"]:
        raise SystemExit(f"broken promises: {result['failed']}")


def unused(address: str | None) -> str:
    """Real people must not find test data among theirs, and their films are nobody's business here."""
    if not address:
        raise SystemExit("Set PRISM_DATABASE_URL to the copy of the catalogue that is to be used.")
    engine = make_engine(address)
    try:
        with engine.begin() as db:
            if db.scalar(select(sessions.c.id).limit(1)) is not None:
                raise SystemExit("Somebody has a session in this database. Use a new one with the same catalogue.")
    finally:
        engine.dispose()
    return address


def invented(chosen: Mapping[str, Build], args: argparse.Namespace) -> dict[str, Any]:
    if not os.environ.get("PRISM_TEST_DATABASE_URL"):
        raise SystemExit("Set PRISM_TEST_DATABASE_URL first. See app/infra/.env.example.")
    with temporary_database(os.environ["PRISM_TEST_DATABASE_URL"]) as url:
        engine = make_engine(url)
        prepare(engine, args.films, vectors="semantic" in chosen)
        engine.dispose()
        return validate(url.render_as_string(hide_password=False), chosen, rounds=args.rounds, samples=args.samples)


if __name__ == "__main__":
    main()
