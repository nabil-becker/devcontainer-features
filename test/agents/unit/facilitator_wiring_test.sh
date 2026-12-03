#!/usr/bin/env bash
# Docker-free tests of the participant component's facilitator wiring (participant 1.5.0, backlog
# agents-facilitator-wiring): the prompt: and facilitator: keys (parsed, validated), and what `agents`
# gives the adapter on each call about an agent: AGENT_FACILITATOR_HANDLE, AGENT_FACILITATOR_TOKEN (read
# from FACILITATOR_HOME/tokens/<name>) and AGENT_FACILITATOR_LOOP=1 for a resident, only when `facilitator`
# is on PATH and the token file exists and the agent has not opted out with facilitator: false;
# AGENT_PROMPT_FILE (an absolute path) whenever prompt: names a file that is there; all of them empty on
# every call about no agent; nothing in the output or the call lines. A fake adapter logs its environment.
# Part of `task lint` (`task test:agents-facilitator`). AGENTS_SH points the test at another copy.
set -u

here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../../.." && pwd)"
agents_sh="${AGENTS_SH:-$root/components/participant/agents.sh}"

T="$(mktemp -d)"
trap 'rm -rf "$T"' EXIT
T="$(cd "$T" && pwd -P)"

pass=0 fail=0
check() { if [ "$2" = "$3" ]; then pass=$((pass + 1)); echo "ok   - $1"; else fail=$((fail + 1)); echo "FAIL - $1 (expected '$2', got '$3')"; fi; }
contains() { case "$2" in *"$3"*) pass=$((pass + 1)); echo "ok   - $1" ;; *) fail=$((fail + 1)); echo "FAIL - $1 (no '$3' in '$2')" ;; esac; }
lacks() { case "$2" in *"$3"*) fail=$((fail + 1)); echo "FAIL - $1 ('$3' found in '$2')" ;; *) pass=$((pass + 1)); echo "ok   - $1" ;; esac; }

bin="$T/bin"; mkdir -p "$bin" "$T/nofac"
cp "$agents_sh" "$bin/agents"; chmod +x "$bin/agents"
# the fake adapter: sessions in $FAKE_SESSIONS, and every call logs "verb|name|handle|token|loop|prompt" in $FAKE_ENV
cat > "$bin/agent-adapter-fake" <<'FAKE'
#!/usr/bin/env bash
verb="$1"; shift
case "$verb" in
  list) echo "list-turn|${AGENT_LIST_TURN-UNSET}" >> "${FAKE_LISTS:-/dev/null}"; cat "$FAKE_SESSIONS" 2>/dev/null; exit 0 ;;
  hint) exit 0 ;;
  supports) echo start-bg; exit 0 ;;
esac
name="${1:-}"
echo "$verb|$name|${AGENT_FACILITATOR_HANDLE-UNSET}|${AGENT_FACILITATOR_TOKEN-UNSET}|${AGENT_FACILITATOR_LOOP-UNSET}|${AGENT_PROMPT_FILE-UNSET}" >> "$FAKE_ENV"
case "$verb" in
  start-bg) printf '%s\tid-%s\trunning\t%s\n' "$name" "$name" "$2" >> "$FAKE_SESSIONS"; echo "id-$name" ;;
  # (participant 1.6.0) revive: the session's turn done -> busy, the same id; FAKE_NO_REVIVE: an adapter
  # without the verb (exit 3); FAKE_REVIVE_FAIL: it fails
  revive)
    [ -z "${FAKE_NO_REVIVE:-}" ] || exit 3
    [ -z "${FAKE_REVIVE_FAIL:-}" ] || exit 1
    sed -i "s/^\($name\t[^\t]*\trunning\t[^\t]*\t\)done$/\1busy/" "$FAKE_SESSIONS"
    awk -F'\t' -v n="$name" '$1 == n { print $2; exit }' "$FAKE_SESSIONS" ;;
esac
exit 0
FAKE
chmod +x "$bin/agent-adapter-fake"
printf '#!/bin/sh\nexit 0\n' > "$bin/facilitator"; chmod +x "$bin/facilitator"

