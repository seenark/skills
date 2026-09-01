---
name: monthly-git-work-report
disable-model-invocation: true
description: Create a monthly Git work report grouped by person and day.
---

# Monthly Git Work Report

Create an auditable Markdown work report from one repository's authored, non-merge commits for a selected calendar month. This skill is user-invoked only because the report is deliberately requested at month-end.

## Invocation

Accept two optional arguments:

1. `YYYY-MM` month. If omitted, use the current machine-local calendar month.
2. Repository path. If omitted, use the current working directory.

Reject a supplied month unless it matches `^\d{4}-(0[1-9]|1[0-2])$`. Resolve the repository path, then first run:

```bash
git -C <repository> rev-parse --is-inside-work-tree
```

Continue only when the command returns exactly `true`. If it fails, report that the path is not inside a Git work tree and do not fabricate a report.

## Evidence collection

Use `HEAD` ancestry only. Collect commit records with exactly:

```bash
git -C <repository> log HEAD --no-merges --format='%H%x1f%an%x1f%ae%x1f%aI%x1f%s'
```

Parse each record into:

- `%H`: full commit hash
- `%an`: literal author name
- `%ae`: literal author email
- `%aI`: strict ISO-8601 author timestamp
- `%s`: literal subject

Keep only records whose `%aI` begins with the requested `YYYY-MM`. The author timestamp, including its embedded UTC offset, determines the activity day from its `YYYY-MM-DD` prefix. Do not use committer identity or date, commit message trailers, co-authors, branch names, reflogs, uncommitted files, or merge commits.

For every selected commit, collect changed paths and statuses with exactly:

```bash
git -C <repository> diff-tree --no-commit-id --name-status -r <full-hash>
```

Preserve each output record literally as `status path`, including rename/copy status fields and paths as Git prints them. A commit with no changed-path output still appears in the report without an invented path.

Assign each commit exclusively to the exact identity `author name <author email>`. Do not normalize names or emails and do not combine distinct identities. Sort identities alphabetically by that exact rendered identity, days ascending, and commits chronologically by author timestamp (use the full hash as a deterministic tie-breaker).

If a selected record has a malformed or absent ISO-8601 author date, put its hash in an `Unreportable commits` note and exclude it from day and hour totals. Do not guess a date. If no reportable selected commits exist, emit only:

`No non-merge commits authored in YYYY-MM were found in HEAD history.`

If malformed selected records exist alongside reportable records, include the note after the estimation-method section and before author headings.

## Hour estimation

Calculate hours independently for each exact identity and activity day:

1. Order that day's selected author timestamps.
2. Start a new session whenever consecutive timestamps are more than 90 minutes apart.
3. For each session, round the elapsed interval from its first timestamp to its last timestamp up to the next 0.5-hour increment, then add the one-hour baseline. Formally, use `max(1.0, ceil(elapsed_hours * 2) / 2 + 1.0)`.
4. Sum session estimates and cap the daily estimate at `12.0h`.
5. Use `8.0h` as the standard workday. Overtime is `max(0, daily_hours - 8.0)`.

Display every hour value with exactly one decimal place. The total for an identity is the sum of its daily estimates; identity overtime is the sum of its daily overtime. This is an estimate of commit activity only. Git cannot prove actual hours, attendance, or payroll time; never present timestamp-derived totals as those things.

## Report format

Start exactly with:

```markdown
# Git Work Report — YYYY-MM

## Estimation method
Git cannot prove actual hours. This report estimates activity from author timestamps, grouping commits into sessions separated by more than 90 minutes; each session's elapsed span is rounded up to the next half-hour, then given a one-hour baseline, and each day is capped at 12.0 hours. These estimates are not attendance or payroll data.
```

Then render each identity using this hierarchy:

```markdown
## Author Name <author@example.com>
- Active days: N
- Estimated total: X.Xh
- Estimated overtime: X.Xh

### YYYY-MM-DD
**Commits**
- `short-hash` — literal commit subject
  - `status path`
**Summary:** grounded one- or two-sentence description.
**Estimated hours:** X.Xh
**Estimated overtime:** No
```

Use `**Estimated overtime:** Yes — Y.Yh` only when the day exceeds 8.0 hours. The identity-level overtime remains numeric, such as `0.0h`.

For each commit, use an unambiguous short hash (the conventional 7-character abbreviation unless that would collide, in which case use enough characters to distinguish it), the literal subject, and one indented line per `git diff-tree` status/path record. Keep the `Commits` heading even when a commit has no changed paths.

Synthesize each daily summary only from that day's literal commit subjects and recurring changed paths. Mention only work that those sources support; do not infer ticket context, intent, completion, ownership beyond the author identity, or time spent. Generic or missing subjects remain represented literally in the commit list and must not receive invented details. A safe summary may say that the day contains the listed subjects touching the recurring paths, without adding domain claims.

Do not add empty author headings, placeholder days, unsupported totals, or extra people. Keep the report concise while retaining every selected commit and every changed-path/status record.

## Required verification

Before returning the report, verify:

- The repository check returned `true`.
- Every included commit came from the exact `git log HEAD --no-merges` evidence command and matches the requested author-date month.
- Every included path/status line came from that commit's exact `git diff-tree` command.
- Identity, day, and commit ordering follow the rules above.
- Session splitting, half-hour rounding, daily cap, overtime threshold, and one-decimal formatting are applied consistently.
- No-history output is exactly the prescribed one-line message and contains no person heading.
