# ADR-0095: The open-model-agent Feature installs opencode as a verified binary and works under Envbuilder without a remote user or mounts

| | |
|---|---|
| **Status** | accepted (the Operator, 2026-12-01: local models are the goal, so Ollama is part of the Feature; version 0.1.0; keep opencode's `provider` key; the model downloads automatically with a flag to stop it; one cache volume) |
| **Date** | 2026-12-01 |
| **Deciders** | the Operator; proposed by the host session |

## Context

An engineer in a Coder workspace wants a terminal coding agent that runs open-weight models. The
workspace's image is built by Envbuilder 1.3.0 (no Docker daemon, built as root, the remote user
created with its own uid) and also by the devcontainer CLI. From Envbuilder's devcontainer-spec
support table: Feature `containerEnv` is honoured, `mounts` is not (in `devcontainer.json` or in a
Feature), and a Feature's lifecycle hooks are not listed. CONTRIBUTING requires a pinned version
with a SHA-256 checked at install, and nothing piped into a shell. opencode publishes no checksums
file, only GitHub's recorded asset digests.

## Decision

The `open-model-agent` Feature installs one agent, opencode, system-wide at `/usr/local/bin`, from
a pinned release whose digests are in `digests.txt` (the `sha256` option, then `digests.txt`, then
the release page, as the `dsc` Feature does; the GitHub API is never called). It writes a generated
config under `/usr/local/share/open-model-agent` and points `OPENCODE_CONFIG` at it through the
Feature's `containerEnv`, with a `/etc/profile.d` fallback. The config holds the `endpoint`, the
`model` and only the name of the key variable (`apiKeyEnv`), so the key is read at run time and is
never stored. Update and share are switched off in the config.

`install.sh` runs as root, needs no Docker daemon and never reads or creates a home directory or
user. Anything per user happens at run time: a `postStartCommand` and a first-interactive-shell
fallback in the profile snippet, both idempotent and never fatal.

A local runtime is part of the Feature and on by default: Ollama, pinned with SHA-256 and installed
to `/usr/local`, started by `open-model-agent-local start`, with the model store at
`OLLAMA_MODELS`. `localRuntime: false` installs and starts nothing. The default model is
`qwen3:4b`, and `pullOnStart` is on (pulling only for a local endpoint); `pullOnStart: false`, or
`OPEN_MODEL_AGENT_PULL=0` for one start, stops it.

Like every Feature here, it has one named volume, `open-model-agent-${devcontainerId}` at
`/var/lib/devcontainer-features/open-model-agent` (`OPEN_MODEL_AGENT_HOME`): the models, the logs,
and opencode's config, data, cache and state, linked from the remote user's home at start. Because
Envbuilder ignores `mounts`, mounting that one path is the consuming template's job.

## Options considered

### Option 1: opencode, with a local Ollama on by default (chosen)

One binary per platform, no Node or Python to pin, and any OpenAI-compatible endpoint is only
configuration. The local runtime makes a first run work with no endpoint at all.

### Option 2: aider

A Python application: it needs a virtual environment with its own verified pinning, and it edits
through git commits rather than a tool loop. Lost on install cost.

### Option 3: goose

Also a binary, but its provider setup is its own and aimed at hosted models. Lost on fit.

### Option 4: vendor CLIs (Codex, Gemini)

Tied to their vendors, so not open models by default.

### Option 5: no local runtime, endpoint only

Smaller image, but a workspace with no server gets nothing. Kept as `localRuntime: false`.

## Consequences

- One install serves Envbuilder and the devcontainer CLI, since it assumes no remote user.
- The image grows by about 1.7 GB with Ollama on (the archive includes the GPU libraries); a
  consumer that runs a separate server sets `localRuntime: false`.
- Under Envbuilder the model volume and the start hook are not guaranteed; the template must mount
  a volume and may use `task open-model-agent:serve`. This was read from documentation, not from a
  real Envbuilder build.
- opencode's `provider` config key is deprecated upstream in favour of `providers`; the Feature
  keeps `provider` for the pinned version and moves when a newer one is pinned.
- Version 0.1.0 was kept where CONTRIBUTING says new Features start at 1.0.0, until a workspace has
  run it against a real endpoint. It needs a release, which only the Operator starts, before a
  consumer can use it.

## Change log

| Date | Change |
|---|---|
| 2026-12-01 | First draft. |