repo="$T/repo"; mkdir -p "$repo/.devcontainer" "$T/home/tokens"
printf 'sekrit-support-token\n' > "$T/home/tokens/support"
printf 'sekrit-lone-token\n' > "$T/home/tokens/lone"
echo 'You are @support.' > "$repo/.devcontainer/support-prompt.txt"
export FAKE_ENV="$T/env" FAKE_SESSIONS="$T/sessions" AGENTS_STATE_DIR="$T/state" AGENTS_START_ID=start-1
export FACILITATOR_HOME="$T/home" AGENTS_CONTAINER_START=1 AGENTS_SETTLE_INTERVAL=0 AGENTS_SETTLE_TIMEOUT=0
# the agents Feature installed here (a devhost) has its own session-name template: never read it
export AGENTS_SHARE_DIR="$T/share"
unset AGENTS_FILE AGENTS_FILE_TASK_VAR AGENTS_TTY CLAUDE_CODE_CHILD_SESSION AGENT_SESSION_NAME PARTICIPANTS_FILE AGENTS_SESSION_NAME AGENTS_SESSION_NAME_TASK_VAR DCF_HOST_MACHINE
reset() { : > "$FAKE_ENV"; : > "$FAKE_SESSIONS"; rm -rf "$T/state"; }
run() { (cd "$repo" && PATH="$bin:$PATH" agents "$@" 2>&1); }
run_nofac() { (cd "$repo" && PATH="$bin:/usr/bin:/bin" agents "$@" 2>&1); }
env_of() { grep "^$1|$2|" "$FAKE_ENV" | head -n 1; }

cat > "$repo/.devcontainer/agents.yml" <<'YAML'
agents:
  - name: support
    cli: fake
    kind: resident
    prompt: .devcontainer/support-prompt.txt
  - name: lone
    cli: fake
    kind: resident
    facilitator: false
  - name: ondemand
    cli: fake
    kind: on-demand
  - name: plain
    cli: fake
    kind: resident
    prompt: .devcontainer/missing.txt
YAML
# tokens for ondemand and plain do not exist: a resident or on-demand agent not registered is not wired
printf 'sekrit-ondemand-token\n' > "$T/home/tokens/ondemand"

reset
out="$(run up --no-wait)"
check 'up: exit clean' 0 "$?"
check 'a resident with a token: handle, token, loop and the absolute prompt path' "start-bg|support|support|sekrit-support-token|1|$repo/.devcontainer/support-prompt.txt" "$(env_of start-bg support)"
check 'facilitator: false: nothing, though its token file is there' "start-bg|lone||||" "$(env_of start-bg lone)"
lacks 'the token is never printed' "$out" sekrit
check 'a resident that is not registered: not wired (a missing prompt file said, none passed)' "start-bg|plain||||" "$(env_of start-bg plain)"
contains 'a missing prompt file is said' "$out" 'its prompt file .devcontainer/missing.txt is not in'

# the calls about an agent that is running or listed carry the wiring too; a call about no agent none
reset
run up --no-wait >/dev/null
: > "$FAKE_ENV"
run logs support >/dev/null; run stop support >/dev/null
check 'stop and logs are calls about the agent: handle given, loop only for a resident' "stop|support|support|sekrit-support-token|1|$repo/.devcontainer/support-prompt.txt" "$(env_of stop support)"
check 'a list call (no agent) gets no environment from agents' "" "$(grep '^list|' "$FAKE_ENV")"

# on-demand: wired, no loop
reset
out="$(cd "$repo" && AGENTS_TTY=1 PATH="$bin:$PATH" agents start ondemand 2>&1)"
check 'an on-demand agent with a token: handle and token, no loop, no prompt' "new|ondemand|ondemand|sekrit-ondemand-token||" "$(env_of new ondemand)"

