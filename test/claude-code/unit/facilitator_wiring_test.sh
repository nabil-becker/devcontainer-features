#!/usr/bin/env bash
# Docker-free tests of agent-adapter-claude's facilitator wiring and prompt (claude-code 1.15.1, 1.15.2;
# participant 1.5.0): given AGENT_FACILITATOR_HANDLE and AGENT_FACILITATOR_TOKEN the adapter writes the
# agent's own MCP config (<state>/facilitator-mcp/<handle>.json, owner-only: one server named facilitator
# whose command sets the handle and reads the token from $FACILITATOR_HOME/tokens/<handle> when it starts;
# no token in it) and passes it with --mcp-config to every start, wake comparison and resume, so a
# `claude --bg` session (spawned by Claude Code's background service, which never sees the adapter's
# environment) gets its identity; no token in claude's environment, on any command line or in the output;
# no shared `claude mcp add`; the first message for a resident (AGENT_FACILITATOR_LOOP=1) right after
# --name, before every flag that takes several values; --append-system-prompt-file for AGENT_PROMPT_FILE
# once; and without the variables none of it. A fake `claude` and a fake `facilitator`. Part of `task lint`
# (`task test:claude-unit`). ADAPTER_SH points the test at another copy.
set -u

here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../../.." && pwd)"
adapter_sh="${ADAPTER_SH:-$root/src/claude-code/agent-adapter-claude.sh}"

T="$(mktemp -d)"
trap 'rm -rf "$T"' EXIT
T="$(cd "$T" && pwd -P)"

pass=0 fail=0
check() { if [ "$2" = "$3" ]; then pass=$((pass + 1)); echo "ok   - $1"; else fail=$((fail + 1)); echo "FAIL - $1 (expected '$2', got '$3')"; fi; }
contains() { case "$2" in *"$3"*) pass=$((pass + 1)); echo "ok   - $1" ;; *) fail=$((fail + 1)); echo "FAIL - $1 (no '$3' in '$2')" ;; esac; }
lacks() { case "$2" in *"$3"*) fail=$((fail + 1)); echo "FAIL - $1 ('$3' found in '$2')" ;; *) pass=$((pass + 1)); echo "ok   - $1" ;; esac; }

bin="$T/bin"; mkdir -p "$bin" "$T/repo"
cp "$adapter_sh" "$bin/agent-adapter-claude"; chmod +x "$bin/agent-adapter-claude"
# the fake claude: `agents --json` lists the sessions of $FAKE_TABLE (empty: none); `mcp get` says
# "No MCP server named" until `mcp add` made $FAKE_MCP; every call is logged as "args" in $FAKE_CALLS and
# the facilitator variables of a --bg start as "ENV handle token" in $FAKE_ENV.
cat > "$bin/claude" <<'FAKE'
#!/usr/bin/env bash
case "$1" in
  agents) printf '['; first=1
    while IFS=$'\t' read -r id sid name cwd kind pid state started; do
      [ -n "$sid" ] || continue; [ -z "$first" ] && printf ','; first=''
      printf '{"id":"%s","cwd":"%s","kind":"%s","startedAt":%s,"sessionId":"%s","name":"%s","pid":%s}' "$id" "$cwd" "$kind" "$started" "$sid" "$name" "$pid"
    done < "$FAKE_TABLE"; printf ']\n'; exit 0 ;;
  mcp)
    echo "$*" >> "$FAKE_CALLS"
    case "$2" in
      get) if [ -e "$FAKE_MCP" ]; then echo "facilitator:"; exit 0; fi; echo 'No MCP server named "facilitator". Configured servers: none'; exit 1 ;;
      add) [ -z "${FAKE_MCP_FAIL:-}" ] || exit 1; : > "$FAKE_MCP"; echo "Added"; exit 0 ;;
    esac ;;
esac
echo "$*" >> "$FAKE_CALLS"
echo "ENV ${FACILITATOR_HANDLE-UNSET} ${FACILITATOR_TOKEN-UNSET}" >> "$FAKE_ENV"
if [ "$1" = --bg ] && [ "$2" = --name ]; then
  printf 'b0000001\tsess-1-0000-0000-0000-000000000000\t%s\t%s\tbackground\t101\trunning\t2001\n' "$3" "$(pwd -P)" >> "$FAKE_TABLE"
  echo "started"
