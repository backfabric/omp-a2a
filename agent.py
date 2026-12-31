"""Run OMP as an A2A agent: a2a-serve keeps the conversations, OMP thinks.

    agent.py prepare   create the tokens the Mesh node starts with
    agent.py run       serve A2A on 127.0.0.1:8081

/data is persistent: conversations, tasks, OMP's sessions and the pairing token.
"""
import json
import os
import secrets
import shlex
import socket
import subprocess
import sys
import time
from http.client import HTTPConnection
from pathlib import Path
from urllib.request import Request, urlopen

DATA, RUN = Path("/data"), Path("/run/agent")
HOME, WORK = DATA / "home", DATA / "agent"
A2A = "http://127.0.0.1:8081"
MESH_API = "http://127.0.0.1:8080"
MESH_SOCKET = "/mesh-run/node.sock"
NAME, ABOUT = os.environ["AGENT_NAME"], os.environ["AGENT_ABOUT"]
MODEL, PROVIDER = os.environ["AGENT_MODEL"], os.environ["AGENT_MODEL_FROM"]
ENV = {**os.environ, "HOME": str(HOME)}

# OMP gets no tools of its own. Whatever it may use later comes from outside, over MCP.
OMP = ["omp", "launch", "--mode", "acp", "--model", f"{PROVIDER}/{MODEL}", "--no-tools", "--no-extensions", "--no-skills",
       "--no-rules", "--no-context-files", "--no-lsp", "--no-title", "--system-prompt", str(DATA / "instructions.md")]
SERVE = ["a2a-serve", "start", "acp", "--name", NAME, "--description", ABOUT, "--command", shlex.join(OMP),
         "--sandbox", "local", "--port", "8081"]


def configure(peer: str, token: str) -> None:
    (DATA / "instructions.md").write_text(f"You are {NAME}. {ABOUT}\nAnswer in the language you are written to.\n")
    settings = HOME / ".omp/agent/models.yml"
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(json.dumps({"providers": {PROVIDER: {
        "baseUrl": f"{MESH_API}/mesh/{peer}/inference/{PROVIDER}/v1",
        "api": "openai-completions",
        "auth": "none",
        "headers": {"X-Mesh-Authentication": f"Bearer {token}"},
        "models": [{"id": MODEL, "name": MODEL}],
    }}}))


def wait_for(what: str, attempt):
    for _ in range(120):
        try:
            return attempt()
        except (OSError, ValueError) as error:
            last = error
            time.sleep(1)
    sys.exit(f"Gave up waiting for {what}: {last}")


def provider_peer() -> str:
    """The Mesh peer behind inference://<provider>. OMP talks to that one only, never to another."""
    connection = HTTPConnection("mesh", timeout=15)
    connection.sock = socket.socket(socket.AF_UNIX)
    connection.sock.connect(MESH_SOCKET)
    connection.request("GET", f"/mesh/service/discover?type=inference&name={PROVIDER}")
    response = connection.getresponse()
    body = response.read()
    if response.status != 200:
        raise ValueError(f"HTTP {response.status}")
    peers = {record["peer_id"] for record in json.loads(body)}
    if len(peers) != 1:
        raise ValueError(f"expected one provider, found {len(peers)}")
    return peers.pop()


def pair() -> str:
    """The token a2a-serve accepts calls with. It issues one only for a code, so run it for a moment."""
    configure("unknown", "unknown")
    server = subprocess.Popen(SERVE, cwd=WORK, env=ENV)
    try:
        wait_for("a2a-serve", lambda: urlopen(f"{A2A}/healthz", timeout=5).close())
        invite = subprocess.run(["a2a-serve", "pair", "invite", "mesh", "-o", "json"], cwd=WORK, env=ENV,
                                check=True, capture_output=True, text=True)
        request = Request(f"{A2A}/pair", json.dumps({"code": json.loads(invite.stdout)["code"]}).encode(),
                          {"Content-Type": "application/json"})
        with urlopen(request, timeout=10) as response:
            return json.load(response)["token"]
    finally:
        server.terminate()
        server.wait(30)


def close(directory: Path) -> None:
    """Take everybody else's permissions away. Kubernetes may give them to the group when it mounts
    the volume into a new Pod, and a2a-serve refuses to use directories that others can open."""
    for path in (directory, *directory.rglob("*")):
        if not path.is_symlink():
            path.chmod(path.stat().st_mode & 0o700)


def prepare() -> None:
    os.umask(0o027)
    for directory in (HOME, WORK):
        directory.mkdir(parents=True, exist_ok=True)
        close(directory)
    saved = DATA / "a2a-token"
    if not saved.exists():
        fresh = saved.with_suffix(".new")
        fresh.write_text(pair())
        fresh.replace(saved)
    (RUN / "a2a-token").write_text(saved.read_text())
    (RUN / "mesh-api-token").write_text(secrets.token_urlsafe(32))


def run() -> None:
    configure(wait_for(f"inference://{PROVIDER}", provider_peer), (RUN / "mesh-api-token").read_text())
    os.chdir(WORK)
    os.execvpe(SERVE[0], SERVE, ENV)


if __name__ == "__main__":
    {"prepare": prepare, "run": run}[sys.argv[1]]()
