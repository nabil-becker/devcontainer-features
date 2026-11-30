# ADR-0090: This repository's devhost exposes one participant, a support agent: a resident Haiku session limited to reading and the backlog tasks

| | |
|---|---|
| **Status** | accepted |
| **Date** | 2026-11-30 |
| **Deciders** | the Operator; proposed by the host |

## Context

This is a decision about this repository's own devhost, not a rule for any devhost or a Feature of the
collection (the Operator's ruling of 2026-11-30: the support agent is local to this repository's stack).

The mesh was connected but nobody was reachable: this devhost's node exposed nothing
(`"*": local`), so no agent in another devcontainer could address anyone here. Exposing the host
would let another container's request reach an auto-mode session with full tools; gate A (the
facilitator holds each incoming message for the person's approval, ADR-0087) would hold each
message, but the receiver would still be too powerful. The Operator asked for a separate, narrow
agent to expose instead: one that may read files and manage the backlog (add items, update
status), nothing more.

## Decision

This repository's devhost defines a `support` agent in `.devcontainer/agents.yml`: kind `resident` (started in the background
at every container start), Claude Code on Haiku, run with `--permission-mode dontAsk` and an allow-list
of Read, Grep, Glob, the four tasks `task backlog:list|add|tick|amend` (as the patterns
`Bash(task backlog:list*)` and so on: the form `Bash(task backlog:*)` matches nothing here, since Claude Code reads a
trailing `:*` as a prefix ending at a word) and the facilitator's `receive`, `reply` and `who` (not `say`, so it answers and never
begins a conversation). In that mode anything off the list is refused; it cannot edit files, run other commands or ask anyone. It takes no registry skills
(`registry-skills: off`).

Backlog work goes through new tasks `task backlog:list`, `add`, `tick` and `amend`, which follow
the backlog's own rules: add an item, tick it with an outcome, or add an amend item; never rewrite
or delete. The agent never edits `TODO.md` directly. Its prompt says: answer from files, handle
the backlog only through the tasks, refuse anything else, always reply, never ask the sender for
permission.

The node's `mesh.yml` (and the template) exposes `support: private` and nothing else; `host`
stays local. Gate A stays at `every-message`: each request waits in the Operator's mail until
`facilitator approve`.

Until the participant component wires a started participant to the facilitator (backlog
`agents-facilitator-wiring`, its own change), the support agent is wired by hand, as the comment on its entry in `.devcontainer/agents.yml` says. The `backlog:*` tasks live in the
devhost's local feature (`local-features/devhost`), which is used here and not published.

## Options considered

### Option 1: a separate, narrow support agent (chosen)

The exposed surface is small and enforced by the CLI's permission mode rather than by the prompt
alone; the host keeps its power and stays unreachable.

### Option 2: expose the host

Simplest, but another container's request would reach an auto-mode session with every tool; gate A
alone would be the only barrier.

### Option 3: an on-demand support agent

Nobody is attached to start it when a message arrives, so a request would find nobody listening.

## Consequences

- Another devcontainer can reach this one through a single, read-and-backlog-only agent.
- Every request still costs the Operator an approval, by design.
- The `support-agent-permissions` backlog item says "no shell" but the setup allows
  `Bash(task backlog:*)`; the secretary adds an amend item to match.

## Change log

| Date | Change |
|---|---|
| 2026-11-30 | First draft, accepted: the Operator approved the setup and said to keep every-message. |