fi
exit 0
FAKE
chmod +x "$bin/claude"
export FAKE_TABLE="$T/table" FAKE_CALLS="$T/calls" FAKE_ENV="$T/env" FAKE_MCP="$T/mcp-made"
export CLAUDE_CONFIG_DIR="$T/cfg" AGENT_ADAPTER_CLAUDE_STATE="$T/cfg/state" AGENT_ADAPTER_WAIT=1 AGENT_ADAPTER_SETTLE=0
export AGENT_ADAPTER_CLAUDE_REMOTE_CONTROL_FILE="$T/none"
unset AGENT_MODEL AGENT_SESSION_NAME AGENT_FACILITATOR_HANDLE AGENT_FACILITATOR_TOKEN AGENT_FACILITATOR_LOOP AGENT_PROMPT_FILE FACILITATOR_HANDLE FACILITATOR_TOKEN
repo="$T/repo"; echo 'You are @support.' > "$T/prompt.txt"
reset() { : > "$FAKE_TABLE"; : > "$FAKE_CALLS"; : > "$FAKE_ENV"; rm -f "$FAKE_MCP"; unset FAKE_MCP_FAIL; }
# the facilitator's home with the agent's token file, a fake facilitator that prints who `mcp` runs as,
# and the agent's MCP config path; server_cmd is the command the config gives sh -c (JSON-unescaped)
export FHOME="$T/fac"; export FACILITATOR_HOME="$FHOME"; mkdir -p "$FHOME/tokens"; echo tok-123 > "$FHOME/tokens/support"
cat > "$bin/facilitator" <<'FAKE'
#!/bin/sh
[ "$1" = mcp ] && echo "MCP ${FACILITATOR_HANDLE-UNSET} ${FACILITATOR_TOKEN-UNSET}${FACILITATOR_RECEIVE_WAIT_SECONDS:+ wait $FACILITATOR_RECEIVE_WAIT_SECONDS}"
FAKE
chmod +x "$bin/facilitator"
CFG="$AGENT_ADAPTER_CLAUDE_STATE/facilitator-mcp/support.json" SET="$AGENT_ADAPTER_CLAUDE_STATE/resident-settings.json"
server_cmd() { sed -e 's/.*"args":\["-c","//' -e 's/"\]}}}$//' -e 's/\\"/"/g' "$CFG"; }
ad() { (cd "$T" && PATH="$bin:$PATH" agent-adapter-claude "$@" 2>&1); }
bg_call() { grep '^--bg' "$FAKE_CALLS" | head -n 1; }

reset
GO="go: call the facilitator receive tool now and keep to your loop: call it again after every answer and after every empty or backgrounded result. The loop never ends by itself, and you never ask whether to go on: only agents stop ends it."
out="$(AGENT_FACILITATOR_HANDLE=support AGENT_FACILITATOR_TOKEN=tok-123 AGENT_FACILITATOR_LOOP=1 AGENT_PROMPT_FILE="$T/prompt.txt" ad start-bg support "$repo" -- --model haiku)"
check 'start-bg: the first message right after --name, then the args, the MCP config, the resident'"'"'s settings, the prompt file' "--bg --name support $GO --model haiku --mcp-config $CFG --settings $SET --append-system-prompt-file $T/prompt.txt" "$(bg_call)"
check 'start-bg: no shared claude mcp add any more' 0 "$(grep -c '^mcp' "$FAKE_CALLS")"
check 'start-bg: no handle or token in the claude process environment' "ENV UNSET UNSET" "$(grep '^ENV' "$FAKE_ENV" | head -n 1)"
lacks 'start-bg: the token is not an argument nor in the output' "$(cat "$FAKE_CALLS")$out" tok-123
check 'the MCP config: owner-only' 600 "$(stat -c %a "$CFG")"
lacks 'the MCP config: no token value in it' "$(cat "$CFG")" tok-123
contains 'the MCP config: one server named facilitator' "$(cat "$CFG")" '{"mcpServers":{"facilitator":{"type":"stdio","command":"sh","args":["-c",'
contains 'the MCP config: reads the token file when the server starts' "$(cat "$CFG")" "\$(cat $FHOME/tokens/support)"
if command -v python3 >/dev/null 2>&1; then
  check 'the MCP config: valid JSON' ok "$(python3 -c 'import json,sys; json.load(open(sys.argv[1])); print("ok")' "$CFG" 2>&1)"
fi
# run the server's command as Claude Code would (sh -c <it>), with no facilitator variables around it
run_server() { env -u FACILITATOR_HANDLE -u FACILITATOR_TOKEN PATH="/usr/bin:/bin" sh -c "$(server_cmd)"; }
check 'the server: started with the handle and the token read from its file; a resident waits 1800 s per receive (1.15.4)' "MCP support tok-123 wait 1800" "$(run_server)"
echo tok-456 > "$FHOME/tokens/support"
check 'the server: a token made again is read at the next server start, the file unchanged' "MCP support tok-456 wait 1800" "$(run_server)"
mv "$FHOME/tokens/support" "$T/away"
check 'the server: no token file, it refuses (exit 1) and never starts facilitator mcp' "1:" "$(run_server >"$T/srv" 2>/dev/null; echo "$?:$(cat "$T/srv")")"
mv "$T/away" "$FHOME/tokens/support"

