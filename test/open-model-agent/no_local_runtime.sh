#!/bin/bash
# Scenario 'no_local_runtime' (see scenarios.json): localRuntime=false, for a workspace that points at a
# remote endpoint.
set -e
# shellcheck disable=SC1091  # provided by the devcontainer CLI at test time
source dev-container-features-test-lib

check "opencode installed" opencode --version
check "no Ollama installed" bash -c "! command -v ollama && ! test -e /usr/local/lib/ollama"
check "settings say the runtime is off" grep -qx LOCAL_RUNTIME=false /usr/local/share/open-model-agent/settings.env
check "start does nothing and exits 0" bash -c "open-model-agent-local start | grep -F 'runtime is off'"
# shellcheck disable=SC2016  # expansion is meant to happen inside the inner bash
check "opencode state is still linked into the volume" bash -c '[ "$(readlink "$HOME/.local/share/opencode")" = /var/lib/devcontainer-features/open-model-agent/opencode/data ]'
check "nothing listens on the Ollama port" bash -c "! curl -fsS -m 2 http://127.0.0.1:11434/api/version"

reportResults
