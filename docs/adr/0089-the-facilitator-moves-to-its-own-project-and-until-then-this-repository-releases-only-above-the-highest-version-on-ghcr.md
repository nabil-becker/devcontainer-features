# ADR-0089: The facilitator moves to its own project, and until then this repository releases only above the highest version on ghcr

| | |
|---|---|
| **Status** | accepted |
| **Date** | 2026-11-30 |
| **Deciders** | the Operator; proposed by the host |

## Context

On 2026-11-30 the host found that ghcr held a facilitator 0.9.1 (with the `0.9` and `0` tags
pointing to it) that no release run of this repository had published. It came from `the-stockroom`,
a separate public repository created on 2026-11-26 that holds a copy of this collection and keeps the
Features' existing `ghcr.io/.../devcontainer-features/<id>` references. Its 0.9.1 is a different
change from this repository's pending 0.9.1 fix (#261), and its `install.sh` fetches newer node
bundles from its own releases. Two repositories were therefore publishing into one ghcr namespace
with clashing version numbers, and a consumer had already locked the other repository's 0.9.1.

Forces: the Operator plans to give the facilitator its own project, but cannot start that migration
yet; only the Operator starts a release (ADR-0040, ADR-0085); a Feature version on ghcr cannot be
reused.

## Decision

`the-stockroom` is the new home of the facilitator (and possibly of the other Features); the
migration is the Operator's to start. Until it starts, this repository keeps publishing, and every
release it makes is numbered above the highest version already on ghcr for that Feature, whoever
published it. Before each release the host checks what ghcr holds. The release workflow should also
refuse a version ghcr already has, so the rule cannot slip (a backlog item). Pending changes are
renumbered, not merged under a taken number: #261 became facilitator 0.9.2.

## Options considered

### Option 1 (chosen): the-stockroom is the new home; this repository releases above ghcr's highest version meanwhile

Matches the plan to give the facilitator its own project, loses no fix, and avoids a collision
without a rush migration.

### Option 2: this repository stays the publisher and the-stockroom stops publishing

Keeps one place, but contradicts the intended direction, and the-stockroom's 0.9.1 is already out
and locked by a consumer.

## Consequences

- Any Feature can collide, not only the facilitator, because both repositories publish into the same
  names; the check before each release covers all of them.
- The `0` and `0.9` tags move to this repository's build when 0.9.2 is published, until the-stockroom
  publishes a higher one.
- A consumer's lock on the other repository's 0.9.1 is safe: it behaves like 0.9.0 and only fetches
  newer bundles from the-stockroom.
- Backlog: the migration itself (the Operator starts it); the release workflow refusing a version
  ghcr already has.

## Change log

| Date | Change |
|---|---|
| 2026-11-30 | First draft. |
