#!/usr/bin/env bash
# Installs opencode (https://opencode.ai) from GitHub releases and writes the system-wide config that
# points it at an OpenAI-compatible endpoint. Feature options arrive as upper-cased environment
# variables (see devcontainer-feature.json): VERSION, SHA256, ENDPOINT, MODEL, APIKEYENV,
# LOCALRUNTIME, OLLAMAVERSION, PULLONSTART.
#
# opencode publishes no checksums file, but GitHub records a sha256 digest for every release asset.
# The tarball is verified against, in order: the SHA256 option, digests.txt (pinned in this Feature),
# then the digest shown on the release page. api.github.com is never called (rate limit).
# Ollama (the local runtime, localRuntime: true) is verified against digests.txt or, for another
# version, the release's own sha256sum.txt. No model weights are downloaded here: models are pulled
# at run time by the remote user into OLLAMA_MODELS (a volume).
#
# Runs as root at image build (Envbuilder or the devcontainer CLI). It never looks up, creates or
# writes into any user's home: everything lands system-wide, so the remote user may be created
# later, or not exist yet.
set -euo pipefail

# shellcheck source=src/open-model-agent/dcf-curl.sh
. "$(cd "$(dirname "$0")" && pwd)/dcf-curl.sh"

VERSION="${VERSION:-latest}"
SHA256="${SHA256:-}"
ENDPOINT="${ENDPOINT:-http://localhost:11434/v1}"
MODEL="${MODEL:-}"
APIKEYENV="${APIKEYENV-OPEN_MODEL_API_KEY}"
LOCALRUNTIME="${LOCALRUNTIME:-true}"
OLLAMAVERSION="${OLLAMAVERSION:-latest}"
PULLONSTART="${PULLONSTART:-true}"
repo="anomalyco/opencode"
here="$(cd "$(dirname "$0")" && pwd)"
conf_dir=/usr/local/share/open-model-agent

if [ "$(id -u)" -ne 0 ]; then
  echo "open-model-agent: install.sh must run as root (the devcontainer Feature lifecycle does this)." >&2
  exit 1
fi

