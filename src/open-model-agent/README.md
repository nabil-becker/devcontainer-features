
# Open-model terminal coding agent (opencode) (open-model-agent)

A terminal coding agent for open-weight models: installs opencode (https://opencode.ai, MIT) as a release binary at /usr/local/bin/opencode, verified against a pinned or release-page SHA-256, and points it at an OpenAI-compatible endpoint (Ollama, vLLM, LM Studio or a hosted open-model API) through a system-wide config built from the endpoint and model options. The API key is read from an environment variable at run time and never written anywhere. Installs no model runtime and downloads no weights. Works when the image is built by Envbuilder or the devcontainer CLI: nothing depends on the remote user existing at install time.

## Example Usage

```json
"features": {
    "ghcr.io/nabil-becker/devcontainer-features/open-model-agent:0": {}
}
```

## Options

| Options Id | Description | Type | Default Value |
|-----|-----|-----|-----|
| installTaskfile | Also install this Feature's Taskfile into /usr/local/share/go-task/includes.d so its tasks appear under the <id>: namespace of a root Taskfile that includes /usr/local/share/go-task/features.yml (see the go-task Feature). | boolean | true |
| version | opencode release to install (e.g. '1.19.6', with or without a leading 'v'), or 'latest'. Pin it: a pinned version listed in the Feature's digests.txt needs no network lookup for its checksum. | string | latest |
| sha256 | Expected sha256 of the release tarball for this platform. When empty, the digest comes from the Feature's pinned list (digests.txt) or, for other versions, from the release page on github.com. | string | - |
| endpoint | Base URL of the OpenAI-compatible API the agent talks to, ending in /v1: Ollama (http://<host>:11434/v1), vLLM (http://<host>:8000/v1), LM Studio (http://<host>:1234/v1) or a hosted open-model API. Written to the system config, not a secret. Inside a container, 'localhost' is the container itself, so name the host or service that runs the model. | string | http://localhost:11434/v1 |
| model | Model name exactly as the endpoint knows it (for Ollama the tag, e.g. 'qwen3-coder'). The agent's default model. Needs tool-calling support. Empty: no default is set and the agent's /models picker is used. | string | qwen3-coder |
| apiKeyEnv | Name of the environment variable the agent reads the API key from at run time. The key itself never goes in the image or the config. Leave the variable unset for a server that needs no key (a local Ollama); empty here: the config names no key variable. | string | OPEN_MODEL_API_KEY |

## How it fits

```text
  terminal ---> opencode ---HTTPS--> an OpenAI-compatible endpoint you run or rent
  (this Feature)   |                   Ollama | vLLM | LM Studio | hosted open-model API
                   +-- config: /usr/local/share/open-model-agent/opencode.json (image, no secret)
                   +-- key:    $OPEN_MODEL_API_KEY (environment, at run time)
```

| Data | Where it lives | Storage tier |
| --- | --- | --- |
| Endpoint, model, key variable name | the image, the system config file | 1 git (it is built from your `devcontainer.json`) |
| API key | the environment of the container (a Coder parameter, a secret), never this Feature | none |
| opencode sessions and cache | the remote user's `~/.local/share/opencode` and `~/.cache/opencode` | 4 working set (survive only while the home does) |

Tiers are the four of ADR 0045: 1 git, 2 shared folder, 3 personal folder, 4 working set (rebuildable only).

Used in: none yet

## What it installs

The `opencode` release binary (MIT, `github.com/anomalyco/opencode`) at `/usr/local/bin/opencode`, a
system-wide config at `/usr/local/share/open-model-agent/opencode.json`, a `/etc/profile.d` snippet
and the `open-model-agent-setup` command. `install.sh` downloads `opencode-linux-<arch>.tar.gz`
(glibc builds, `x86_64` and `aarch64`) and checks it with `sha256sum -c` before installing. opencode
publishes no checksums file, so the digest comes from, in order: the `sha256` option, `digests.txt`
in this Feature (the digests GitHub records for the assets, each also recomputed from a download),
then the digest on the release's page on github.com (the API is never called). Nothing is piped
into a shell. It installs no model runtime and downloads no weights.

Why opencode: it is MIT-licensed, maintained, ships as one static-ish binary per platform (no Node
or Python for the Feature to manage), and talks to any OpenAI-compatible endpoint, so the model
side is a config line. Weighed and not chosen: aider (a Python application, so a private venv to
verify and pin, and it edits through git commits rather than an interactive tool loop), goose (also
a release binary, but its default model setup is its own provider list and the community recipes
target hosted models first), and the Codex and Gemini CLIs (vendor-tied, even where they accept a
custom endpoint). The agent is one choice, not an option: a second agent would double the verified
install and the docs for little gain.

## How it works under Envbuilder and the devcontainer CLI

`install.sh` runs as root, needs no Docker daemon and never looks up, creates or writes into any
user's home, so it does not matter that the remote user is created later or has another uid. The
binary and the config are system-wide. The agent finds the config through `OPENCODE_CONFIG`,
set by the Feature's `containerEnv` and, for shells that did not receive the image environment, by
`/etc/profile.d/open-model-agent.sh` (which only fills it in when unset). A user's own
`~/.config/opencode/opencode.json` or a repo's `opencode.json` merges over it. The post-create hook
`open-model-agent-setup` runs as the remote user and only reports; it writes nothing.

## Options

- `endpoint` (default `http://localhost:11434/v1`, Ollama's): the base URL of the OpenAI-compatible
  API, ending in `/v1`. Inside a container `localhost` is the container, so name the host or service
  that runs the model. Not a secret; it is written to the config.
- `model` (default `qwen3-coder`): the model name as the endpoint knows it, set as the default. It
  must support tool calling. Empty: no default model; pick one with `/models`.
- `apiKeyEnv` (default `OPEN_MODEL_API_KEY`): the name of the environment variable holding the key.
  The key itself never goes in the image or the config. Leave the variable unset for a server that
  needs none. Empty: the config names no variable.
- `version` (default `latest`): an opencode release such as `1.19.6`. `latest` is resolved once at
  build through the `releases/latest` redirect, so two builds can differ. Pin it. The pinned list in
  `digests.txt` needs no network for its checksum.
- `sha256`: the tarball's digest for this architecture, for a version not in `digests.txt` when the
  release page cannot be read.
- `installTaskfile` (default `true`): install the tasks into the go-task registry.

To add a version to `digests.txt`: `curl -sSL https://github.com/anomalyco/opencode/releases/expanded_assets/v<v> | grep -oE 'digest for opencode-linux-(x64|arm64).tar.gz"[^>]*sha256:[0-9a-f]{64}'`, then check one against a download.

## State

No state of its own and no volume. opencode keeps its sessions and cache under the remote user's
`~/.local/share/opencode` and `~/.cache/opencode`; a Coder home volume keeps them, a rebuilt image
without one does not. Updates and session sharing are switched off in the config
(`OPENCODE_DISABLE_AUTOUPDATE=true` as well).

## Minimal `devcontainer.json`

```json
"features": {
  "ghcr.io/nabil-becker/devcontainer-features/open-model-agent:0": {
    "version": "1.19.6",
    "endpoint": "https://models.internal.example/v1",
    "model": "qwen3-coder"
  }
}
```

Provide the key as `OPEN_MODEL_API_KEY` in the container environment (for Coder, a workspace
parameter or secret), not in `devcontainer.json`.

## Verify it works

```bash
opencode --version
task open-model-agent:check
```

`check` (also the post-create line) prints the config path, the endpoint and whether it answers,
the default model and whether the key variable is set, never its value.

## Composition

`installsAfter` orders it behind `go-task` and the official `common-utils`. It augments no
official Feature and does not touch `claude-code` or `copilot`; the three agents live side by side.

## Tasks

- `open-model-agent:version`: show the installed opencode version.
- `open-model-agent:check`: report config, endpoint reachability, model and key variable.
- `open-model-agent:run`: start the agent in the current directory.
- `open-model-agent:models`: list the models opencode knows.

## Limits and troubleshooting

- Linux glibc, `x86_64` and `aarch64`; Alpine images fail the build.
- No model runtime and no weights are installed. A local Ollama would be a separate service (a
  sidecar or the host's), and a pull is many gigabytes; an opt-in option was weighed and left out
  until a consumer asks for it.
- The model decides the quality: coding agents need tool calling and a large context. Ollama's
  default context is small; raise it on the server (`OLLAMA_CONTEXT_LENGTH`).
- opencode loads its OpenAI-compatible provider package the first time it runs; if its bundled
  copy is missing in a version you pin, that first run needs the npm registry.
- Config keys follow opencode 1.19.x (`provider` with `npm: @ai-sdk/openai-compatible`); the schema
  is moving (`providers` is its newer form), so a major upgrade of the pin is tested before release.
- `could not resolve an opencode version` / `no digest for`: pin a version listed in `digests.txt`
  or set `sha256`.

## Why this one exists

No published Dev Container Feature for an open-model terminal agent is known to this repository, so
there is nothing to compare; `claude-code` and `copilot` serve vendor-hosted models.

## Changes

### [0.1.0] - 2026-12-01

#### Added

- First release: [opencode](https://opencode.ai) 1.19.6 pinned (SHA-256 in `digests.txt`; other versions are checked against the digest on the release page or the `sha256` option), pointed at an OpenAI-compatible endpoint through the `endpoint`, `model` and `apiKeyEnv` options. The system-wide config is `/usr/local/share/open-model-agent/opencode.json`, found through `OPENCODE_CONFIG`; the API key is read from an environment variable at run time and never written. Updates and session sharing are off. Installs system-wide, so it works when Envbuilder or the devcontainer CLI builds the image and the remote user is created later. Tasks `open-model-agent:version`, `:check`, `:run` and `:models`. Add the Feature, set the endpoint and model, rebuild; nothing else to do.

The full history is in [CHANGELOG.md](https://github.com/nabil-becker/devcontainer-features/blob/main/src/open-model-agent/CHANGELOG.md).

---

_Note: This file was auto-generated from the [devcontainer-feature.json](https://github.com/nabil-becker/devcontainer-features/blob/main/src/open-model-agent/devcontainer-feature.json).  Add additional notes to a `NOTES.md`._
