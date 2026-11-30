# ADR-0088: A spoke whose certificate expired re-joins with a fresh token under its own identity, and a node may choose a longer certificate lifetime

| | |
|---|---|
| **Status** | accepted |
| **Date** | 2026-11-30 |
| **Deciders** | the Operator; proposed by the host |

## Context

Node certificates last 24 hours and renew while the node runs (ADR-0069, ADR-0078). The devhost
was stopped for several days, so its spoke certificate expired. The facilitator then had no way
back for that spoke:

- renewing runs over the secure link to the hub, and the link needs a valid certificate;
- joining again is refused, because the hub already knows the node ("has joined already");
- revoking the node would block it for good (ADR-0080).

So any spoke that is off for more than a day is stranded. This is a gap in the facilitator, not
a misconfiguration. It was found with facilitator 0.9.0 on the workstation hub (ADR-0084).

## Decision

Both fixes are made, and the stranded spoke is unblocked now by a workaround.

1. **A known node that was not revoked may join again with a fresh join token.** The token is the
   person's consent; the hub issues the node a new certificate under the same node identity.
   A revoked node still cannot join again.
2. **A node may choose a longer certificate lifetime**, for workstations and laptops that sleep
   (`limits.private.svid_ttl: 7d` in the hub's `mesh.yml`, at most 7 days; renewal is at half life). The default stays 24 hours.
3. `check` tells the person which command to run when a certificate has expired.
4. The change is checked by a Docker test that lets a spoke's certificate expire and then re-joins.
   It ships as facilitator 0.9.2.
5. Today, without waiting for the release, the stranded spoke is given a new node id and joined
   fresh with an invite from the hub.

## Options considered

### Option 1: re-join for a non-revoked node, plus a longer lifetime option (chosen)

The person's fresh token is the consent, so no new trust path is opened; the identity is kept, so
agent cards and the audit trail stay continuous. The lifetime option stops the common case from
arising on machines that sleep.

### Option 2: a new node id and a fresh join each time

Works today, and is the workaround in use. Rejected as the answer: the identity changes, the old
node stays known to the hub, and the person must clean up.

### Option 3: a longer lifetime only

Rejected: any lifetime is eventually exceeded, so the spoke would still be stranded.

### Option 4: renew over an unauthenticated path

Rejected: it opens a way to obtain a certificate without a valid one or a person's consent.

## Consequences

- A spoke that was off for a long time recovers with one invite and one join command.
- A longer lifetime widens the window in which a stolen certificate is usable; it is a per-node
  choice, not the default.
- Until facilitator 0.9.2 is released, only the new-id workaround exists.
- Consumers are told of the 0.9.2 bump before it is merged (ADR-0085).

## Change log

| Date | Change |
|---|---|
| 2026-11-30 | First draft; accepted by the Operator ("do both"). |
