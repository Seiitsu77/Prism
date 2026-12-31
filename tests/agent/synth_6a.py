"""The shared acceptance cases prism-6a-synth-v1 as this module needs them. Films, records and grants are all invented.

Which film a record is about, and what was said about which aspect, is given here as the cases state it. Nothing here
matches titles or reads texts. The grants hold for this simulation only and are no permission for any real source, and
the checks stand for a snapshot that somebody has gone through. A real one would have to come from outside, too.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from tests.agent.evidence_permissions import Check, Claim, Grant, Label, Request, State, add_check, add_grant, digest, receive

NOW = datetime(2026, 12, 30, 20, tzinfo=timezone.utc)
RUN, USER, EVENING = "run-1", "viewer-one", "evening-1"
FILMS = {"F1": ("Tide Archive", "潮汐档案", 2001, 104), "F2": ("Tide Archive", "潮汐档案", 2019, 118),
         "F3": ("Glass Ferry", "玻璃渡船", 2020, 92), "F4": ("Glass Ferry", "玻璃渡船", 2020, 109),
         "F5": ("Paper Orbit", "纸上轨道", 2023, 97)}
CREDIT = "虚构资料馆 · 潮汐档案 · v1"

TEXTS = {
    "R1": "前半段很慢，但伏笔回收真过瘾",
    "R3": "Tide Archive",
    "R4": "Glass Ferry，2020",
    "R5": "Tide Archive，2019",
    "R6": "盒子坏了",
    "R7": "North Pier Almanac，1980",
    "R8": "一条没有任何用途授权的虚构评论",
    "R9": "喜欢伏笔回收，但今晚不想看慢热的",
    "R10": "最后一卷录音来自未来的灯塔",
}
TEXTS["R2"] = TEXTS["R1"]


def label(text: str, source: str, key: str, match: str = "matched", *items: str, version: str = "v1", field: str = "review",
          voice: str = "viewer", **more) -> Label:
    return Label(source=source, version=version, field=field, voice=voice, match=match, key=key, digest=digest(text), items=items, **more)


RECORDS = {
    "R1": label(TEXTS["R1"], "synth-community", "post/ada/1", "matched", "F1"),
    "R2": label(TEXTS["R2"], "synth-community", "post/ada/1", "matched", "F1"),
    "R3": label(TEXTS["R3"], "synth-forum", "post/3", "ambiguous", "F1", "F2"),
    "R4": label(TEXTS["R4"], "synth-forum", "post/4", "ambiguous", "F3", "F4"),
    "R5": label(TEXTS["R5"], "synth-forum", "post/5", "conflict", "F1"),
    "R6": label(TEXTS["R6"], "synth-shop", "bundle/6", "not_a_film", "F1", "F2", voice="product"),
    "R7": label(TEXTS["R7"], "synth-forum", "post/7", "unmatched"),
    "R8": label(TEXTS["R8"], "synth-press", "column/8", "matched", "F5"),
    "R9": label(TEXTS["R9"], "user", "said/9", "matched", "F2", field="statement", voice="self", owner=USER),
    "R10": label(TEXTS["R10"], "synth-library", "entry/10", "matched", "F1", field="plot", voice="reference", credit=CREDIT, spoiler=True),
}
CLAIMS = {
    "R1": (Claim("opening_pace", False), Claim("payoff", True)),
    "R9": (Claim("payoff", True), Claim("slow_burn", False, tonight=True)),
}
CLAIMS["R2"] = CLAIMS["R1"]


def grant(kind: str, number: str, source: str, uses: set[str], field: str = "review", version: str = "v1", **more) -> Grant:
    return Grant(kind, f"{kind}-{number}", source, version, frozenset({field}), frozenset(uses), basis="prism-6a-synth-v1", **more)


def consent(number: str, record: Label, *claims: Claim, user: str = USER, session: str = EVENING,
            until: datetime = NOW + timedelta(hours=4)) -> Grant:
    """What somebody said yes to: these things and no others, from this very record."""
    return grant("consent", number, record.source, {"personalize"}, record.field, record.version, user=user, session=session, until=until,
                 seal=record.seal, claims=frozenset(claims))


def check(record: Label, rank: int | None = 1, number: str | None = None) -> Check:
    number = number or f"{record.reference[7:]}{record.version.encode().hex()}{rank or 0:02x}"
    return Check(f"check-{number}", record.reference, record.version, record.seal, rank, basis="prism-6a-synth-v1")


# Only what the cases allow. R3 to R8 have none.
GRANTS = (
    grant("terms", "0001", "synth-community", {"aggregate"}),
    grant("approval", "0001", "synth-community", {"aggregate"}, session=RUN, until=NOW + timedelta(hours=1)),
    consent("0009", RECORDS["R9"], *CLAIMS["R9"]),
    grant("approval", "0009", "user", {"personalize"}, "statement"),
    grant("terms", "0010", "synth-library", {"display"}, "plot", needs_credit=True),
    grant("approval", "0010", "synth-library", {"display"}, "plot"),
)
ALLOWED = {"R1": {"aggregate"}, "R2": {"aggregate"}, "R9": {"personalize"}, "R10": {"display"}}


def ask(use: str, *, at: datetime = NOW, user: str | None = USER, session: str | None = None) -> Request:
    """Somebody in the session for which the use was allowed, unless another one is named."""
    return Request(use, at, user, session or (EVENING if use == "personalize" else RUN))


def deliver(state: State, record: Label, rank: int | None = 1) -> tuple[State, str]:
    """A record that the snapshot has as well. With `receive` alone there is only the word of the delivery."""
    return receive(add_check(state, check(record, rank)), record)


def world(*grants: Grant, records=RECORDS.values(), likes=("F2",)) -> State:
    state = State(likes=frozenset(likes))
    for one in (*GRANTS, *grants):
        state = add_grant(state, one)
    for one in records:
        state, _ = deliver(state, one)
    return state
