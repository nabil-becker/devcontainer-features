
# Open-model terminal coding agent (opencode) (open-model-agent)

A terminal coding agent for open-weight models, with the local runtime to run them: installs opencode (https://opencode.ai, MIT) and Ollama (https://ollama.com, MIT) as release artifacts verified by SHA-256, and points opencode at an OpenAI-compatible endpoint, by default the Ollama server this Feature starts on 127.0.0.1:11434 as the remote user at container start (a postStartCommand, never fatal). Models are never baked into the image: they are pulled at run time into OLLAMA_MODELS, inside the Feature's one named volume (which also keeps opencode's own config, data, cache and state and the Feature's logs) so they survive rebuilds, by a background pull of the configured model at first start (pullOnStart) or by task open-model-agent:pull. localRuntime: false installs no Ollama, for a workspace that points at a remote endpoint (Ollama, vLLM, LM Studio or a hosted API). The API key is read from an environment variable at run time and never written anywhere. Works when the image is built by Envbuilder or the devcontainer CLI: nothing depends on the remote user existing at install time.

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
| model | Model name exactly as the endpoint knows it (for the local Ollama the tag). The agent's default model, and what pullOnStart pulls. Needs tool-calling support. The default qwen3:4b is a 2.5 GB download that runs on a CPU-only workspace with about 8 GB of RAM; qwen3:8b (5.2 GB, 16 GB of RAM) is a step up. Empty: no default is set and nothing is pulled. | string | qwen3:4b |
| apiKeyEnv | Name of the environment variable the agent reads the API key from at run time. The key itself never goes in the image or the config. Leave the variable unset for a server that needs no key (a local Ollama); empty here: the config names no key variable. | string | OPEN_MODEL_API_KEY |
| localRuntime | Install Ollama and run its server inside the container (127.0.0.1:11434, started at container start as the remote user), so the default endpoint works with no setup. The archive is about 1.7 GB and carries the GPU libraries; a GPU is used only when the container is given one, CPU works out of the box. false: install no Ollama and start nothing, for a workspace that points 'endpoint' at a remote server. | boolean | true |
| ollamaVersion | Ollama release to install when localRuntime is true (e.g. '0.40.19', with or without a leading 'v'), or 'latest'. Pin it: a version listed in the Feature's digests.txt needs no checksum lookup; another is checked against the release's own sha256sum.txt. | string | latest |
| pullOnStart | Set false to stop the automatic model download on first start. true (default): at container start, pull the configured 'model' in the background into the model store when the server is local and the model is missing (a one-time download, logged to ~/.local/state/open-model-agent/pull.log). With false, pull it yourself with task open-model-agent:pull; do that before choosing a large model. A single start can also skip the download with OPEN_MODEL_AGENT_PULL=0 in the container environment. | boolean | true |

## How it fits

```text
  terminal ---> opencode ---HTTP--> 127.0.0.1:11434  Ollama server, started at container start
  (this Feature)   |                 (localRuntime, default)   models in a volume, pulled at run time
                   |       ---HTTPS-> or any OpenAI-compatible endpoint you run or rent
                   |                 (vLLM | LM Studio | hosted API; set endpoint, localRuntime: false)
                   +-- config: /usr/local/share/open-model-agent/opencode.json (image, no secret)
                   +-- key:    $OPEN_MODEL_API_KEY (environment, at run time)
```

| Data | Where it lives | Storage tier |
| --- | --- | --- |
| Endpoint, model, key variable name | the image, the system config file | 1 git (it is built from your `devcontainer.json`) |
| Model weights | `$OPEN_MODEL_AGENT_HOME/models` (`OLLAMA_MODELS`), in the Feature's one volume (2 GB and up per model) | 4 working set (survive rebuilds on the volume; re-pullable) |
| opencode config, data (sessions), cache, state | the remote user's `~/.config/opencode`, `~/.local/share/opencode`, `~/.cache/opencode`, `~/.local/state/opencode`, symlinked into the volume | 4 working set (survive rebuilds on the volume) |
| Server and pull logs | `~/.local/state/open-model-agent/`, symlinked into the volume | 4 working set |
| API key | the environment of the container (a Coder parameter, a secret), never this Feature | none |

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
into a shell. With `localRuntime` (the default) it also installs Ollama (MIT, `github.com/ollama/ollama`):
`ollama-linux-<amd64|arm64>.tar.zst` into `/usr/local` (`bin/ollama`, `lib/ollama`), checked with
`sha256sum -c` against `digests.txt` or, for another version, the release's own `sha256sum.txt`.
The archive is about 1.7 GB because it carries the GPU libraries, so the image grows by roughly
that much extracted; `zstd` and `flock` (`util-linux`) are installed with apt when missing. No model
weights are downloaded at build: models are pulled at run time into the volume.

Why opencode: it is MIT-licensed, maintained, ships as one static-ish binary per platform (no Node
or Python for the Feature to manage), and talks to any OpenAI-compatible endpoint, so the model
side is a config line. Weighed and not chosen: aider (a Python application, so a private venv to
verify and pin, and it edits through git commits rather than an interactive tool loop), goose (also
a release binary, but its default model setup is its own provider list and the community recipes
target hosted models first), and the Codex and Gemini CLIs (vendor-tied, even where they accept a
custom endpoint). The agent is one choice, not an option: a second agent would double the verified
install and the docs for little gain. Ollama is the local runtime because it serves the
OpenAI-compatible API opencode needs, runs on CPU, uses a GPU when the container has one, and
ships as a release archive with a checksum file (vLLM needs a GPU and a Python stack; llama.cpp's
server has no model store or pull).

## How it works under Envbuilder and the devcontainer CLI

`install.sh` runs as root, needs no Docker daemon and never looks up, creates or writes into any
user's home, so it does not matter that the remote user is created later or has another uid. The
binary and the config are system-wide. The agent finds the config through `OPENCODE_CONFIG`,
set by the Feature's `containerEnv` and, for shells that did not receive the image environment, by
`/etc/profile.d/open-model-agent.sh` (which only fills it in when unset). A user's own
`~/.config/opencode/opencode.json` or a repo's `opencode.json` merges over it. The post-create hook
`open-model-agent-setup` runs as the remote user and only reports.

The Ollama server is never started at build. `open-model-agent-local start` (the Feature's
`postStartCommand`) runs as the remote user at container start: it makes the model store usable
(`dcf-persist`), starts `ollama serve` detached on 127.0.0.1:11434 with its log in
`~/.local/state/open-model-agent/ollama.log`, and, with `pullOnStart`, pulls the configured model in
the background. It is idempotent (an answering server is left alone; a lock stops two starters) and
never fatal.

What Envbuilder 1.3.0 honours (its devcontainer.json support table): Feature `containerEnv` yes;
`mounts`, in `devcontainer.json` and in a Feature, **not supported** (tracked upstream); lifecycle
hooks from a Feature are not listed in that table, and `postStartCommand` needs the template to
run Envbuilder's post-start script. So under Envbuilder the Feature's model volume is **not
mounted**, and the start hook may not run. Two fallbacks are built in: the first interactive shell
starts the server (the `/etc/profile.d` snippet calls `open-model-agent-local start --quiet`; set
`OPEN_MODEL_AGENT_AUTOSTART=0` to stop it), and `task open-model-agent:serve` does it by hand.
For the volume to be there under Envbuilder, the **Coder template** mounts one named volume (or a
folder of the home volume) at `/var/lib/devcontainer-features/open-model-agent`, the same pattern as
every state-owning Feature of this collection (one volume per Feature); the Feature's hooks then
link opencode's state into it and put the models in it. The remote user must own it; `dcf-persist`
hands it over at start when it can. Without that mount the same paths are used inside the container
filesystem and are lost on rebuild. A feature's `containerEnv` cannot be changed by an option
(metadata is static); a repo's own `containerEnv` (`OPEN_MODEL_AGENT_HOME`, `OLLAMA_MODELS`) wins.

## Options

- `endpoint` (default `http://localhost:11434/v1`, the local Ollama): the base URL of the
  OpenAI-compatible API, ending in `/v1`. With `localRuntime` it is this container's own server; for
  a remote one name the host or service (`localhost` is the container itself) and set
  `localRuntime` to `false`. Not a secret; it is written to the config.
- `model` (default `qwen3:4b`): the model name as the endpoint knows it, set as the default. It
  must support tool calling. `qwen3:4b` is a 2.5 GB download chosen because it has native tool
  calling and runs on a CPU-only workspace (about 8 GB of RAM, a few to ten tokens a second on 8
  vCPUs); `qwen3:8b` (5.2 GB, about 16 GB of RAM) is better and slower; a 30B-class coder model
  (`qwen3-coder`, about 19 GB) wants a GPU. Empty: no default model; nothing is pulled.
- `apiKeyEnv` (default `OPEN_MODEL_API_KEY`): the name of the environment variable holding the key.
  The key itself never goes in the image or the config. Leave the variable unset for a server that
  needs none. Empty: the config names no variable.
- `localRuntime` (default `true`): install Ollama and run it in the container. `false` installs
  none of it and starts nothing; point `endpoint` at a remote server.
- `pullOnStart` (default `true`): set `false` to stop the automatic model download on first start.
  On, it pulls `model` in the background when the server is local and the model is missing
  (one-time, logged to `~/.local/state/open-model-agent/pull.log`). Turn it off before choosing a
  large model, then `task open-model-agent:pull`. `OPEN_MODEL_AGENT_PULL=0` in the container
  environment skips it for one start without rebuilding.
- `ollamaVersion` (default `latest`): an Ollama release such as `0.40.19`; `latest` is resolved at
  build. The pinned list in `digests.txt` needs no lookup.
- `version` (default `latest`): an opencode release such as `1.19.6`. `latest` is resolved once at
  build through the `releases/latest` redirect, so two builds can differ. Pin it. The pinned list in
  `digests.txt` needs no network for its checksum.
- `sha256`: the tarball's digest for this architecture, for a version not in `digests.txt` when the
  release page cannot be read.
- `installTaskfile` (default `true`): install the tasks into the go-task registry.

To add a version to `digests.txt`: `curl -sSL https://github.com/anomalyco/opencode/releases/expanded_assets/v<v> | grep -oE 'digest for opencode-linux-(x64|arm64).tar.gz"[^>]*sha256:[0-9a-f]{64}'`, then check one against a download.

## State

One named volume, `open-model-agent-${devcontainerId}`, mounted at
`/var/lib/devcontainer-features/open-model-agent` (`OPEN_MODEL_AGENT_HOME`), declared in the
Feature's `mounts` (honoured by the devcontainer CLI and Docker; **not by Envbuilder**, where the
template mounts it, see above). It is declared even with `localRuntime` off (metadata is static).
Inside it:

