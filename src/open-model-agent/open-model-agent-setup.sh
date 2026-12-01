#!/usr/bin/env bash
# open-model-agent-setup: post-create hook and `task open-model-agent:check`. Runs as the remote user.
# Reports what the agent will use: config file, endpoint, model, whether the key variable is set (never
# its value) and whether the endpoint answers. Changes nothing and is never fatal.
# The Feature's volume and the links into it (also done at every start).
command -v open-model-agent-local >/dev/null 2>&1 && open-model-agent-local persist
conf="${OPENCODE_CONFIG:-/usr/local/share/open-model-agent/opencode.json}"

if [ ! -r "$conf" ]; then
  echo "open-model-agent: no config at $conf (is OPENCODE_CONFIG overridden?)"
  exit 0
fi
if ! command -v jq >/dev/null 2>&1; then
  echo "open-model-agent: config $conf (jq missing, not inspected)"
  exit 0
fi

endpoint="$(jq -r '.provider["open-model"].options.baseURL // empty' "$conf")"
model="$(jq -r '.model // empty' "$conf")"
keyref="$(jq -r '.provider["open-model"].options.apiKey // empty' "$conf")"
keyenv="${keyref#\{env:}"
keyenv="${keyenv%\}}"

if [ -z "$keyenv" ]; then
  key="no key variable configured"
elif [ -n "${!keyenv:-}" ]; then
  key="$keyenv is set"
else
  key="$keyenv is not set (fine for a server that needs no key)"
fi

reach="unknown"
if [ -n "$endpoint" ] && command -v curl >/dev/null 2>&1; then
  args=(-sS -o /dev/null -m 4 -w '%{http_code}')
  if [ -n "$keyenv" ] && [ -n "${!keyenv:-}" ]; then
    args+=(-H "Authorization: Bearer ${!keyenv}")
  fi
  code="$(curl "${args[@]}" "${endpoint%/}/models" 2>/dev/null || true)" # dcf-curl: allow a one-shot reachability probe, not a download
  case "$code" in
    2*) reach="answers (HTTP $code)" ;;
    401 | 403) reach="answers but refuses the key (HTTP $code)" ;;
    000 | "") reach="not reachable from this container" ;;
    *) reach="answers HTTP $code" ;;
  esac
fi

echo "open-model-agent: config $conf; endpoint ${endpoint:-none} ($reach); model ${model:-none}; $key"
exit 0
