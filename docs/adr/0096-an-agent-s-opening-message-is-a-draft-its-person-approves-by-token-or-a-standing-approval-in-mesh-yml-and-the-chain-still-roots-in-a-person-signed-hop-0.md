# ADR-0096: An agent's opening message is a draft its person approves by token, or a standing approval in mesh.yml, and the chain still roots in a person-signed hop 0

| | |
|---|---|
| **Status** | accepted |
| **Date** | 2026-12-02 |
| **Deciders** | the Operator |

## Context

Every chain of messages begins with a person: a message at hop 0 is a human's, and an agent's
message derives from one it received (ADR-0066: only a person's `continue` resets the hops). An
agent's `say` with no received message was refused ("a chain begins with a human"). The office
stack asked for an agent to open a conversation with another node's agent on behalf of its person,
and the only way was for the person to type the message themselves.

The Operator ruled (2026-12-02): "can we do something like a hash? So the opening message gets
reviewed with the person, and the agent generates a hash (or I guess a token). The person
'facilitator approve <token>' and then the facilitator validates the content of the opening message
against the token? So they cant then change the message?" and, the same day, "we should allow also
disabling the requirement", shaped like the per-agent approval of ADR-0092.

Two facts shape the answer. The register's `message` kind is a closed schema
(`types.d/facilitator.py`), so a new field or kind would be refused by every 0.9.x receiver. And the
node already holds each registered person's signing key: a person's `say` over MCP is signed by the
facilitator with that key once the session proves the person's token (NOTES, "Keys").

The research also found a breadth gap: one received message let an agent `say new` into any number
of conversations, and the turn never expired. Hops bound depth, not breadth.

## Decision

1. **A draft, not a refusal.** An agent's `say` with no received message (or one received more than
   24 h ago) is checked as a write would be (the targets exist, the agent is a member of the
   conversation named) and stored as a draft in the node's own state (`starts/drafts/`, mode 600),
   never in the replicated record. Nothing is sent. The tool answers "NOT SENT YET ... show them
   this text and the token s-...; they run `facilitator approve s-...` in a terminal".
2. **The token is the facilitator's.** It is SHA-256 over a canonical JSON encoding of the node,
   the agent, the conversation (`new` or its id), the targets (`to`), the mentions and the text,
   shown as `s-` and the first 16 hex digits. Nothing else (no time, no approver) is in it, so the
   same draft has the same token and any change gives another.
3. **Approve is a person's act in a terminal.** `facilitator approve <token>` is refused inside an
   agent's job (the same guard as the other person-only commands) and by a session's approve tool.
   It prints the stored draft whole, recomputes its hash and refuses it when it does not match the
   token, then asks (or `--yes`). Any person of the node may approve any agent's draft (the current rule, the
   Operator's of 2026-12-02; it may later be narrowed to the person `start_by` names); the one who did is recorded.
   `facilitator deny <token>` (or the deny tool) drops it. A draft expires after 24 h; an agent may
   have 20 waiting.
4. **The chain is a relay's.** On approval the node writes a hop-0 message signed by the person, in
   a new conversation of the person and the agent on this node only ("Approved start s-...: <person>
   reviewed @agent's opening message to ... sha256 <full>. Its text: ..."), never routed; then the
   agent's message at hop 1 with `refs` to it, routed as any message. No new field or kind: `verify`
   and every 0.9.x receiver see the shape a person's relay through an agent has always had. An
   audit-register entry (`start-approved`, `start-auto`, `start-denied`) records each act, and
   `verify` prints it.
5. **A standing approval, `start: auto`.** In the node's own `mesh.yml`, an agent's expose entry may
   set `start: approve | auto` (default `approve`), `start_rate` and `start_by`; a policy may set
   `start` and `start_rate` too (`policies.<name>`, `policies.local`). The agent's own setting wins,
   else the tightest of the policies its targets are at. With `auto`, the opening message goes out at
   once and the hop-0 message is still signed with the person's key, saying what happened:
   "Standing approval s-...: ... went out under mesh.yml expose.<agent> (start: auto), recorded
   under <person>; no person reviewed this message." **`auto` means the person delegated their
   signature for this agent's opening messages**: the node signs as them without them present, as
   it already does for their MCP session's `say`. The person is `start_by`, else the node's only
   human; with several and none named, the opening message drafts instead and says why.
6. **`auto` is refused where `approval: none` is.** `check` refuses `start: auto` on an agent exposed
   through a stranger policy and on a stranger policy itself, and at run time an opening message to
   a stranger policy is never sent under `auto`.
7. **The breadth limit.** An agent opens at most `start_rate` conversations an hour on its own
   (default 6), counted across all its conversations: under `auto`, and by `say new` from a received
   message. Past it, `auto` drafts (a person may still approve) and `say new` from a received
   message is refused. A person's approved start is not counted. A received message lets an agent
   `say` for 24 h; after that `say` drafts.
8. `facilitator check` (part "agent start") and `explain <handle>` show the effective setting, its
   rate and where each came from; `mail`, `status` and the turn hook's line show the drafts that
   wait.

Refines ADR-0066 (the hop 0 is still a person's) and ADR-0076 (an HTTP client's root is
node-vouched; an agent's is not). Shipped in facilitator 0.9.8.

## Options considered

### Option 1: a facilitator-computed hash over the stored draft, a person's hop 0, a relay's shape (chosen)

Binds the person's approval to the exact text and targets without a wire change, so mixed meshes
keep working. The agent cannot forge an approval: it never writes the record's hop 0, cannot run
`approve` from its job, and even a draft it wrote by hand is shown whole to the person before it is
sent and checked against the token.

### Option 2: an agent-supplied token, or an HMAC the agent cannot compute

An agent-chosen token proves nothing. An HMAC with a node secret adds a secret to keep and buys
little: the protection is that the person sees the stored text at `approve`, and the hash makes a
change after the token was shown visible.

### Option 3: a new message field or kind (`approved_by`, an `approval` kind)

Clearer on the wire, but the message schema is closed: every 0.9.0-0.9.7 receiver would refuse the
entry and the conversation with it.

### Option 4 (for `auto`): a node-signed root, as an HTTP client's (ADR-0076)

Honest about who signed, but `verify` on this node (and on older nodes, were it ever copied) says
"the root is by facilitator, not by a human of the conversation", and the message schema has no `via`
for an agent. Option 1's person-signed hop 0 under a setting the person wrote in `mesh.yml`, with
the text and the audit entry saying no one reviewed it, keeps every chain rooted in a person, which
is what the rule protects.

## Consequences

- An agent can open a conversation for its person, reviewed message by message, or under a standing
  approval the person writes down; every chain still roots in a person.
- A person-signed hop 0 under `auto` is the node's signature on the person's behalf. Whoever edits
  `mesh.yml` grants it; `check` and the audit register show it, but a receiver cannot tell an
  approved start from a standing one except by the hop-0 text, which it does not hold (the start
  conversation stays on the sending node; `verify` there says which).
- `say new` from a received message is now bounded (6 an hour by default) and a received message
  stops carrying an agent after 24 h: an agent that relied on more must have `start_rate` raised.
- The approval guard stays an environment check (as for the other person-only commands): an agent
  with a shell that clears those variables can run `approve`. The person's review is the protection
  where that matters.

## Change log

| Date | Change |
|---|---|
| 2026-12-02 | First draft. |
| 2026-12-02 | Accepted by the Operator, with the defaults (start_rate 6 an hour, 24 h turn and draft life, 20 drafts) and any person of the node approving any agent's draft for now. |
