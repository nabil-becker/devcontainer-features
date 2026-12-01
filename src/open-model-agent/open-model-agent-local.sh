#!/usr/bin/env bash
# open-model-agent-local: runs the local model runtime (Ollama) as the current user, never as part of
# the image build.
#
#   open-model-agent-local [start] [--quiet]   start `ollama serve` if nothing answers, and pull the
#                                              configured model in the background when pullOnStart
#                                              is on. Idempotent; the postStartCommand, the
#                                              interactive-shell fallback and `task ...:serve`.
#   open-model-agent-local pull [model]        pull a model in the foreground (default: the
#                                              configured one), starting the server first.
#
# Never fatal on start: a problem is reported and the rest of container start goes on. Settings
# written by install.sh: /usr/local/share/open-model-agent/settings.env (LOCAL_RUNTIME,
# PULL_ON_START). The server's address is OLLAMA_HOST (default 127.0.0.1:11434) and its model store
# OLLAMA_MODELS; both come from the Feature's containerEnv and a repo's own values win.
set -u

settings=/usr/local/share/open-model-agent/settings.env
conf="${OPENCODE_CONFIG:-/usr/local/share/open-model-agent/opencode.json}"
LOCAL_RUNTIME=false
PULL_ON_START=false
# shellcheck disable=SC1090
[ -r "$settings" ] && . "$settings"
# Tests (and a one-off) can switch the automatic pull off without touching the image.
case "${OPEN_MODEL_AGENT_PULL:-}" in 0 | false) PULL_ON_START=false ;; 1 | true) PULL_ON_START=true ;; esac

cmd=start
quiet=false
model=""
for a in "$@"; do
  case "$a" in
    start | pull) cmd="$a" ;;
    --quiet) quiet=true ;;
    *) model="$a" ;;
  esac
done
say() { [ "$quiet" = true ] || echo "open-model-agent: $*"; }

if [ "$LOCAL_RUNTIME" != true ]; then
  say "the local runtime is off (localRuntime: false); nothing to start"
  [ "$cmd" = pull ] && exit 1
  exit 0
fi
command -v ollama >/dev/null 2>&1 || { say "ollama is not installed"; [ "$cmd" = pull ] && exit 1; exit 0; }

host="${OLLAMA_HOST:-127.0.0.1:11434}"
url="http://${host#http://}"
state="${XDG_STATE_HOME:-$HOME/.local/state}/open-model-agent"
log="$state/ollama.log"
pull_log="$state/pull.log"

answers() { curl -fsS -m 2 -o /dev/null "$url/api/version" 2>/dev/null; } # dcf-curl: allow a loopback liveness probe, not a download

default_model() {
  local m=""
  if [ -r "$conf" ] && command -v jq >/dev/null 2>&1; then m="$(jq -r '.model // empty' "$conf")"; fi
  echo "${m#open-model/}"
}

# Only a model served from this container is worth pulling here.
endpoint_is_local() {
  local e=""
  if [ -r "$conf" ] && command -v jq >/dev/null 2>&1; then e="$(jq -r '.provider["open-model"].options.baseURL // empty' "$conf")"; fi
  [[ "$e" =~ ^https?://(localhost|127\.0\.0\.1|\[::1\])([:/]|$) ]]
}

start_server() {
  answers && return 0
  mkdir -p "$state" 2>/dev/null || { say "cannot create $state"; return 1; }
  if [ -n "${OLLAMA_MODELS:-}" ] && command -v dcf-persist >/dev/null 2>&1; then
    if [ "$quiet" = true ]; then dcf-persist --label open-model-agent "$OLLAMA_MODELS" >/dev/null 2>&1; else dcf-persist --label open-model-agent "$OLLAMA_MODELS"; fi
  fi
  (
    # One starter at a time; the lock is not inherited by the server.
    flock -n 9 || exit 0
    answers && exit 0
    nohup setsid ollama serve >>"$log" 2>&1 9>&- </dev/null &
    for _ in $(seq 1 30); do answers && exit 0; sleep 1; done
    exit 1
  ) 9>"$state/start.lock"
  if answers; then
    say "ollama serving on $host (log: $log; models: ${OLLAMA_MODELS:-the default store})"
    return 0
  fi
  say "ollama did not answer on $host within 30 s; see $log"
  return 1
}

has_model() { ollama list 2>/dev/null | awk 'NR>1 {print $1}' | grep -qxF -e "$1" -e "$1:latest"; }

case "$cmd" in
  start)
    start_server || exit 0
    m="$(default_model)"
    if [ -z "$m" ] || ! endpoint_is_local; then exit 0; fi
    if has_model "$m"; then exit 0; fi
    if [ "$PULL_ON_START" = true ]; then
      mkdir -p "$state" 2>/dev/null
      (
        flock -n 8 || exit 0
        has_model "$m" && exit 0
        ollama pull "$m" >>"$pull_log" 2>&1 8>&-
      ) 8>"$state/pull.lock" >/dev/null 2>&1 </dev/null &
      say "pulling $m in the background (log: $pull_log); until it finishes the agent has no model. Progress: tail -f $pull_log"
    else
      say "model $m is not pulled yet: run task open-model-agent:pull (or open-model-agent-local pull)"
    fi
    ;;
  pull)
    m="${model:-$(default_model)}"
    [ -n "$m" ] || { say "no model given and none configured"; exit 1; }
    start_server || exit 1
    exec ollama pull "$m"
    ;;
esac
exit 0