```text
models/            the Ollama model store (OLLAMA_MODELS)
logs/              server and pull logs      <- ~/.local/state/open-model-agent
opencode/config/   <- ~/.config/opencode
opencode/data/     <- ~/.local/share/opencode   (sessions, auth)
opencode/cache/    <- ~/.cache/opencode
opencode/state/    <- ~/.local/state/opencode
```

`open-model-agent-local persist` (run by the post-create setup and at every start, never fatal)
makes the volume usable for the remote user with `dcf-persist` and links the home paths into it;
a real directory already in the home is moved in, a foreign symlink is left alone. The links are
made at run time because the remote user may not exist at build. Disk: budget 2 GB and up per
model plus the 1.7 GB runtime in the image. Updates and session sharing are switched off in the config
(`OPENCODE_DISABLE_AUTOUPDATE=true` as well).

## Minimal `devcontainer.json`

```json
"features": {
  "ghcr.io/nabil-becker/devcontainer-features/open-model-agent:0": {
    "version": "1.19.6",
    "localRuntime": false,
    "endpoint": "https://models.internal.example/v1",
    "model": "qwen3:4b"
  }
}
```

The default (no options) runs Ollama in the container and pulls `qwen3:4b`; the block above points
at a remote endpoint instead. Provide the key as `OPEN_MODEL_API_KEY` in the container environment (for Coder, a workspace
parameter or secret), not in `devcontainer.json`.

