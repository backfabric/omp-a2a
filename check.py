"""Start the agent twice on the same data, as two Pods in a row do, and send it a message each time."""
import json
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import ThreadingUnixStreamServer
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import agent


class Mesh(BaseHTTPRequestHandler):
    """Stands in for the Mesh node: finds one provider, whose model always answers "pong"."""

    def answer(self, kind: str, body: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self) -> None:
        found = [{"peer_id": "peer"}] if "/service/discover" in self.path else {"data": [{"id": agent.MODEL}]}
        self.answer("application/json", json.dumps(found))

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers["Content-Length"]))
        chunks = [{"index": 0, "delta": {"role": "assistant", "content": "pong"}, "finish_reason": None},
                  {"index": 0, "delta": {}, "finish_reason": "stop"}]
        events = [json.dumps({"id": "1", "object": "chat.completion.chunk", "created": 1, "model": agent.MODEL, "choices": [chunk]})
                  for chunk in chunks]
        self.answer("text/event-stream", "".join(f"data: {event}\n\n" for event in [*events, "[DONE]"]))

    def log_message(self, *_) -> None:
        pass


def call(path: str, token: str | None = None, body: dict | None = None) -> dict:
    headers = {"A2A-Version": "1.0", "Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})}
    with urlopen(Request(agent.A2A + path, json.dumps(body).encode() if body else None, headers), timeout=120) as response:
        return json.load(response)


def start_and_ask() -> str:
    """Start the agent like a new Pod, which gets an empty token volume. Returns the agent's token."""
    shared = agent.RUN / "a2a-token"
    shared.unlink(missing_ok=True)
    agent.prepare()
    token = shared.read_text()
    server = subprocess.Popen([sys.executable, agent.__file__, "run"])
    try:
        def healthy() -> None:
            assert server.poll() is None, "The agent ended"
            urlopen(f"{agent.A2A}/healthz", timeout=5).close()

        agent.wait_for("the agent", healthy)
        try:
            call("/tasks")
        except HTTPError as error:
            assert error.code == 401
        else:
            raise AssertionError("Tasks accessible without a token")
        call("/tasks", token)
        message = {"messageId": token[-8:], "role": "ROLE_USER", "parts": [{"text": "ping"}]}
        answer = call("/", token, {"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {"message": message}})
        assert "pong" in json.dumps(answer), answer
    finally:
        server.terminate()
        server.wait(30)
    return token


for mesh in (ThreadingUnixStreamServer(agent.MESH_SOCKET, Mesh), ThreadingHTTPServer(("127.0.0.1", 8080), Mesh)):
    Thread(target=mesh.serve_forever, daemon=True).start()

first = start_and_ask()
# What Kubernetes does to a volume with fsGroup when it mounts it again.
for path in agent.DATA.rglob("*"):
    if not path.is_symlink():
        path.chmod(path.stat().st_mode | (0o070 if path.is_dir() else 0o060))
assert start_and_ask() == first == (agent.DATA / "a2a-token").read_text()