# a second start with the same handle: the same file and path (what Claude Code saved still matches)
: > "$FAKE_CALLS"; : > "$FAKE_TABLE"; m1="$(stat -c %Y "$CFG")"; sleep 1
AGENT_FACILITATOR_HANDLE=support AGENT_FACILITATOR_TOKEN=tok-123 AGENT_FACILITATOR_LOOP=1 ad start-bg support "$repo" -- >/dev/null
check 'a second start: the config is not written again' "$m1" "$(stat -c %Y "$CFG")"
check 'a second start: the same --mcp-config and --settings' "--bg --name support $GO --mcp-config $CFG --settings $SET" "$(bg_call)"

# (1.15.4, resident-loop) the resident's Stop hook and its receive wait
check 'the resident settings: owner-only' 600 "$(stat -c %a "$SET")"
contains 'the resident settings: a Stop hook running this adapter'"'"'s resident-stop by its absolute path' "$(cat "$SET")" "{\"hooks\":{\"Stop\":[{\"hooks\":[{\"type\":\"command\",\"command\":\"$bin/agent-adapter-claude resident-stop\""
if command -v python3 >/dev/null 2>&1; then
  check 'the resident settings: valid JSON' ok "$(python3 -c 'import json,sys; json.load(open(sys.argv[1])); print("ok")' "$SET" 2>&1)"
fi
for w in '600|600' '3600|3600' '0|1800' '9999|1800' 'x|1800' '00600|600'; do
  reset
  AGENT_ADAPTER_RESIDENT_WAIT="${w%|*}" AGENT_FACILITATOR_HANDLE=support AGENT_FACILITATOR_TOKEN=tok-123 AGENT_FACILITATOR_LOOP=1 ad start-bg support "$repo" -- >/dev/null
  check "the resident's receive wait: AGENT_ADAPTER_RESIDENT_WAIT=${w%|*} gives ${w#*|}" "MCP support tok-456 wait ${w#*|}" "$(run_server)"
done
reset
AGENT_FACILITATOR_HANDLE=support AGENT_FACILITATOR_TOKEN=tok-123 ad start-bg support "$repo" -- >/dev/null
check 'no loop (not a resident): the facilitator'"'"'s own receive wait' "MCP support tok-456" "$(run_server)"
lacks 'no loop: no --settings' "$(bg_call)" '--settings'
reset
out="$(AGENT_FACILITATOR_HANDLE=support AGENT_FACILITATOR_TOKEN=tok-123 AGENT_FACILITATOR_LOOP=1 ad start-bg support "$repo" -- --settings /x/own.json)"
check 'own --settings in the args: kept alone, the Stop hook not added' "--bg --name support $GO --settings /x/own.json --mcp-config $CFG" "$(bg_call)"
contains 'own --settings in the args: said, with the hook to add' "$out" "agent-adapter-claude resident-stop"
reset
AGENT_FACILITATOR_HANDLE=support AGENT_FACILITATOR_TOKEN=tok-123 AGENT_FACILITATOR_LOOP=1 ad start-bg support "$repo" -- --model haiku -- do-it-now >/dev/null
check 'a -- in the args: --settings before it too' "--bg --name support --model haiku --mcp-config $CFG --settings $SET -- do-it-now" "$(bg_call)"

