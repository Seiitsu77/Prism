"""Polite requests to Wikidata: one at a time, with pauses, and never again after a refusal.

https://www.mediawiki.org/wiki/API:Etiquette, https://www.mediawiki.org/wiki/Manual:Maxlag_parameter
"""
from __future__ import annotations

import gzip
import json
import random
import re
import ssl
import time
import zlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from typing import Any, TypeVar
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

# Asked to wait longer than this, it is better to come back later than to keep a process around.
LONGEST_WAIT = 900.0
# How long one request may be put off in total because the servers are behind with their own work.
LAG_PATIENCE = 1800.0
# API errors that may be gone the next time. Everything else is a mistake in the request.
_TRANSIENT = re.compile(r"ratelimited|readonly|internal_api_error_\w+")

T = TypeVar("T")


class Stopped(Exception):
    """Going on makes no sense at the moment. What was fetched so far is kept."""


class TooMuch(Stopped):
    """The server keeps failing in a way that it might not with a smaller request."""


class Unusable(ValueError):
    """An answer that is incomplete or that makes no sense."""


class _BrokenOff(Unusable):
    pass


class _Again(Exception):
    def __init__(self, reason: str, wait: float | None = None, lag: bool = False, slow: bool = False):
        super().__init__(reason)
        self.wait, self.lag, self.slow = wait, lag, slow


@dataclass(frozen=True)
class Answer:
    status: int
    headers: Mapping[str, str]
    body: bytes


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args: Any) -> None:
        return None


_opener = build_opener(_NoRedirects)


def send(url: str, headers: Mapping[str, str], timeout: float) -> Answer:
    """`timeout` limits the whole answer as well, not only the silence between two parts of it."""
    deadline = time.monotonic() + timeout
    try:
        response = _opener.open(Request(url, headers=dict(headers)), timeout=timeout)
    except HTTPError as error:  # An answer like any other.
        response = error
    with response:
        body = bytearray()
        while part := response.read1(1 << 16):
            body += part
            if time.monotonic() > deadline:
                raise TimeoutError
        return Answer(response.status, response.headers, bytes(body))


class Client:
    def __init__(self, user_agent: str, *, interval: float = 1.0, attempts: int = 5, timeout: float = 90.0,
                 send: Callable[[str, Mapping[str, str], float], Answer] = send,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
                 jitter: Callable[[], float] = random.random, log: Callable[[str], None] = lambda message: None):
        # Gets what is known about each attempt, whether it succeeded or not. Never the address or the answer.
        self.note: Callable[[dict[str, Any]], None] = lambda attempt: None
        self._headers = {"User-Agent": user_agent, "Accept-Encoding": "gzip"}
        self._interval, self._attempts, self._timeout = interval, attempts, timeout
        self._send, self._sleep, self._clock, self._jitter, self._log = send, sleep, clock, jitter, log
        self._last: float | None = None

    def get(self, url: str, read: Callable[[dict[str, Any]], T], accept: str = "application/json", *,
            what: str = "", patience: int | None = None) -> T:
        """What `read` makes of the answer. It raises Unusable if that is not what was asked for.

        `what` names the request in the notes. With `patience`, so many failures that look like too much
        work for the server raise TooMuch.
        """
        failures, slow, lagged = 0, 0, 0.0
        while True:
            try:
                return self._attempt(url, read, accept, what)
            except _Again as exc:
                problem = exc
            except Unusable as exc:
                problem = _Again(f"an unusable answer ({exc})", slow=isinstance(exc, _BrokenOff))
            if (problem.wait or 0) > LONGEST_WAIT:
                raise Stopped(f"{problem}, and the server asks to wait {problem.wait:.0f} seconds")
            if problem.lag:
                wait = max(problem.wait or 0, 5.0)
                lagged += wait
                if lagged > LAG_PATIENCE:
                    raise Stopped(f"{problem} for {LAG_PATIENCE:.0f} seconds")
            else:
                failures += 1
                slow += problem.slow
                if patience is not None and slow >= patience:
                    raise TooMuch(f"{slow} attempts failed, the last one with {problem}")
                if failures >= self._attempts:
                    raise Stopped(f"{failures} attempts failed, the last one with {problem}")
                wait = max(problem.wait or 0, 2.0 ** (failures - 1)) + self._jitter()
            self._log(f"{problem}, trying again in {wait:.0f} seconds")
            self._sleep(wait)

    def _attempt(self, url: str, read: Callable[[dict[str, Any]], T], accept: str, what: str) -> T:
        if self._last is not None and (rest := self._last + self._interval - self._clock()) > 0:
            self._sleep(rest)
        note = {"what": what, "host": urlsplit(url).hostname, "seconds": 0.0, "bytes": 0, "problem": None}
        begin = self._clock()
        try:
            try:
                answer = self._ask(url, accept)
            finally:
                note["seconds"] = round(self._clock() - begin, 3)
            note["bytes"] = len(answer.body)
            return read(_content(answer))
        except (_Again, Unusable, Stopped) as exc:
            note["problem"] = str(exc)
            raise
        except BaseException as exc:
            note["problem"] = type(exc).__name__
            raise
        finally:
            self.note(note)

    def _ask(self, url: str, accept: str) -> Answer:
        try:
            return self._send(url, {**self._headers, "Accept": accept}, self._timeout)
        except (OSError, HTTPException) as exc:
            cause = exc.reason if isinstance(exc, URLError) else exc
            if isinstance(cause, ssl.SSLCertVerificationError):
                raise Stopped("the server's certificate cannot be verified") from None
            raise _Again(f"no complete answer ({type(cause).__name__})", slow=isinstance(cause, TimeoutError)) from None
        finally:
            self._last = self._clock()


def _content(answer: Answer) -> dict[str, Any]:
    status, wait = answer.status, _retry_after(answer.headers.get("Retry-After"))
    if status in (401, 403):
        raise Stopped(f"the server refuses access (HTTP {status}). Do not try again before you know why")
    if status == 429 or status >= 500:
        raise _Again(f"HTTP {status}", wait, slow=status >= 500)
    if status != 200:
        raise Stopped(f"an unexpected answer (HTTP {status})")
    try:
        body = answer.body
        if (answer.headers.get("Content-Encoding") or "").lower() == "gzip":
            body = gzip.decompress(body)
        data = json.loads(body, parse_constant=_no_constant)
    except (ValueError, RecursionError, EOFError, OSError, zlib.error) as exc:
        # A query that runs out of time breaks off in the middle of its result, with status 200.
        raise _BrokenOff(f"not valid JSON, {type(exc).__name__}") from None
    if not isinstance(data, dict):
        raise Unusable("not a JSON object")
    if error := data.get("error"):
        code = error.get("code") if isinstance(error, dict) else None
        code = code if isinstance(code, str) and re.fullmatch(r"[\w-]{1,60}", code) else "unknown"
        if code == "maxlag":
            raise _Again("the servers are behind (maxlag)", wait, lag=True)
        if _TRANSIENT.fullmatch(code):
            raise _Again(f"API error {code}", wait)
        raise Stopped(f"the API rejects the request ({code})")
    return data


def _no_constant(name: str) -> None:
    raise ValueError(name)


def _retry_after(value: str | None) -> float | None:
    """Seconds, or a date. Anything else counts as not given."""
    if value is None:
        return None
    if re.fullmatch(r"\s*[0-9]{1,9}\s*", value):
        return float(value)
    try:
        moment = parsedate_to_datetime(value)
        return max(0.0, (moment.replace(tzinfo=moment.tzinfo or timezone.utc) - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return None
