# ADR 0137: Keep Claims About the Present Out of the ADR Index

## Status

Accepted. Written with the change.

Related: ADR 0136.

## Context

ADR 0136 made the README index list every ADR under its own heading
and status, and left the words of each summary unchecked. Many
summaries were written in the present: a feature "now" did something,
a gap was "not yet" closed, a check had failed "so far", a fix was
"the next change". Each was true when it was written. Later ADRs then
closed most of those gaps, and the summaries went on saying the
opposite. ADR 0064's entry said that no release carried migration 0005
long after v0.7.0 did. ADR 0061's said six of seven hardening checks
had been shown to fail after ADR 0062 recorded all seven. ADR 0079's
called the fix ADR 0080 made the next change. Seven entries of the
tenancy work carried the same sentence twice, once as written and once
as a correction. A reader cannot tell which present a summary means.

## Decision

1. A summary describes its ADR as of its decision, in the past or as a
   plain statement of what it decides. It makes no claim about the
   present.
2. When a later ADR closes or supersedes what a summary left open, the
   summary says so in a sentence that begins with Later and names that
   ADR.
3. tests/architecture/test_adr_index.py fails on a summary that holds,
   as a whole word in any case, one of: now, yet, so far, today,
   currently, for now, the next change. The check has tests that feed
   it each kind of summary it must name, a capitalised word, and a word
   that only contains one.
4. The index is brought in line in the same change. The summaries the
   test names are reworded, and the later ADRs that closed their gaps
   are named, each taken from the later ADR's own entry or text.

## Consequences

A summary cannot go stale through a word about the present. A change
that closes a gap an older summary names is expected to add a Later
sentence to it, and nothing checks that it does.

## Not Claimed

That a summary with none of the words is current. A claim such as "is
on main" can still go stale, and the words are a fixed list, not a
reading of meaning.

That the Later sentences name every later change to an ADR's subject.

That each summary is complete or accurate beyond what ADR 0136 checks.

## Alternatives Considered

Rewrite each summary to the present state. It would need rewriting
again with every later change, which is how the index went stale.

Drop the summaries and keep the titles. A title alone does not say
what was decided.

## Progress

2027-01-01. Written with the change, the test first. Run against an
untouched worktree of main at c3a2007, the test file gave
1 failed, 30 passed in 0.21s. The one failure named 64 entries whose summary spoke
of the present. The checker's own tests passed, as they must on main.

2027-01-01. Green. 68 summaries were reworded, 14 of them
with a Later sentence that names the ADR that closed their gap, and this
ADR's own entry was added. The first green run still failed: six
summaries, of ADR 0056, 0059, 0065, 0071, 0072 and 0074, held a second
"now" behind the one the rewording had removed, and the check named
each. They were reworded the same way, and the test file then gave
31 passed in 0.24s. tests/architecture gives 101 passed in 1.01s. ruff, run with no cache,
and mypy are clean.

Mutation check, with no bytecode written and each file restored byte
for byte after each break: a summary given back a "now" (1), "now"
removed from the list (2, the lower case and the capitalised test),
"yet" removed (1), "so far" removed (1) and the match made case
sensitive (1). That is 5 breaks and 6 failing cases, each exactly as
predicted.
