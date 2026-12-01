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
check "default model is set" jq -e '.model == "open-model/qwen3-coder"' "$conf"
check "key is a variable reference, not a value" jq -e '.provider["open-model"].options.apiKey == "{env:OPEN_MODEL_API_KEY}"' "$conf"
check "OPENCODE_CONFIG points at the config" bash -c "[ \"\$OPENCODE_CONFIG\" = $conf ] || grep -q OPENCODE_CONFIG /etc/profile.d/open-model-agent.sh"
check "opencode reads the config" bash -c "OPENCODE_CONFIG=$conf opencode debug config | grep -q open-model"
check "setup script reports and exits 0" open-model-agent-setup
check "taskfile registered" test -f /usr/local/share/go-task/includes.d/open-model-agent.yml

reportResults
