# ADR 0136: Enforce the ADR Index With a Test

## Status

Accepted. Written with the change.

Related: ADR 0084 and ADR 0129.

## Context

README.md carries an index of the ADRs, under Engineering Decision
Records. On 2027-01-01 it ended at ADR 0119, while docs/adr held ADRs up
to 0135. It also skipped ADR 0105, still called ADR 0118 Proposed after
the ADR itself had been set to Accepted, listed 13 of the 34 ADRs before
0035, and gave some of those a shortened title. Its heading called it a
few ADRs worth skimming, while from ADR 0035 on it tried to list every
one. Nothing said which ADRs belong in it and nothing checked it, so it
fell behind one ADR at a time.

ADR 0084 found the same shape in the architecture index and closed it
with a test.

## Decision

1. The index lists every ADR in docs/adr exactly once, in number order.
   A number with no file, such as 0091 and 0096, has no entry.
2. An entry reads - [**ADR NNNN - Title**](docs/adr/file): summary. Its
   number is the ADR's, its link is the ADR's own file, and its title is
   the ADR's heading after "ADR NNNN: ", word for word.
3. A summary may begin with a status word: Accepted, Proposed,
   Superseded, Deprecated or Rejected. When it does, the word must be
   the first word of the ADR's own status, read from the first line
   after ## Status or from **Status:**. An ADR with no status line has
   an entry that states none.
4. tests/architecture/test_adr_index.py reads README.md and docs/adr and
   fails on a line that starts like an entry and does not parse, an ADR
   with no entry, an entry that does not link its own ADR's file, an
   entry out of order or listed twice, a title that is not the heading,
   and a stated status that is not the ADR's. The checker has tests that
   feed it each kind of bad index, and a test that the real index and
   the real ADRs are both read, so the checks cannot pass on nothing.
5. The index is brought in line in the same change. The 38 ADRs missing
   from it get entries, as does this one, every title is set to its
   heading, and ADR 0118's entry says Accepted. The summaries of the new
   entries are taken from the text of each ADR. The heading and the
   sentence before the list say that the list is complete.
6. An ADR adds its own entry in the pull request that adds it, or CI
   fails (ADR 0129).

## Consequences

The index cannot fall behind the ADRs, show a title an ADR does not
have, or state a status an ADR no longer has, without a failing check.
A pull request that adds an ADR, or changes its title or its status,
also edits the README.

## Not Claimed

That each summary is accurate or current. The test checks the number,
the link, the title and a stated status, not the words of a summary.
Some older summaries describe what was true when their ADR merged.

That the links inside summaries, or the ADR links elsewhere in the
README, resolve.

## Alternatives Considered

Keep the early part curated and require a complete list only from ADR
0035. It needs a boundary written into the test, and nothing would say
why an ADR before it is left out.

Generate the index from the ADRs with a script. The titles and statuses
could be generated, but the summaries are written by hand, and a test
that compares the two keeps the summaries while it catches the drift.

## Progress

2027-01-01. Written with the change, the test first. Run against an
untouched worktree of main at ff62e57, the test file gave
3 failed, 22 passed in 0.17s. The three failures were 38 ADRs with no entry, 5
titles that are not their headings (ADR 0011, 0012, 0014, 0029, 0064) and ADR 0118's
stated status. The checker's own tests and the check that the index and
the ADRs are both read passed, as they must on main.

2027-01-01. Green. The index lists all 134 ADRs. The test file
gives 25 passed in 0.16s, and tests/architecture gives 95 passed in 0.81s. ruff, run with
no cache, and mypy are clean.

Mutation check, with no bytecode written and each file restored byte
for byte after each break. Of the README: an entry removed (1), a
status set back to Proposed (1), a title shortened (1), two entries
swapped (1), a link to a missing file (1), an entry listed twice (1)
and an entry that does not parse (2). Of the checker: the status
comparison off (2), the title comparison off (1), the missing entry
check off (1), the order check off (1), the bold status form not read
(1), no status word recognised (2) and the file check off (1). That is
14 breaks and 17 failing cases, each exactly as predicted.
