"""Exercise pairing with the release server on the sandbox loopback interface."""
import json
import subprocess
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import agent

agent.prepare()
shared = agent.RUN / "a2a-token"
token = shared.read_text()
shared.unlink()  # A new Pod gets an empty token volume.
agent.prepare()
assert token and shared.read_text() == token == (agent.DATA / "a2a-token").read_text()

server = subprocess.Popen(agent.SERVE, cwd=agent.WORK, env=agent.ENV)
try:
    agent.wait_for("a2a-serve", lambda: urlopen(f"{agent.A2A}/healthz", timeout=5).close())
    request = Request(f"{agent.A2A}/tasks", headers={"A2A-Version": "1.0"})
    try:
        urlopen(request, timeout=5).close()
    except HTTPError as error:
        assert error.code == 401
    else:
        raise AssertionError("Tasks accessible without a token")
    request.add_header("Authorization", f"Bearer {token}")
    with urlopen(request, timeout=5) as response:
        assert response.status == 200
        json.load(response)
finally:
    server.terminate()
    server.wait(30)
