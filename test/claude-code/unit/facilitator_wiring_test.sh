#!/usr/bin/env bash
# Docker-free tests of agent-adapter-claude's facilitator wiring and prompt (claude-code 1.15.1,
# participant 1.5.0): given AGENT_FACILITATOR_HANDLE and AGENT_FACILITATOR_TOKEN the adapter makes the
# shared MCP entry once (`claude mcp add --scope user facilitator -- facilitator mcp`, never with a handle
# or token in it, left alone when `claude mcp get facilitator` finds it), starts claude with
# FACILITATOR_HANDLE and FACILITATOR_TOKEN in its environment and not as an argument, adds the first
# message for a resident (AGENT_FACILITATOR_LOOP=1) after the args, adds --append-system-prompt-file for
# AGENT_PROMPT_FILE once, and without the variables does none of it. A fake `claude`. Part of `task lint`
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
ad() { (cd "$T" && PATH="$bin:$PATH" agent-adapter-claude "$@" 2>&1); }
bg_call() { grep '^--bg' "$FAKE_CALLS" | head -n 1; }

reset
out="$(AGENT_FACILITATOR_HANDLE=support AGENT_FACILITATOR_TOKEN=tok-123 AGENT_FACILITATOR_LOOP=1 AGENT_PROMPT_FILE="$T/prompt.txt" ad start-bg support "$repo" -- --model haiku)"
check 'start-bg: the entry made once, user scope, no handle or token in it' "mcp add --scope user facilitator -- facilitator mcp" "$(grep '^mcp add' "$FAKE_CALLS")"
check 'start-bg: args, the prompt file, then the first message last' "--bg --name support --model haiku --append-system-prompt-file $T/prompt.txt go: call the facilitator receive tool now and keep to your loop." "$(bg_call)"
check 'start-bg: handle and token in the claude process environment' "ENV support tok-123" "$(grep '^ENV' "$FAKE_ENV" | head -n 1)"
lacks 'start-bg: the token is not an argument nor in the output' "$(cat "$FAKE_CALLS")$out" tok-123
contains 'start-bg: says it made the entry' "$out" 'made the shared facilitator MCP entry'

# a second start (entry there): not made again
: > "$FAKE_CALLS"; : > "$FAKE_TABLE"
AGENT_FACILITATOR_HANDLE=support AGENT_FACILITATOR_TOKEN=tok-123 AGENT_FACILITATOR_LOOP=1 ad start-bg support "$repo" -- >/dev/null
check 'an entry that is there is left alone' "" "$(grep '^mcp add' "$FAKE_CALLS")"

# no loop: no first message; prompt already in the args: not twice
reset
AGENT_FACILITATOR_HANDLE=support AGENT_FACILITATOR_TOKEN=tok-123 AGENT_PROMPT_FILE="$T/prompt.txt" ad start-bg support "$repo" -- --append-system-prompt-file /x/own.txt >/dev/null
check 'no loop: no first message; a prompt file in the args is not added twice' "--bg --name support --append-system-prompt-file /x/own.txt" "$(bg_call)"

# a failing entry does not stop the start
reset
out="$(FAKE_MCP_FAIL=1 AGENT_FACILITATOR_HANDLE=support AGENT_FACILITATOR_TOKEN=tok-123 ad start-bg support "$repo" --)"
check 'mcp add failing: the agent still starts' 1 "$(grep -c '^--bg' "$FAKE_CALLS")"
contains 'mcp add failing: said' "$out" 'could not make the facilitator MCP entry'

# a starting prompt already in the args: no first message of ours (and one after a variadic flag is not a prompt)
GO="go: call the facilitator receive tool now and keep to your loop."
for case in 'positional after a value flag|--model haiku do-it-now|1' 'after --|--model haiku -- do-it-now|1' 'after --flag=value|--model=haiku do-it-now|1' 'a prompt then a flag|--model haiku do-it-now --remote-control|1' 'a value flag only|--permission-mode dontAsk|0' 'a variadic flag with its values|--allowedTools Read,Grep Glob|0' 'a variadic flag after a flag|--model haiku --allowedTools Read|0'; do
  label="${case%%|*}"; rest="${case#*|}"; args="${rest%|*}"; has="${rest##*|}"
  reset
  # shellcheck disable=SC2086
  AGENT_FACILITATOR_HANDLE=support AGENT_FACILITATOR_TOKEN=tok-123 AGENT_FACILITATOR_LOOP=1 ad start-bg support "$repo" -- $args >/dev/null
  if [ "$has" = 1 ]; then lacks "args with a prompt ($label): no first message" "$(bg_call)" "go: call"
  else contains "args without a prompt ($label): the first message" "$(bg_call)" "$GO"; fi
done

# without the variables: nothing
reset
ad start-bg support "$repo" -- --model haiku >/dev/null
check 'no wiring: no mcp call' 0 "$(grep -c '^mcp' "$FAKE_CALLS")"
check 'no wiring: the plain start' "--bg --name support --model haiku" "$(bg_call)"
check 'no wiring: no variables in claude' "ENV UNSET UNSET" "$(grep '^ENV' "$FAKE_ENV" | head -n 1)"

# the prompt alone (no facilitator)
reset
AGENT_PROMPT_FILE="$T/prompt.txt" ad start-bg support "$repo" -- >/dev/null
check 'the prompt alone: added, no mcp call, no first message' "--bg --name support --append-system-prompt-file $T/prompt.txt" "$(bg_call)"
check 'the prompt alone: no mcp call' 0 "$(grep -c '^mcp' "$FAKE_CALLS")"

# a wake stays bare, but gets the environment (and the entry)
reset
printf 'b0000009\tsess-9-0000-0000-0000-000000000000\tsupport\t%s\tbackground\t0\tdone\t2001\n' "$repo" > "$FAKE_TABLE"
AGENT_FACILITATOR_HANDLE=support AGENT_FACILITATOR_TOKEN=tok-123 AGENT_FACILITATOR_LOOP=1 AGENT_PROMPT_FILE="$T/prompt.txt" ad wake support "$repo" -- >/dev/null
check 'wake: claude --bg --resume <id> and nothing after it' "--bg --resume sess-9-0000-0000-0000-000000000000" "$(bg_call)"
check 'wake: handle and token in the environment' "ENV support tok-123" "$(grep '^ENV' "$FAKE_ENV" | head -n 1)"

echo
echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
