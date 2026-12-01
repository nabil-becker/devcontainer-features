#!/bin/bash
# Auto-generated scenario: the open-model-agent Feature with default options. Run with:
#   devcontainer features test -f open-model-agent --skip-scenarios .
set -e
# shellcheck disable=SC1091  # provided by the devcontainer CLI at test time
source dev-container-features-test-lib

conf=/usr/local/share/open-model-agent/opencode.json

check "opencode is on PATH" command -v opencode
check "opencode reports a version" bash -c "opencode --version | grep -E '[0-9]+\.[0-9]+\.[0-9]+'"
# shellcheck disable=SC2016  # expansion is meant to happen inside the inner bash
check "binary is root-owned" bash -c '[ "$(stat -c %U "$(readlink -f "$(command -v opencode)")")" = root ]'
check "config is valid JSON with the default endpoint" jq -e '.provider["open-model"].options.baseURL == "http://localhost:11434/v1"' "$conf"
check "default model is set" jq -e '.model == "open-model/qwen3:4b"' "$conf"
check "key is a variable reference, not a value" jq -e '.provider["open-model"].options.apiKey == "{env:OPEN_MODEL_API_KEY}"' "$conf"
check "OPENCODE_CONFIG points at the config" bash -c "[ \"\$OPENCODE_CONFIG\" = $conf ] || grep -q OPENCODE_CONFIG /etc/profile.d/open-model-agent.sh"
check "opencode reads the config" bash -c "OPENCODE_CONFIG=$conf opencode debug config | grep -q open-model"
check "setup script reports and exits 0" open-model-agent-setup
check "ollama is on PATH and reports a version" bash -c "ollama --version 2>&1 | grep -E '[0-9]+\\.[0-9]+\\.[0-9]+'"
check "local runtime is on in the settings" grep -qx LOCAL_RUNTIME=true /usr/local/share/open-model-agent/settings.env
check "server settings are in the environment" bash -c "[ \"\$OLLAMA_HOST\" = 127.0.0.1:11434 ] && [ \"\$OLLAMA_MODELS\" = /var/lib/devcontainer-features/open-model-agent/models ]"
check "start brings the server up (no model pull)" env OPEN_MODEL_AGENT_PULL=0 open-model-agent-local start
check "the API answers on 127.0.0.1:11434" bash -c "curl -fsS -m 5 http://127.0.0.1:11434/api/version | grep -q version"
check "a second start is a no-op" env OPEN_MODEL_AGENT_PULL=0 open-model-agent-local start --quiet
# shellcheck disable=SC2016  # expansion is meant to happen inside the inner bash
check "the server log exists" bash -c 'test -s "${XDG_STATE_HOME:-$HOME/.local/state}/open-model-agent/ollama.log"'
check "setup reports the endpoint answering" bash -c "open-model-agent-setup | grep -F 'answers'"
check "taskfile registered" test -f /usr/local/share/go-task/includes.d/open-model-agent.yml

reportResults