# the facilitator not installed: no wiring at all, prompt still given
reset
mv "$bin/facilitator" "$T/nofac/facilitator"
run_nofac up --no-wait >/dev/null
check 'no facilitator on PATH: handle, token and loop empty, the prompt still given' "start-bg|support||||$repo/.devcontainer/support-prompt.txt" "$(env_of start-bg support)"
mv "$T/nofac/facilitator" "$bin/facilitator"

# validation
cat > "$repo/.devcontainer/agents.yml" <<'YAML'
agents:
  - name: a
    cli: fake
    kind: resident
    facilitator: maybe
  - name: b
    cli: fake
    kind: resident
    prompt: ../outside.txt
  - name: c
    cli: fake
    kind: resident
    prompt: /etc/passwd
YAML
out="$(run check)"
contains 'facilitator must be true or false' "$out" "facilitator 'maybe' must be true or false"
contains 'prompt must stay inside the repository (..)' "$out" "prompt '../outside.txt' must be a path inside the repository"
contains 'prompt must stay inside the repository (absolute)' "$out" "prompt '/etc/passwd' must be a path inside the repository"

# a stale token (older than this container start): never given to an adapter; up holds the resident back
# and --await-facilitator leaves a watcher that starts it once the token is fresh
cat > "$repo/.devcontainer/agents.yml" <<'YAML'
agents:
  - name: support
    cli: fake
    kind: resident
YAML
reset
touch -d '2001-01-01 00:00:00' "$T/home/tokens/support"
AGENTS_CONTAINER_START="$(date +%s)"; export AGENTS_CONTAINER_START
out="$(run up --no-wait)"
contains 'stale token: the resident is held back, said' "$out" 'support: not started yet: its facilitator token is from an earlier container start'
check 'stale token: no adapter start' "" "$(grep '^start-bg' "$FAKE_ENV")"
out="$(run start support)"
contains 'stale token: start says it goes without the facilitator' "$out" 'starts without the facilitator'
reset
touch -d '2001-01-01 00:00:00' "$T/home/tokens/support"
export AGENTS_FACILITATOR_AWAIT=20 AGENTS_FACILITATOR_AWAIT_INTERVAL=1
out="$(run up --no-wait --post-start --await-facilitator)"
contains 'await: a watcher is said' "$out" 'waiting in the background'
check 'await: nothing started while the token is stale' "" "$(grep '^start-bg' "$FAKE_ENV")"
touch "$T/home/tokens/support"   # the facilitator's start makes it again
for _ in $(seq 1 15); do grep -q '^start-bg|support|support|sekrit-support-token|1|' "$FAKE_ENV" && break; sleep 1; done
check 'await: the watcher starts it wired once the token is fresh' "start-bg|support|support|sekrit-support-token|1|" "$(env_of start-bg support)"
unset AGENTS_FACILITATOR_AWAIT AGENTS_FACILITATOR_AWAIT_INTERVAL

# (participant 1.6.0, backlog resident-loop) the session's turn (the list's fifth column, asked for with
# AGENT_LIST_TURN=1): a resident whose turn is done (it no longer receives) is shown done, not running,
# and agents up / agents start revive it through the adapter's revive verb (the same id, the lease kept)
cat > "$repo/.devcontainer/agents.yml" <<'YAML'
agents:
  - name: support
    cli: fake
    kind: resident
  - name: lone
    cli: fake
    kind: resident
    facilitator: false
  - name: busy
    cli: fake
    kind: resident
  - name: helper
    cli: fake
    kind: on-demand
