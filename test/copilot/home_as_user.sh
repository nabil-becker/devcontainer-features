#!/bin/bash
# Scenario home_as_user: the copilot Feature with default options, the remote user vscode (uid 1000 in
# the image, remapped to the host uid by the devcontainer CLI).
# Copilot's state folder must exist, belong to that user, be mode 700 and work for a first copilot
# run, which otherwise fails with "Failed to initialize session: ... Permission denied (os error 13)".
# That error needs no login to show: a usable folder gets past it to "No authentication information
# found", so each case runs `copilot -p` with no token and checks which of the two it says.
# The devcontainer CLI always applies the Feature's mount; Envbuilder ignores it and runs no Feature
# hook, which is played here with COPILOT_FEATURE_HOME on a folder of the image (the Feature path as
# Envbuilder leaves it: root's, or missing) with real sudo, and as a user with no sudo in a login shell.
# shellcheck disable=SC2016,SC2088  # the checks are expanded by the inner bash on purpose
set -e
# shellcheck disable=SC1091  # provided by the devcontainer CLI at test time
source dev-container-features-test-lib

F=/var/lib/devcontainer-features/copilot
first_run() { # [env...]: what a first copilot run says, with no token; never its token
  (cd /tmp && env -u COPILOT_GITHUB_TOKEN -u GH_TOKEN -u GITHUB_TOKEN "$@" timeout 60 copilot -p hi --no-auto-update </dev/null 2>&1 | head -n 3)
}
export -f first_run

# vscode is uid 1000 in the image; the devcontainer CLI remaps it to the host's uid (1001 on GitHub's
# runners), so the check is "not root", not a fixed number.
check "the tests run as the non-root remote user" bash -c '[ "$(id -u)" != 0 ] && [ "$(id -un)" = vscode ]'
check "COPILOT_HOME is the Feature path" bash -c "[ \"\$COPILOT_HOME\" = $F ]"
check "the state folder exists, is vscode's and mode 700" bash -c "[ \"\$(stat -c '%U %a' $F)\" = 'vscode 700' ]"
check "the state folder is writable by vscode" bash -c "t=$F/.probe.\$\$ && touch \"\$t\" && rm -f \"\$t\""
check "copilot --version runs as vscode" bash -c "copilot --version | grep -Eq 'Copilot CLI [0-9]+\.'"
check "~/.copilot links to the state folder" bash -c "[ \"\$(readlink ~/.copilot)\" = $F ]"
check "a first copilot run gets past the state folder (no Permission denied)" bash -c "o=\$(first_run); printf '%s' \"\$o\" | grep -q 'No authentication information' && ! printf '%s' \"\$o\" | grep -qi 'permission denied'"
check "the old failure shows on an unusable folder (the check can fail)" bash -c "first_run COPILOT_HOME=/var/lib/devcontainer-features/not-there | grep -q 'Permission denied'"
check "the build recorded the remote user" grep -qx 'REMOTE_USER=vscode' /usr/local/share/copilot-feature/options.env
check "copilot-home on PATH, root-owned" bash -c "[ \"\$(stat -c %U \"\$(command -v copilot-home)\")\" = root ]"
check "the login-shell snippet is installed" test -r /etc/profile.d/copilot-home.sh
check "a login shell keeps COPILOT_HOME on the Feature path" bash -c "[ \"\$(bash -lc 'echo \$COPILOT_HOME')\" = $F ]"

# Run as root (a builder that runs hooks as root): nothing left root's, the rest done as vscode.
check "copilot-setup as root reports the folder" bash -c "sudo copilot-setup | grep -Eq '^copilot: $F \((volume|bind|image), writable\)\$'"
check "copilot-setup as root leaves nothing root-owned in the folder" bash -c "[ -z \"\$(sudo find $F -user root -print -quit)\" ] && [ \"\$(stat -c '%U %a' $F)\" = 'vscode 700' ]"
check "copilot-setup as root keeps ~/.copilot vscode's" bash -c "[ \"\$(stat -c %U ~/.copilot)\" = vscode ]"
check "copilot-setup is idempotent" bash -c "copilot-setup >/dev/null && copilot-setup | grep -Eq '^copilot: $F \((volume|bind|image), writable\)\$'"
check "a folder handed to root is handed back" bash -c "sudo chown root:root $F && sudo chmod 755 $F && copilot-setup >/dev/null && [ \"\$(stat -c '%U %a' $F)\" = 'vscode 700' ]"

# Envbuilder, played: the Feature path is a root-owned folder of the image, not a mount.
check "no mount, with sudo: the Feature path becomes a link to ~/.copilot" bash -c '
  E=/var/lib/devcontainer-features/envb-sudo; sudo mkdir -p "$E"; sudo chmod 755 "$E"
  export HOME; HOME="$(mktemp -d)"
  COPILOT_FEATURE_HOME="$E" COPILOT_HOME="$E" copilot-home | grep -q "not a mount here" || exit 1
  [ "$(readlink "$E")" = "$HOME/.copilot" ] || exit 1
  [ "$(stat -L -c "%U %a" "$E")" = "vscode 700" ] || exit 1
  first_run COPILOT_HOME="$E" | grep -q "No authentication information"'
check "no mount, no sudo: a login shell uses ~/.copilot and copilot runs" bash -c '
  sudo useradd -m -s /bin/bash nosudo 2>/dev/null || true
  E=/var/lib/devcontainer-features/envb-nosudo
  o=$(sudo runuser -u nosudo -- env COPILOT_HOME="$E" COPILOT_FEATURE_HOME="$E" bash -lc "cd; echo CH=\$COPILOT_HOME; stat -c \"%U %a\" ~/.copilot; timeout 60 copilot -p hi --no-auto-update </dev/null 2>&1 | head -n 1")
  printf "%s\n" "$o" | grep -qx "CH=/home/nosudo/.copilot" && printf "%s\n" "$o" | grep -qx "nosudo 700" && printf "%s" "$o" | grep -q "No authentication information"'
check "no mount, no sudo: copilot-setup prints the one-line remoteEnv hint" bash -c '
  E=/var/lib/devcontainer-features/envb-nosudo2
  sudo runuser -u nosudo -- env HOME=/home/nosudo COPILOT_HOME="$E" COPILOT_FEATURE_HOME="$E" copilot-setup 2>&1 | grep -q "remoteEnv"'
check "no token value is ever printed" bash -c "! COPILOT_GITHUB_TOKEN=ghp_secretvalue copilot-setup 2>&1 | grep -q secretvalue"

reportResults
