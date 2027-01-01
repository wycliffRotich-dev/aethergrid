# ADR 0134: Give the Commands of the Rehearsal No Input

## Status

Accepted. Every command the upgrade rehearsal starts gets its stdin from
/dev/null, so a rehearsal started from a script leaves the rest of that
script to run.

Related: ADR 0075, ADR 0114 and ADR 0133.

## Context

The rehearsal starts every docker and git command through _run, which
calls subprocess.run with no stdin argument, and _archive starts git
archive the same way. Each command therefore inherits the stdin of the
rehearsal, and a command that reads its stdin takes whatever is waiting
there.

On 2027-01-01 the v0.9.0 rehearsal was started from a script fed to bash
on its stdin. After the rehearsal failed, none of the lines after it ran,
among them the one that restarted the developer's own stack: a command of
the rehearsal had read them. A release script, a CI step or a terminal
with typed-ahead input can lose it the same way, and which command reads
it depends on docker, not on the rehearsal.

## Decision

1. Every command the rehearsal starts gets its stdin from /dev/null. _run
   passes stdin=subprocess.DEVNULL, and so does _archive, the only other
   place that starts a command.
2. No command of the rehearsal takes input on stdin. psql and pg_dump take
   their statement as an argument, and the issued key is read from stdout.
   A command that one day needs input gets it by argument or by file, not
   from the stdin of the rehearsal.
3. The test is a child process that runs a command through _run with text
   waiting on its own stdin. The command must read nothing, and the text
   must still be there for the child afterwards. _archive, whose git
   archive never reads stdin, is checked on the keyword it passes.
4. The real rehearsal is run with no redirection of its stdin, from a
   script fed to bash on its stdin, and the lines after it must run.

## Consequences

A rehearsal started from a script or a pipeline leaves the input of its
caller alone, and starting it with < /dev/null is no longer needed.

## Alternatives Considered

- **Tell every caller to start the rehearsal with < /dev/null.** Rejected.
  It depends on every caller remembering it, and forgetting fails
  silently.
- **Pass -T to every docker compose run.** Rejected as the fix. It decides
  whether a terminal is allocated, not whether the command is handed the
  stdin of the rehearsal, and it leaves git and any later command exposed.
- **stdin=subprocess.PIPE.** Rejected. It works only because
  subprocess.run closes the pipe at once, which says less plainly than
  DEVNULL that a command gets no input.

Not claimed: safe to expose.

## How to Verify

```bash
pytest -q tests/scripts/test_upgrade_rehearsal_stdin.py
```

## Progress

2027-01-01. Written before any code. _run and _archive call subprocess.run
with no stdin argument, so every command inherits the stdin of the
rehearsal.

Not claimed: safe to expose.

2027-01-01. Built and tested. _run and _archive pass
stdin=subprocess.DEVNULL. A new file, test_upgrade_rehearsal_stdin.py,
holds three tests. Two run a child process that starts cat through _run
with a line waiting on its own stdin: cat must read nothing, and the line
must still be there for the child. The third checks the keyword _archive
passes. Run against an untouched worktree of main at f094e3d they gave
3 failed in 0.50s, each on an assertion: main's cat read the line meant for its
caller, and _archive passed no stdin. With the fix the file gives
3 passed in 0.40s, and every test_upgrade_rehearsal file gives 311 passed in 8.40s.
ruff, run with no cache, and mypy are clean.

Mutation check. Two breaks of scripts/upgrade_rehearsal.py were run
against every test_upgrade_rehearsal file, and each failed exactly the
expected tests: the stdin argument removed from _run failed the two child
tests, and removed from _archive failed the archive test. No break
survived, and the script was restored byte for byte after each.

Not claimed: safe to expose.

2027-01-01. Status changed to Accepted. The real upgrade rehearsal ran
from v0.8.0 to f094e3d with the script from a802421. It was
started from a script fed to bash on its stdin, with no redirection of its
own stdin, the way the v0.9.0 run that lost its caller's input was
started. It passed in 73 seconds, and the lines of the calling
script after it ran, among them the restart of the developer's stack. It
applied migrations 11 to 14 and printed "the upgrade changed nothing in 10 tables",
"the upgrade added the column public.jobs.version, holding '0' in 1 row", "the upgraded schema matches a fresh one (808 lines)" and "the seeded worker still held the job with the seeded command", and the new API
served the seeded node, worker and job.

Not claimed: safe to expose.