YAML
AGENTS_CONTAINER_START=1; export AGENTS_CONTAINER_START FAKE_LISTS="$T/lists"
touch "$T/home/tokens/support"; printf 'sekrit-busy-token\n' > "$T/home/tokens/busy"
turns() { # turns <support> <lone> <busy> <helper>: the four sessions running, with these turns
  printf 'support\tid-support\trunning\t%s\t%s\nlone\tid-lone\trunning\t%s\t%s\nbusy\tid-busy\trunning\t%s\t%s\nhelper\tid-helper\trunning\t%s\t%s\n' \
    "$repo" "$1" "$repo" "$2" "$repo" "$3" "$repo" "$4" > "$FAKE_SESSIONS"
}
reset; : > "$FAKE_LISTS"
turns "done" "done" blocked "done"
out="$(run list)"
contains 'list: a resident whose turn is done shows done' "$out" "$(printf '%-16s %-10s %-10s %-8s %-9s' support resident stateful fake "done")"
contains 'list: a resident not on the facilitator is truthful too (done)' "$out" "$(printf '%-16s %-10s %-10s %-8s %-9s' lone resident stateful fake "done")"
contains 'list: a blocked resident shows blocked' "$out" "$(printf '%-16s %-10s %-10s %-8s %-9s' busy resident stateful fake blocked)"
contains 'list: an on-demand agent is unchanged (running)' "$out" "$(printf '%-16s %-10s %-10s %-8s %-9s' helper on-demand stateful fake running)"
contains 'list: one line says how a done resident comes back' "$out" "support: its session runs, but its turn is done and nothing is pending, so it no longer receives; task agents:up revives it."
check 'list: the adapter is asked for the turn (AGENT_LIST_TURN=1)' "list-turn|1" "$(head -n 1 "$FAKE_LISTS")"
contains 'list --json: the state done' "$(run list --json)" '"name":"support","kind":"resident","cli":"fake","folder":".","state":"done","id":"id-support"'
out="$(run up --no-wait)"; rc=$?
check 'up: exit 0' 0 "$rc"
check 'up: the done resident on the facilitator revived, with its wiring (and nothing else started)' "revive|support|support|sekrit-support-token|1|" "$(grep -v '^list' "$FAKE_ENV" | tr '\n' ';' | sed 's/;$//')"
contains 'up: says it was revived' "$out" 'support: its receive loop had ended (session id-support done: its turn over, nothing pending); revived it with its conversation'
contains 'up: a blocked resident is left running (a receive may be in flight)' "$out" 'busy: running (id-busy)'
contains 'up: a done resident not on the facilitator is left (no loop to restart)' "$out" 'lone: running (id-lone)'
contains 'list after up: the revived resident is running' "$(run list)" "$(printf '%-16s %-10s %-10s %-8s %-9s' support resident stateful fake running)"
contains 'up: the lease stays with the same session' "$(run leases)" 'session:id-support'
: > "$FAKE_ENV"; run up --no-wait >/dev/null
check 'up again: nothing revived twice' "" "$(grep '^revive' "$FAKE_ENV")"
reset; turns "done" busy busy busy
out="$(AGENTS_TTY=0 run start support)"
check 'start (no terminal): revives the done resident' "revive|support|support|sekrit-support-token|1|" "$(grep '^revive' "$FAKE_ENV")"
contains 'start (no terminal): then says it runs' "$out" 'support: running; attach from a terminal'
reset; turns "done" busy busy busy
out="$(FAKE_NO_REVIVE=1 run up --no-wait)"; rc=$?
check 'an adapter without revive: up still exit 0' 0 "$rc"
contains 'an adapter without revive: one line with the way out' "$out" "support: running (id-support), but its turn is done and nothing is pending, so it no longer receives; fake's adapter cannot revive it: task agents:stop -- support, then task agents:up."
lacks 'an adapter without revive: no running line on top' "$out" 'support: running (id-support)
'
reset; turns "done" busy busy busy
out="$(FAKE_REVIVE_FAIL=1 run up --no-wait)"; rc=$?
check 'a failed revive: up exit 1' 1 "$rc"
contains 'a failed revive: said' "$out" 'support: its receive loop had ended (session id-support done), and reviving it failed.'
reset; printf 'support\tid-support\trunning\t%s\nlone\tid-lone\trunning\t%s\n' "$repo" "$repo" > "$FAKE_SESSIONS"
out="$(run list)"
contains 'an adapter with four columns (no turn): running, as before' "$out" "$(printf '%-16s %-10s %-10s %-8s %-9s' support resident stateful fake running)"
run up --no-wait >/dev/null
check 'an adapter with four columns: nothing revived' "" "$(grep '^revive' "$FAKE_ENV")"
unset FAKE_LISTS

echo
echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
