# ADR-0092: An exposed agent may set its own approval in `mesh.yml`, and `none` is refused at public

| | |
|---|---|
| **Status** | accepted |
| **Date** | 2026-11-30 |
| **Deciders** | the Operator; proposed by the host |

## Context

Message approval (ADR-0087) is set per trust level: `limits.<level>.approval` is `none`,
`first-contact`, `every-message` or `per-conversation`, and the receiving node holds each message
from another node accordingly. The support agent (ADR-0090) is locked down by its own settings: it
may only read files and run the backlog tasks. The Operator asked (2026-11-30) that it take
messages without a person's approval, while the rest of the private level keeps approving every
message. A level-wide `none` would drop approval for every agent the node exposes, which is wrong:
the lock-down belongs to one agent, not to the level.

## Decision

In `mesh.yml`, `expose.<handle>` takes either the short form (a level string, unchanged) or a map
`{level, approval}`, for example `support: { level: private, approval: none }`. The receiving node
applies the agent's `approval` to a cross-node message addressed to that agent; every other handle
keeps the level's setting. The key may be on a handle, a full SPIFFE ID or `"*"`.

- `approval` takes the same values as `limits` and is validated the same way. An agent may relax
  or tighten the level's setting.
- `approval: none` is refused at `public`, so only a locked-down private agent can skip approval.
- A `local` exposure takes no `approval` key; an unknown map key is refused.
- A message with two local recipients is held only for the agent whose approval asks, and delivered
  to the other.
- HTTP clients still use the HTTP level's approval, whichever agent they address; the override
  covers cross-node messages only.
- `facilitator check` and `explain` show each exposed agent's effective approval and its source
  (`mesh.yml expose.support`). A message an override lets through that the level would have held is
  written to the audit register as `message-no-approval`, and `verify` prints `no approval: agent
  override, <handle>`.

Shipped in facilitator 0.9.3.

## Options considered

### Option 1: a per-agent `approval` in `expose`, allowed both ways, `none` refused at public

Scopes the exception to the one locked-down agent, keeps the level's setting for everyone else, and
leaves a record of why a message was not held. Allowing a tighter setting costs nothing, since it
only holds more. Refusing `none` at public keeps an unlocked-down, publicly reachable agent from
taking commands unseen.

### Option 2: set `approval: none` on the private level

Simple, but every agent the node exposes would stop asking, not only the locked-down one.

### Option 3: let an agent only relax the level's setting

Smaller to explain, but needs a rule to refuse a tighter setting that is harmless.

### Option 4: allow `none` at public too

More uniform, but a public agent is reachable by nodes outside the trust domain, and the lock-down
of one agent is not a property the node can check.

## Consequences

- One agent can take messages unattended while the level keeps approval for the others.
- The trust of that agent now rests on its own settings; the audit entry and `check` make the
  exception visible.
- The facilitator's audit event list gains `message-no-approval`, and its inline YAML reader
  accepts one-level flow maps (`{ a: b }`), also in the participants file; the shell parsers
  elsewhere in the repository still refuse them.
- A node adopts nothing from this unless it uses the map form.

## Change log

| Date | Change |
|---|---|
| 2026-11-30 | First draft. |
