#!/bin/bash
# Scenario 'no_taskfile' (see scenarios.json): installTaskfile=false.
set -e
# shellcheck disable=SC1091  # provided by the devcontainer CLI at test time
source dev-container-features-test-lib

check "opencode still installed" opencode --version
check "taskfile absent" bash -c "! test -e /usr/local/share/go-task/includes.d/open-model-agent.yml"

reportResults
