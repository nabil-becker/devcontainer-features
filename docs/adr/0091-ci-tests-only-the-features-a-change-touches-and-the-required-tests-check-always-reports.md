# ADR-0091: CI tests only the Features a change touches, and the required `tests` check always reports

| | |
|---|---|
| **Status** | accepted |
| **Date** | 2026-11-30 |
| **Deciders** | the Operator; proposed by the host |

## Context

Every pull request ran the whole Feature test matrix, about 100 jobs, even when it changed only
docs, an ADR or the deny rules. The Operator asked whether every job has to run on every pull
request. Two forces pull against each other: the cost and wait of running everything, and the
branch protection rule that requires the `tests` check, which must therefore report on every pull
request or the merge blocks. The Feature list was also written by hand in the matrix, so adding a
Feature meant editing the workflow.

## Decision

1. A `changes` job in the test workflow runs a small, unit-tested script that works out which
   Features a change touches, from the diff against the base:
   - a Feature's source or tests select that Feature;
   - a shared component selects every Feature that carries a copy of it;
   - a Feature also selects the Features that depend on it;
   - the workflow itself or the shared test plumbing select everything;
   - docs, ADRs, the devhost configuration and the local devhost's own Features select nothing;
   - an unknown base selects everything.
2. The test matrices are built from that list. The Feature list is read from `src/`, so a new
   Feature needs no matrix edit.
3. The required `tests` check runs on every pull request. It passes when nothing is selected, fails
   on any test failure, and fails when the `changes` job itself fails, so a broken selector cannot
   let a change through untested.
4. A full run happens weekly (Mondays 03:17 UTC) and can be started by hand, so what selection
   missed surfaces within a week.
5. A change to the workflow is the Operator's to merge (ADR-0085, governance).

## Options considered

### Option 1: select by diff, with an always-reporting gate and a weekly full run (chosen)

Pull requests pay only for what they touch; the gate keeps its name; the weekly run bounds the cost
of a wrong selection.

### Option 2: path filters on the workflow trigger

Rejected: a workflow skipped by a path filter never reports its required check, so docs-only pull
requests would block on a check that never arrives.

### Option 3: keep running everything

Rejected: it is the situation that prompted the change, a long wait and a large cost for changes
that cannot affect a Feature.

## Consequences

- Docs-only and governance-only pull requests run no Feature tests; Feature pull requests run
  their own and their dependents'.
- A dependency the selector does not know about can hide a break until the weekly run; the
  selector's rules are the thing to extend when that happens.
- Adding a Feature no longer touches the workflow; CONTRIBUTING says so.
- Selection behaviour on a real pull request, skipped jobs inside the `tests` check and the weekly
  schedule were first exercised by the run on `main` after the merge.

## Change log

| Date | Change |
|---|---|
| 2026-11-30 | Accepted: the Operator asked for the conditions and merged the change. |