## Verify it works

```bash
opencode --version
ollama --version
task open-model-agent:check     # config, endpoint answering, model, key variable
task open-model-agent:pull      # first time: fetch the model (or let pullOnStart do it)
task open-model-agent:run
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
- `open-model-agent:serve`: start the local server (and the background pull) if it is not running.
- `open-model-agent:pull`: pull `MODEL` (default: the configured one) into the store, with progress.
- `open-model-agent:logs`: the end of the server and pull logs.

## Limits and troubleshooting

- Linux glibc, `x86_64` and `aarch64`; Alpine images fail the build.
- No weights are in the image; the first pull needs the network and the disk (2 GB and up).
- CPU works out of the box and is slow; a GPU is used only when the container is given one
  (the runtime's CUDA libraries are included, the engine must pass the device through), which
  this Feature neither requires nor arranges.
- The model decides the quality: coding agents need tool calling and a large context. Ollama's
  default context is small; raise it on the server (`OLLAMA_CONTEXT_LENGTH` in the container
  environment).
- Under Envbuilder the volume mount and possibly the start hook do not apply: see above. Without
  a start hook the server starts in the first interactive shell.
- The server listens on loopback only; to share it, set `OLLAMA_HOST` yourself and mind who can
  reach it.
- opencode loads its OpenAI-compatible provider package the first time it runs; if its bundled
  copy is missing in a version you pin, that first run needs the npm registry.
- Config keys follow opencode 1.19.x (`provider` with `npm: @ai-sdk/openai-compatible`); the schema
  is moving (`providers` is its newer form), so a major upgrade of the pin is tested before release.
- `could not resolve an opencode version` / `no digest for`: pin a version listed in `digests.txt`
  or set `sha256`.

## Why this one exists

No published Dev Container Feature for an open-model terminal agent is known to this repository, so
there is nothing to compare for the agent (Ollama has community Features too; not compared here); `claude-code` and `copilot` serve vendor-hosted models.

## Changes

### [0.1.0] - 2026-12-01

#### Added

- First release: [opencode](https://opencode.ai) 1.19.6 pinned (SHA-256 in `digests.txt`; other versions are checked against the digest on the release page or the `sha256` option), pointed at an OpenAI-compatible endpoint through the `endpoint`, `model` and `apiKeyEnv` options. The system-wide config is `/usr/local/share/open-model-agent/opencode.json`, found through `OPENCODE_CONFIG`; the API key is read from an environment variable at run time and never written. Updates and session sharing are off. Installs system-wide, so it works when Envbuilder or the devcontainer CLI builds the image and the remote user is created later. Tasks `open-model-agent:version`, `:check`, `:run` and `:models`. Includes the local runtime: Ollama (pinned, SHA-256 checked) installed with `localRuntime` (default on) and started as the remote user at container start on 127.0.0.1:11434, so the default endpoint works with no setup; set `localRuntime: false` for a remote endpoint. Models are never in the image: they are pulled at run time into `OLLAMA_MODELS`, inside the Feature's one volume `open-model-agent-<id>` at `/var/lib/devcontainer-features/open-model-agent`, which also keeps opencode's own config, data, cache and state and the Feature's logs through symlinks made at run time (Envbuilder does not mount it: the Coder template must, see NOTES), by `pullOnStart` (default on; `false` stops the automatic download, `OPEN_MODEL_AGENT_PULL=0` skips it for one start; background, default model `qwen3:4b`, 2.5 GB, CPU-friendly) or `task open-model-agent:pull`. Tasks `serve`, `pull` and `logs`. Add the Feature, rebuild and start; the first start downloads the model.

The full history is in [CHANGELOG.md](https://github.com/nabil-becker/devcontainer-features/blob/main/src/open-model-agent/CHANGELOG.md).

---

_Note: This file was auto-generated from the [devcontainer-feature.json](https://github.com/nabil-becker/devcontainer-features/blob/main/src/open-model-agent/devcontainer-feature.json).  Add additional notes to a `NOTES.md`._