# the Stop hook (resident-stop): a transcript as Claude Code 2.1.330 writes it (one JSON object a line)
TX="$T/tx.jsonl"
u_prompt() { printf '{"type":"user","message":{"role":"user","content":"%s"}}\n' "$1"; }
u_bg() { printf '{"type":"user","message":{"role":"user","content":[{"type":"tool_result","content":[{"type":"text","text":"MCP tool \\"facilitator/receive\\" is still running after 120s. It was moved to the background as task %s and keeps running"}]}]}}\n' "$1"; }
u_note() { printf '{"type":"user","message":{"role":"user","content":"<task-notification>\\n<task-id>%s</task-id>\\n<status>completed</status>\\n<result>{\\"message\\":null}</result>\\n</task-notification>"}}\n' "$1"; }
blob_bg() { printf '{"type":"api-request-blob","content":[{"type":"tool_result","content":"MCP tool \\"facilitator/receive\\" ... moved to the background as task %s"}]}\n' "$1"; }
hook() { printf '{"session_id":"s","transcript_path":"%s","hook_event_name":"Stop","stop_hook_active":%s}' "$TX" "${1:-false}" | PATH="$bin:$PATH" agent-adapter-claude resident-stop; echo "rc=$?"; }
BLOCK='{"decision":"block","reason":"You are a resident agent on the facilitator mesh'
{ u_prompt go; u_bg k1; } > "$TX"
check 'hook: a receive moved to the background and not done: the turn may end (nothing printed)' "rc=0" "$(hook)"
{ u_prompt go; u_bg k1; u_note k1; } > "$TX"
contains 'hook: that receive came back (its notification) and none was called again: blocked with the loop rule' "$(hook)" "$BLOCK"
contains 'hook: the block is one JSON line, exit 0' "$(hook | tail -n 1)" "rc=0"
{ u_prompt go; u_bg k1; u_note k1; u_bg k2; } > "$TX"
check 'hook: receive called again after the notification: the turn may end' "rc=0" "$(hook)"
{ u_prompt go; u_bg k1; u_note k1; blob_bg k3; } > "$TX"
contains 'hook: the api-request lines (a copy of the text) never count' "$(hook)" "$BLOCK"
{ u_prompt go; u_bg k1; u_prompt "hello again"; } > "$TX"
contains 'hook: a person'"'"'s prompt after it (a woken session; a task does not outlive its process): blocked' "$(hook)" "$BLOCK"
{ u_prompt go; } > "$TX"
contains 'hook: no receive at all in the turn: blocked' "$(hook)" "$BLOCK"
check 'hook: a stop that follows the hook'"'"'s own block (stop_hook_active): never blocked again' "rc=0" "$(hook true)"
rm -f "$TX"
check 'hook: no transcript: the turn may end' "rc=0" "$(hook)"
check 'hook: no input at all: the turn may end' "rc=0" "$(printf '' | PATH="$bin:$PATH" agent-adapter-claude resident-stop; echo "rc=$?")"

# no loop: no first message; prompt already in the args: not twice
reset
AGENT_FACILITATOR_HANDLE=support AGENT_FACILITATOR_TOKEN=tok-123 AGENT_PROMPT_FILE="$T/prompt.txt" ad start-bg support "$repo" -- --append-system-prompt-file /x/own.txt >/dev/null
check 'no loop: no first message; a prompt file in the args is not added twice' "--bg --name support --append-system-prompt-file /x/own.txt --mcp-config $CFG" "$(bg_call)"

# a bare -- in the args: the config goes before it (after it every word is a prompt)
reset
AGENT_FACILITATOR_HANDLE=support AGENT_FACILITATOR_TOKEN=tok-123 ad start-bg support "$repo" -- --model haiku -- do-it-now >/dev/null
check 'a -- in the args: --mcp-config before it' "--bg --name support --model haiku --mcp-config $CFG -- do-it-now" "$(bg_call)"

# no token file: a note, no config, the agent still starts
reset; mv "$FHOME/tokens/support" "$T/away"
out="$(AGENT_FACILITATOR_HANDLE=support AGENT_FACILITATOR_TOKEN=tok-123 ad start-bg support "$repo" --)"
check 'no token file: the agent still starts, without --mcp-config' "--bg --name support" "$(bg_call)"
contains 'no token file: said' "$out" 'no token file'
mv "$T/away" "$FHOME/tokens/support"

# a handle the config does not take: said, started without it
reset
out="$(AGENT_FACILITATOR_HANDLE='su pport' AGENT_FACILITATOR_TOKEN=tok-123 ad start-bg support "$repo" --)"
check 'a handle with a space: started without --mcp-config' "--bg --name support" "$(bg_call)"
contains 'a handle with a space: said' "$out" 'characters the MCP config does not take'

# a starting prompt already in the args: no first message of ours (and one after a variadic flag is not a prompt)
GO="go: call the facilitator receive tool now and keep to your loop: call it again after every answer and after every empty or backgrounded result. The loop never ends by itself, and you never ask whether to go on: only agents stop ends it."
for case in 'positional after a value flag|--model haiku do-it-now|1' 'after --|--model haiku -- do-it-now|1' 'after --flag=value|--model=haiku do-it-now|1' 'a prompt then a flag|--model haiku do-it-now --remote-control|1' 'a value flag only|--permission-mode dontAsk|0' 'a variadic flag with its values|--allowedTools Read,Grep Glob|0' 'a variadic flag after a flag|--model haiku --allowedTools Read|0'; do
  label="${case%%|*}"; rest="${case#*|}"; args="${rest%|*}"; has="${rest##*|}"
  reset
  # shellcheck disable=SC2086
  AGENT_FACILITATOR_HANDLE=support AGENT_FACILITATOR_TOKEN=tok-123 AGENT_FACILITATOR_LOOP=1 ad start-bg support "$repo" -- $args >/dev/null
  if [ "$has" = 1 ]; then lacks "args with a prompt ($label): no first message" "$(bg_call)" "go: call"
  else contains "args without a prompt ($label): the first message" "$(bg_call)" "$GO"; fi
