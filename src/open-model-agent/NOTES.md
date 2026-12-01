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
