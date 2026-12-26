"""An Ollama for tests: a web server on this computer that says what it is told to, and notes what it was asked."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app.agent.local_model import MODEL, LocalModel

NOTHING = {"domain": "not_mentioned", "want": [], "avoid": [], "length": "not_mentioned", "number": None, "unit": None,
           "other": [], "kind": "search"}


def proposal(want=(), avoid=(), length=("not_mentioned", None, None), **fields):
    """What the model answers, with themes as pairs of a theme and the words that say it."""
    named = {name: [{"theme": theme, "said": said} for theme, said in pairs] for name, pairs in (("want", want), ("avoid", avoid))}
    return NOTHING | named | dict(zip(("length", "number", "unit"), length)) | fields


def chat(says, **fields):
    content = says if isinstance(says, str) else json.dumps(says, ensure_ascii=False)
    return {"model": MODEL, "message": {"role": "assistant", "content": content}, "done": True, "done_reason": "stop"} | fields


class FakeOllama:
    def __init__(self):
        self.asked = []  # Path and body of every request, in order.
        self.loaded = {"name": MODEL, "context_length": 4096}
        self.replies = {
            "/api/tags": {"models": [{"name": "another:1b", "digest": "a"}, {"name": MODEL, "digest": "d1"}]},
            "/api/show": {"details": {"format": "gguf"}},
            "/api/ps": lambda _: {"models": [self.loaded] if self.loaded else []},
            "/api/generate": self._load,
            "/api/chat": chat(proposal()),
        }
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def answer(self):
                size = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(size)) if size else None
                fake.asked.append((self.path, body))
                reply = fake.replies.get(self.path, (404, {}, b"{}"))
                reply = reply(body) if callable(reply) else reply
                status, headers, content = reply if isinstance(reply, tuple) else (200, {}, reply)
                pieces = content if isinstance(content, list) else [content if isinstance(content, bytes) else json.dumps(content).encode()]
                try:
                    self.send_response(status)
                    for name, value in headers.items():
                        self.send_header(name, value)
                    self.end_headers()
                    for number, piece in enumerate(pieces):
                        if number:
                            time.sleep(0.05)
                        self.wfile.write(piece)
                        self.wfile.flush()
                except OSError:
                    pass  # The client has given up.

            do_GET = do_POST = answer

            def log_message(self, *_):
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self.port = self._server.server_port
        threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()

    def _load(self, body):
        self.loaded = {"name": MODEL, "context_length": body["options"]["num_ctx"]}
        return {"model": MODEL, "done": True}

    def says(self, answer, **fields):
        self.replies["/api/chat"] = chat(answer, **fields)

    @property
    def questions(self):
        """The messages that the model got to see."""
        return [json.loads(body["messages"][-1]["content"]) for path, body in self.asked if path == "/api/chat"]

    def paths(self):
        return [path for path, _ in self.asked]

    def model(self, timeout=5.0, concurrency=1, **options):
        return LocalModel(timeout, concurrency, port=self.port, **options)

    def close(self):
        self._server.shutdown()
        self._server.server_close()