if [[ ! "$ENDPOINT" =~ ^https?://[^[:space:]]+$ ]]; then
  echo "open-model-agent: endpoint '$ENDPOINT' is not an http(s) URL" >&2
  exit 1
fi
if [ -n "$APIKEYENV" ] && [[ ! "$APIKEYENV" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]; then
  echo "open-model-agent: apiKeyEnv '$APIKEYENV' is not an environment variable name" >&2
  exit 1
fi
if [ -n "$SHA256" ] && [[ ! "$SHA256" =~ ^[a-fA-F0-9]{64}$ ]]; then
  echo "open-model-agent: sha256 is not a hex digest" >&2
  exit 1
fi

missing=()
command -v curl >/dev/null 2>&1 || missing+=(curl ca-certificates)
command -v tar >/dev/null 2>&1 || missing+=(tar)
command -v jq >/dev/null 2>&1 || missing+=(jq)
if [ "$LOCALRUNTIME" = "true" ]; then
  command -v zstd >/dev/null 2>&1 || missing+=(zstd)
  command -v flock >/dev/null 2>&1 || missing+=(util-linux)
fi
if [ "${#missing[@]}" -gt 0 ]; then
  if command -v apt-get >/dev/null 2>&1; then
    apt-get update -qq
    apt-get install -y -qq --no-install-recommends "${missing[@]}"
    rm -rf /var/lib/apt/lists/*
  else
    echo "open-model-agent: missing ${missing[*]} and no apt-get to install them." >&2
    exit 1
  fi
fi

# glibc builds; an Alpine (musl) image needs the -musl assets, which this Feature does not take.
case "$(uname -m)" in
  x86_64 | amd64) arch=x64 ;;
  aarch64 | arm64) arch=arm64 ;;
  *)
    echo "open-model-agent: unsupported architecture $(uname -m)" >&2
    exit 1
    ;;
esac

# Resolve "latest" through the GitHub redirect rather than the API (no token, no rate limit).
if [ "$VERSION" = "latest" ]; then
  VERSION="$(dcf_curl -fsSIL -o /dev/null -w '%{url_effective}' "https://github.com/$repo/releases/latest" | sed -E 's#.*/tag/v?##')"
fi
VERSION="${VERSION#v}"
if [[ ! "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "open-model-agent: could not resolve an opencode version from '$VERSION'" >&2
  exit 1
fi

asset="opencode-linux-${arch}.tar.gz"
base_url="https://github.com/$repo/releases/download/v${VERSION}"

if [ -z "$SHA256" ]; then
  # 1. Digests pinned in this Feature: no network, nothing to rate-limit.
  SHA256="$(awk -v n="${asset}@${VERSION}" '$2 == n { print $1; exit }' "$here/digests.txt" 2>/dev/null || true)"
fi
if [ -z "$SHA256" ]; then
  # 2. The release page's asset list (github.com, not api.github.com).
  page="$(dcf_curl -fsSL "https://github.com/$repo/releases/expanded_assets/v${VERSION}" || true)"
  SHA256="$(printf '%s' "$page" | grep -oE "digest for ${asset//./\\.}\"[^>]*value=\"sha256:[0-9a-fA-F]{64}" | grep -oE '[0-9a-fA-F]{64}$' | head -n1 || true)"
  if [ -z "$SHA256" ]; then
    echo "open-model-agent: no digest for $asset v${VERSION} in digests.txt or on the release page. Set the sha256 option explicitly." >&2
    exit 1
  fi
fi

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
echo "open-model-agent: downloading opencode v${VERSION} (${asset})..."
dcf_curl -fsSL -o "$tmp/$asset" "$base_url/$asset"
echo "${SHA256}  $tmp/$asset" | sha256sum -c -

mkdir -p "$tmp/x"
tar -xzf "$tmp/$asset" -C "$tmp/x" opencode
install -m 0755 "$tmp/x/opencode" /usr/local/bin/opencode

# The system-wide config, built with jq so no option value can break the JSON. Holds the endpoint,
# the model and the NAME of the key variable, never a key (opencode substitutes {env:NAME} at run
# time). OPENCODE_CONFIG (containerEnv, and the profile.d snippet below) points at it; a user's own
# ~/.config/opencode or project opencode.json merges on top.
mkdir -p "$conf_dir"
jq -n --arg endpoint "$ENDPOINT" --arg model "$MODEL" --arg keyenv "$APIKEYENV" '
  {
    "$schema": "https://opencode.ai/config.json",
    update: "disable",
    autoupdate: false,
    share: "disabled",
    provider: {
      "open-model": (
        {
          npm: "@ai-sdk/openai-compatible",
          name: "Open-model endpoint",
          options: ({ baseURL: $endpoint } + (if $keyenv != "" then { apiKey: ("{env:" + $keyenv + "}") } else {} end)),
          models: (if $model != "" then { ($model): { name: $model } } else {} end)
        }
      )
    }
  }
  + (if $model != "" then { model: ("open-model/" + $model) } else {} end)' >"$conf_dir/opencode.json"
chmod 0644 "$conf_dir/opencode.json"

# For shells where the image environment did not carry containerEnv (some Envbuilder and terminal
# setups). Only fills the variable in when it is unset, so a repo's own value wins.
cat >/etc/profile.d/open-model-agent.sh <<'P'
# Installed by the open-model-agent Feature.
if [ -z "${OPENCODE_CONFIG:-}" ] && [ -r /usr/local/share/open-model-agent/opencode.json ]; then
  export OPENCODE_CONFIG=/usr/local/share/open-model-agent/opencode.json
fi
export OPENCODE_DISABLE_AUTOUPDATE="${OPENCODE_DISABLE_AUTOUPDATE:-true}"
# Where the container's start hooks did not run (Envbuilder runs a Feature's hooks only in some
# setups), the first interactive shell starts the local model server. Idempotent and quiet; set
# OPEN_MODEL_AGENT_AUTOSTART=0 to stop it.
case "$-" in
  *i*)
    if [ "${OPEN_MODEL_AGENT_AUTOSTART:-1}" != 0 ] && [ "$(id -u)" -ne 0 ] \
      && grep -qx 'LOCAL_RUNTIME=true' /usr/local/share/open-model-agent/settings.env 2>/dev/null \
      && command -v open-model-agent-local >/dev/null 2>&1; then
      (open-model-agent-local start --quiet >/dev/null 2>&1 &)
    fi
    ;;
esac
P
chmod 0644 /etc/profile.d/open-model-agent.sh

install -m 0755 "$here/open-model-agent-setup.sh" /usr/local/bin/open-model-agent-setup

# ---------------------------------------------------------------- Ollama ----
if [ "$LOCALRUNTIME" = "true" ]; then
  orepo="ollama/ollama"
  case "$arch" in x64) oarch=amd64 ;; *) oarch=arm64 ;; esac
  if [ "$OLLAMAVERSION" = "latest" ]; then
    OLLAMAVERSION="$(dcf_curl -fsSIL -o /dev/null -w '%{url_effective}' "https://github.com/$orepo/releases/latest" | sed -E 's#.*/tag/v?##')"
  fi
  OLLAMAVERSION="${OLLAMAVERSION#v}"
  if [[ ! "$OLLAMAVERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "open-model-agent: could not resolve an Ollama version from '$OLLAMAVERSION'" >&2
    exit 1
  fi
  oasset="ollama-linux-${oarch}.tar.zst"
  obase="https://github.com/$orepo/releases/download/v${OLLAMAVERSION}"
  osum="$(awk -v n="${oasset}@${OLLAMAVERSION}" '$2 == n { print $1; exit }' "$here/digests.txt" 2>/dev/null || true)"
  if [ -z "$osum" ]; then
    # The publisher's own checksum file, "<digest>  ./<asset>".
    osum="$(dcf_curl -fsSL "$obase/sha256sum.txt" | awk -v n="./${oasset}" '$2 == n { print $1; exit }' || true)"
  fi
  if [[ ! "$osum" =~ ^[a-fA-F0-9]{64}$ ]]; then
    echo "open-model-agent: no sha256 for $oasset v${OLLAMAVERSION} in digests.txt or the release's sha256sum.txt" >&2
    exit 1
  fi
  # The archive is about 1.7 GB (it carries the GPU libraries): keep it off a small /tmp.
  otmp="$(mktemp -d /var/tmp/oma-ollama.XXXXXX)"
  trap 'rm -rf "$tmp" "$otmp"' EXIT
  echo "open-model-agent: downloading Ollama v${OLLAMAVERSION} (${oasset}, large)..."
  dcf_curl -fsSL -o "$otmp/$oasset" "$obase/$oasset"
  echo "${osum}  $otmp/$oasset" | sha256sum -c -
  # Replace a previous copy whole so a re-run leaves the same result. bin/ollama and lib/ollama.
  rm -rf /usr/local/lib/ollama
  tar --zstd -xf "$otmp/$oasset" -C /usr/local
  rm -rf "$otmp"
  /usr/local/bin/ollama --version 2>&1 | head -n 2 || true
fi

{
  echo "LOCAL_RUNTIME=$LOCALRUNTIME"
  echo "PULL_ON_START=$PULLONSTART"
} >"$conf_dir/settings.env"
chmod 0644 "$conf_dir/settings.env"
install -m 0755 "$here/dcf-persist.sh" /usr/local/bin/dcf-persist
install -m 0755 "$here/open-model-agent-local.sh" /usr/local/bin/open-model-agent-local

/usr/local/bin/opencode --version

# ---------------------------------------------------- Feature Taskfile ----
# Drop this Feature's taskfile.yml where the go-task Feature's registry picks
# it up (namespace = Feature id), and refresh the registry if go-task is
# already installed; otherwise go-task refreshes it when it installs. See
# the go-task Feature README for the one-line root Taskfile include.
if [ "${INSTALLTASKFILE:-true}" = "true" ]; then
  includes_d=/usr/local/share/go-task/includes.d
  mkdir -p "$includes_d"
  install -m 0644 "$(cd "$(dirname "$0")" && pwd)/taskfile.yml" "$includes_d/open-model-agent.yml"
  if command -v task-features-registry >/dev/null 2>&1; then task-features-registry; fi
fi