done

# without the variables: nothing
reset; rm -rf "$AGENT_ADAPTER_CLAUDE_STATE/facilitator-mcp"
ad start-bg support "$repo" -- --model haiku >/dev/null
check 'no wiring: no mcp call' 0 "$(grep -c '^mcp' "$FAKE_CALLS")"
check 'no wiring: the plain start' "--bg --name support --model haiku" "$(bg_call)"
check 'no wiring: no variables in claude' "ENV UNSET UNSET" "$(grep '^ENV' "$FAKE_ENV" | head -n 1)"
check 'no wiring: no config written' 0 "$(find "$AGENT_ADAPTER_CLAUDE_STATE" -name '*.json' -path '*facilitator-mcp*' 2>/dev/null | wc -l)"

# the prompt alone (no facilitator)
reset
AGENT_PROMPT_FILE="$T/prompt.txt" ad start-bg support "$repo" -- >/dev/null
check 'the prompt alone: added, no mcp call, no first message' "--bg --name support --append-system-prompt-file $T/prompt.txt" "$(bg_call)"
check 'the prompt alone: no mcp call' 0 "$(grep -c '^mcp' "$FAKE_CALLS")"

# a wake stays bare: what Claude Code saved (with --mcp-config) is what the woken session gets
reset
printf 'b0000009\tsess-9-0000-0000-0000-000000000000\tsupport\t%s\tbackground\t0\tdone\t2001\n' "$repo" > "$FAKE_TABLE"
mkdir -p "$CLAUDE_CONFIG_DIR/jobs/b0000009" "$CLAUDE_CONFIG_DIR/projects/p"
: > "$CLAUDE_CONFIG_DIR/projects/p/sess-9-0000-0000-0000-000000000000.jsonl"; echo '{}' >> "$CLAUDE_CONFIG_DIR/projects/p/sess-9-0000-0000-0000-000000000000.jsonl"
printf '{"respawnFlags":["--name","support","--mcp-config","%s"]}\n' "$CFG" > "$CLAUDE_CONFIG_DIR/jobs/b0000009/state.json"
out="$(AGENT_FACILITATOR_HANDLE=support AGENT_FACILITATOR_TOKEN=tok-123 AGENT_FACILITATOR_LOOP=1 AGENT_PROMPT_FILE="$T/prompt.txt" ad wake support "$repo" --)"
check 'wake: claude --bg --resume <id> and nothing after it' "--bg --resume sess-9-0000-0000-0000-000000000000" "$(bg_call)"
check 'wake: no handle or token in the environment' "ENV UNSET UNSET" "$(grep '^ENV' "$FAKE_ENV" | head -n 1)"
lacks 'wake: saved with the config, no note about it' "$out" 'no facilitator identity'
# a session started before 1.15.2 (no --mcp-config saved): woken as it is, and said
reset
printf 'b0000009\tsess-9-0000-0000-0000-000000000000\tsupport\t%s\tbackground\t0\tdone\t2001\n' "$repo" > "$FAKE_TABLE"
printf '{"respawnFlags":["--name","support"]}\n' > "$CLAUDE_CONFIG_DIR/jobs/b0000009/state.json"
out="$(AGENT_FACILITATOR_HANDLE=support AGENT_FACILITATOR_TOKEN=tok-123 ad wake support "$repo" --)"
check 'wake of an older session: still bare' "--bg --resume sess-9-0000-0000-0000-000000000000" "$(bg_call)"
contains 'wake of an older session: says it has no facilitator identity and how to give it one' "$out" "agents reset support --purge"

# a foreground new gets the config too
reset
AGENT_FACILITATOR_HANDLE=support AGENT_FACILITATOR_TOKEN=tok-123 ad new support "$repo" -- --model haiku >/dev/null
contains 'new: --mcp-config on the foreground start' "$(head -n 1 "$FAKE_CALLS")" "--model haiku --mcp-config $CFG"
check 'new: no handle or token in the environment' "ENV UNSET UNSET" "$(grep '^ENV' "$FAKE_ENV" | head -n 1)"

echo
echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
