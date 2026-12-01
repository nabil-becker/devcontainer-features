#!/bin/bash
# Scenario 'custom_endpoint' (see scenarios.json): endpoint, model and apiKeyEnv set.
set -e
# shellcheck disable=SC1091  # provided by the devcontainer CLI at test time
source dev-container-features-test-lib

conf=/usr/local/share/open-model-agent/opencode.json

check "endpoint written" jq -e '.provider["open-model"].options.baseURL == "https://models.example.invalid/v1"' "$conf"
check "model written" jq -e '.model == "open-model/deepseek-coder-v2" and (.provider["open-model"].models | has("deepseek-coder-v2"))' "$conf"
check "key variable named, no key value" jq -e '.provider["open-model"].options.apiKey == "{env:MY_MODEL_KEY}"' "$conf"
check "setup script names the variable" bash -c "open-model-agent-setup | grep -F 'MY_MODEL_KEY is not set'"

reportResults
