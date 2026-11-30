# ADR-0093: A node defines named policies in mesh.yml, an agent is exposed through one or more, and local is the only built-in

| | |
|---|---|
| **Status** | accepted (the starter and the model: the Operator, 2026-11-30; the details marked default below: open to review) |
| **Date** | 2026-11-30 |
| **Deciders** | the Operator; proposed by the host |

> Numbering: the Operator's number for this ADR is **0093** (0091 is the CI ADR and 0092 the per-agent-approval ADR). The pre-commit
> the README row and the NOTES reference).

## Context

The facilitator had three trust levels hard-coded by name (`local`, `private`, `public`), ordered by their position in a tuple, with
their defaults in a table in the code. A node that needs another grouping (a partner organisation, a regulated enclave, a VPN beside
an intranet) could not have one. The Operator ruled (2026-11-30) in steps: allow custom definitions; no built-in levels, a node
defines its own and a starter set is optional data; no preset floors; and finally: rename "level" to **policy**, remove rank
entirely, make exposure many-to-many by membership, and keep `local` as the one built-in meaning no policy (the node's own agents).

## Decision

`mesh.yml` gains `policies:`. A policy is a name and a group of settings: its `approval` and limits, its listener
(`node.listen.<policy>`), its CA bundle (the domains `trust` maps to it). There is no rank and no ordering of any kind. `local` is the
built-in and means no policy; a policy cannot be called `local`.

A policy's rules live **only** in its `policies:` entry: the top-level `limits:` is folded in (decided by the Operator, 2026-11-30). The
built-in `local` takes its settings in `policies.local`, settings only (no marks), the smallest shape: one block for all settings,
without making `local` a policy a node defines. A `limits:` block still loads for 0.9.4, merged over the matching policy, with a
`check` warning that names the line; a later version drops it.

`expose` maps an agent to one policy or a list of policies (`{ policies, approval }` carries the agent's own approval). **Reach is
membership**: a caller whose domain `trust` maps to policy P reaches an agent only when the agent is exposed through P; a caller at
`local` reaches all. The reach rule, exposure, per-agent approval, limits, listeners, CA bundles, `check`, `explain` and the join and
pairing flows work from the node's policy table. `policies: starter` (or `include: starter`, or no `policies:` block) adds `private`
and `public` as data (`facilitator/starters.py`); a policy of the same name replaces a starter one. An empty `policies:` block with a
role, `trust`, `expose` or `limits` is refused, saying what is missing. `node join` refuses a `mesh.yml` with no `policies:` block
rather than edit it.

Where ordering used to decide something, membership or a rule replaces it:

- A card shows a receiver only the agents exposed through the policy the sender's own `trust` gives the receiver; the entries carry the
  sender's policy names for information. The receiver cannot read another node's policy names, so it no longer checks them; the node
  that owns the agent applies the reach rule on arrival (`check_entries`) and refuses a sender whose policy it does not define.
- A conversation shared with another node needs each local member reachable through the policy of each remote member.
- The limits of a message whose lineage crossed several policies are the tightest of each of hops, budget and rate.

Marks kept, because the code still branches on them: `stranger: true` (certificates issued by a person's approval at
`node.public.domain`, copy `addressed` only, no Directory peering beside it, no `approval: none` for an agent exposed through it) and
`http: true` (the policy HTTP clients get by default; at most one). `home` is gone: `local` is built in. The per-policy `preset` floor
and the `rank` field are gone. The node-wide `preset` (`solo`, `team`, `open`) stays for roles, HTTP and `http.insecure`.

Chosen by default, open to review:

- Only the node's own `mesh.yml` defines policies; a hub does not push policies to a spoke.
- A policy that sets nothing gets the most restrictive defaults, never another policy's; a policy's own settings sit above the Feature
  options; `local` has built-in settings (the former local values).
- The persisted `level` key of a card and the join replies keep their name (state compatibility).

## Options considered

### Option 1: named, unordered policies; reach by membership (chosen)

No name and no order in the code carries policy; "workstation", "intranet" and "vpn" can coexist with different settings and domains.
Cost: an agent exposed `public` is no longer reachable by `private` callers unless it is also exposed there; and a receiver can no
longer check a sender's exposure names.

### Option 2: ranked levels (built earlier in this change)

Orders trust and keeps `wider` and `E >= L`, but forces a total order on policies that are not comparable and needs ties and floors to
express equals. Replaced by the Operator's ruling.

### Option 3: a hub pushes its policies to its spokes

One source of truth, but a spoke would accept policy from the node it must be able to distrust. Rejected: a node's trust is its own.

## Consequences

- Facilitator 0.9.4: an existing `mesh.yml` works as before except that exposure is by membership (the CHANGELOG says so); the bundled
  and test `mesh.yml` files carry `policies: starter`.
- The starter may change between versions; a node that wants it fixed writes its policies out.
- The Docker-backed flows (mesh_flow, p2p_flow, k8s) are updated for the new key and the option name and were not run here.

## Change log

| Date | Change |
|---|---|
| 2026-11-30 | First draft (ranked levels), accepted: the Operator's rulings of 2026-11-30. |
| 2026-11-30 | `limits:` folded into `policies:`, `policies.local` for the built-in; `limits:` deprecated for 0.9.4. Numbered 0091 on the branch, 0093 at merge. |
| 2026-11-30 | Rewritten: levels become policies, rank and floors removed, many-to-many exposure by membership, `local` the only built-in. |
