# ADR-0094: The sending node refuses a write the receiving node would refuse, and the receiver's check stays as the second lock

| | |
|---|---|
| **Status** | accepted |
| **Date** | 2026-12-01 |
| **Deciders** | the Operator; proposed by the host |

## Context

A cross-node conversation is replicated, not forwarded: the sending node sends the whole
conversation record (its entries and its members map) and the receiving node stores its own copy
(`src/facilitator/facilitator/peers.py`, `check_entries`). Lock 2 of the two locks (ADR-0069) checks
three things on the receiving side: each entry's signer is bound to its participant by an admitted
card; each member from another node is listed on that node's card; each member on the receiving node
is exposed through the sender's policy.

In an incident a conversation held a participant of the sending node that its node card did not list
(not exposed). The receiving node refused every entry of the conversation, including those of a
participant that was exposed, and only logged the refusal on its own side. From the sending node the
messages vanished with no error.

The rule is sound: a card is a node's public statement of who on it may be reached from outside, and
the receiver holds the sender to it. The fault is where it is enforced: the mistake is made on the
sending node, which alone can tell its writer, and the receiver cannot.

## Decision

The sending node refuses, at the write, a message into a conversation that has a member on this node
that is not exposed through the policy the remote node of the conversation gets from this node (or
that has no key to put on the card). The writer is told why, in words such as "expose it in
`mesh.yml` or leave it out of the conversation; this message was not written", nothing is stored or
queued for push, and the refusal is written to the node's `refused.log`, so `facilitator check` shows
it with the other refusals. Every path goes through `Facilitator.write()`, so MCP `say` and `reply`,
a person's `send` and HTTP clients are all covered. Creating a conversation uses the same check
(`unexposed_member()`). The receiver's check in `check_entries` is unchanged and stays as the second
lock. The change ships inside facilitator 0.9.4, which was not yet released, with no new version.

## Options considered

### Option 1: the sender refuses at the write, the receiver keeps its check

The mistake is reported where it is made and to the one who can fix it; the receiver still guards
against a sender that is old, stale or hostile. It wins.

### Option 2: leave the check on the receiver and tell the sender it was refused

The refusal would have to travel back to a node that may not be reachable or may not understand it,
and the whole conversation would still have been sent. It lost.

### Option 3: drop the member rule

The receiver would then accept members its sender never exposed, so a node's card would stop being
its public statement of reachability. It lost.

### Option 4: only fix the cause the incident showed (a member added automatically)

No code adds a human to a group automatically; the creation-time check already existed. A write-time
check catches every cause (a mention, a `mesh.yml` change after the group was made, a stale card), so
it won.

## Consequences

- A writer is told at once when a conversation cannot cross a node boundary, instead of messages
  vanishing.
- Every write now checks the members on this node against the policy of each remote node, a small
  cost per write.
- How `you` got into the incident group was not reproduced; a stale card held by the receiver is a
  different cause that this ADR does not fix.
- A consumer that runs an older facilitator still shows the silent loss until it adopts 0.9.4.

## Change log

| Date | Change |
|---|---|
| 2026-12-01 | First draft, accepted by the Operator ("go ahead as recommended"). |
