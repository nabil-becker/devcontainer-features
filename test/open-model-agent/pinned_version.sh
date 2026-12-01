#!/bin/bash
# Scenario 'pinned_version' (see scenarios.json): version=1.19.6, remoteUser=vscode.
set -e
# shellcheck disable=SC1091  # provided by the devcontainer CLI at test time
source dev-container-features-test-lib

check "opencode 1.19.6 installed" bash -c "opencode --version | grep -F '1.19.6'"
# shellcheck disable=SC2016  # expansion is meant to happen inside the inner bash
check "runs as non-root user" bash -c '[ "$(id -u)" -ne 0 ] && opencode --version'
check "config readable by the non-root user" jq -e .provider /usr/local/share/open-model-agent/opencode.json

reportResults
