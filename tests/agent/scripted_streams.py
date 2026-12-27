"""A streaming provider for tests. It is no model: what it answers is written down in the test."""
import json

from app.agent.providers import Completion, Unavailable


class Stream:
    """Says what `answers` are, one after the other: a dict, any text, or an exception. The last one is repeated."""

    name, model = "scripted", "none"

    def __init__(self, *answers, external=False):
        self.answers, self.external, self.requests = list(answers), external, []

    @property
    def questions(self):
        return [json.loads(request.question) for request in self.requests]

    def stream(self, request, on_text=lambda _: None):
        self.requests.append(request)
        answer = self.answers[min(len(self.requests), len(self.answers)) - 1] if self.answers else Unavailable("unreachable")
        if isinstance(answer, Exception):
            raise answer
        text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
        on_text(text)
        return Completion(text, 1.0, 2.0, 30, 4)

    def complete(self, request):
        return self.stream(request).text
