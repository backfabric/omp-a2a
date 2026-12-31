# omp-a2a

A container image that runs [OMP](https://github.com/can1357/oh-my-pi) as an agent other programs can call over [A2A](https://a2a-protocol.org). [a2a-serve](https://github.com/a2aproject/a2a-serve) keeps the conversations, OMP thinks. OMP has no tools here.

    ghcr.io/backfabric/omp-a2a:X.Y.Z    Linux amd64

Both programs ship in the image, so it needs no Internet access. It expects an [Agent Mesh](https://github.com/google/agentmesh) node in the same Pod: calls arrive through it, and the model is reached through it. [pulumi-agent-network](https://github.com/backfabric/pulumi-agent-network) describes networks of such agents.

Status: early development. The image has not talked to a real model yet.

## Run it

Set `AGENT_NAME` (agent name), `AGENT_ABOUT` (description), `AGENT_MODEL`
(model ID) and `AGENT_MODEL_FROM` (Mesh inference service name) for both commands:

1. `prepare` pairs Mesh with a2a-serve once. It copies the saved `a2a-token`
   and writes a fresh `mesh-api-token` to `/run/agent` before Mesh starts.
   It also closes the agent's files under `/data` to other users, because
   Kubernetes may open them to the group in every new Pod (`fsGroup`).
2. `run` discovers one provider through `/mesh-run/node.sock`, configures OMP
   to use the Mesh API at `127.0.0.1:8080` and serves A2A at `127.0.0.1:8081`.
   Health: `GET /healthz`. Mesh uses `a2a-token` for A2A and `mesh-api-token`
   to authenticate API calls.

Run as `65532:65532` with a read-only root. Mount persistent writable `/data`
(pairing, conversations, tasks, instructions and OMP sessions under `/data/home`),
writable `/tmp`, and a shared `/run/agent` (writable for `prepare`, read-only
for `run` and Mesh). Mount the Mesh socket for `run` only.

## Change it

To upgrade either program, change its version and release asset SHA-256 in
`flake.nix`. On x86_64-linux, run `nix flake check` and `nix build .#image`.

A tag `vX.Y.Z` on `main` publishes the image.

This repository is licensed under the [Apache License 2.0](LICENSE). OMP is under the MIT License and a2a-serve under the Apache License 2.0; the image has both texts in `/licenses`.
