#!/usr/bin/env bash
# copilot-setup: the copilot Feature's postCreateCommand, run as the remote user from the
# workspace folder after every create/rebuild; also behind `task copilot:setup`. Idempotent,
# never fatal: a problem is reported, not allowed to abort the rest of post-create.
#
# 1. copilot-home resolves Copilot's state directory and makes it exist, belong to the remote user
#    and be mode 700: the Feature's named volume (or a bind mount a repo put on the same target) when
#    it is mounted, else ~/.copilot, with COPILOT_HOME's path linked to it (see copilot-home). Copilot
#    refuses a home that is writable by group or other, and its first session fails with "failed to
#    register ownership for session" when the folder is missing or not the user's. Run as root (a
#    builder that runs hooks as root), it works for the remote user recorded at build, never leaves
#    a root-owned folder, and runs the rest as that user.
# 2. With attach=facilitator, registers the facilitator's MCP entry through Copilot's own command
#    (agent-adapter-copilot mcp-attach). That needs no login.
# 3. Reports the copilot version and where its login comes from, never the token. The Feature never
#    logs in and never stores a token (NFR-13): `copilot login`, or COPILOT_GITHUB_TOKEN, GH_TOKEN
#    or GITHUB_TOKEN in the environment.
#
# `copilot-setup attach` runs step 2 alone (task copilot:attach), whatever the option says.
set -u

# Defaults baked by install.sh from the Feature options. COPILOT_SETUP_ATTACH in the environment
# (containerEnv) overrides the option without a rebuild.
# shellcheck disable=SC1091  # written by install.sh at image build
[ -f /usr/local/share/copilot-feature/options.env ] && source /usr/local/share/copilot-feature/options.env
attach="${COPILOT_SETUP_ATTACH-${ATTACH:-}}"

home_cmd() { # copilot-home, or a plain fallback when an older image lacks it
  if command -v copilot-home >/dev/null 2>&1; then copilot-home "$@"
  else dcf-persist --label copilot "${COPILOT_HOME:-$HOME/.copilot}" >/dev/null; chmod 700 "${COPILOT_HOME:-$HOME/.copilot}" 2>/dev/null; [ "${1:-}" = --path ] && echo "${COPILOT_HOME:-$HOME/.copilot}"
  fi
}

# As root: prepare the folder for the remote user, then go on as that user, so Copilot's own files
# (the MCP entry, its config) are theirs. COPILOT_SETUP_AS_USER stops a second hand-over.
if [ "$(id -u)" -eq 0 ] && [ -z "${COPILOT_SETUP_AS_USER:-}" ]; then
  # shellcheck disable=SC2153  # REMOTE_USER comes from options.env
  ruser="${REMOTE_USER:-}"
  [ -n "$ruser" ] || ruser="$(getent passwd 1000 2>/dev/null | cut -d: -f1)"
  if [ -n "$ruser" ] && [ "$ruser" != root ] && getent passwd "$ruser" >/dev/null 2>&1; then
    home_cmd --quiet --user "$ruser"
    if command -v runuser >/dev/null 2>&1; then
      exec runuser -u "$ruser" -- env COPILOT_SETUP_AS_USER=1 "$0" "$@"
    elif command -v su >/dev/null 2>&1; then
      # shellcheck disable=SC2016  # expanded by the inner shell
      exec su -s /bin/sh "$ruser" -c 'COPILOT_SETUP_AS_USER=1 exec "$0" "$@"' "$0" "$@"
    fi
    echo "copilot: the state folder is ready for $ruser; run copilot-setup as $ruser for the rest (no runuser or su here)" >&2
    exit 0
  fi
fi

# The report first (it says what it moved or linked), then the path for the rest of this run.
[ "${1:-}" = attach ] || home_cmd
dir="$(home_cmd --path --quiet 2>/dev/null)"
[ -n "$dir" ] || dir="${COPILOT_HOME:-$HOME/.copilot}"
export COPILOT_HOME="$dir"

attach_now() {
  command -v agent-adapter-copilot >/dev/null 2>&1 || { echo "copilot: agent-adapter-copilot is missing; rebuild" >&2; return 0; }
  agent-adapter-copilot mcp-attach facilitator || echo "copilot: the facilitator entry was not registered (see above); task copilot:attach tries again"
}

if [ "${1:-}" = attach ]; then
  attach_now
  exit 0
fi

if ! command -v copilot >/dev/null 2>&1; then
  echo "copilot: not found on PATH; the copilot Feature gets it through its dependsOn on ghcr.io/devcontainers/features/copilot-cli:1 - rebuild the container and check the build log for that Feature" >&2
  exit 0
fi

echo "copilot: $(copilot --version 2>/dev/null | head -n 1 || echo '(version unknown)')"
if [ -n "${COPILOT_GITHUB_TOKEN:-}" ]; then echo "copilot: login from COPILOT_GITHUB_TOKEN in the environment"
elif [ -n "${GH_TOKEN:-}" ]; then echo "copilot: login from GH_TOKEN in the environment (a fine-grained token with the Copilot Requests permission)"
elif [ -n "${GITHUB_TOKEN:-}" ]; then echo "copilot: login from GITHUB_TOKEN in the environment (a fine-grained token with the Copilot Requests permission)"
else echo "copilot: no token in the environment; run copilot login once (it persists in $dir) or set COPILOT_GITHUB_TOKEN"
fi

case "$attach" in
  '') ;;
  facilitator) attach_now ;;
  *) echo "copilot: attach='$attach' is not known; nothing registered" >&2 ;;
esac
exit 0
