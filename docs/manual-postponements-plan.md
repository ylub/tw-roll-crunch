# Manual postponement plan

**Next action — about 1 minute:** review the proposed postponement prompt below.
The user suggested asking when `due` is modified manually. Recommendation: ask
only when an existing due date moves later, and use reasons to exempt genuine
deadline changes. Prompt behavior and reason weights remain proposals.

**Done:** project `AGENTS.md` saved. This is a plan; the feature is not implemented.

1. **Count only your direct manual due-date postponements.** Roll, Rock, and
   other scheduler due changes contribute nothing.
2. **Remember the pattern.** Track number of postponements, total days added,
   and when you last postponed the task.
3. **Ask one short question during interactive manual postponements.** Deadline
   changed; capacity/blocker; choosing to defer; unsure. Do not infer laziness.
4. **Add a small, capped urgency contribution.** Tentative maximum: +3.
   Genuine deadline changes should be exempt if reasons affect scoring.
5. **Check corrections and real rankings before installing.** No live hooks or
   task data were changed during this planning task.

The remaining sections retain implementation details for later reference.

## Proposed Prompt

```text
Due: Oct 8 → Oct 15 (+7 days)
Why move it later?
[1] Deadline changed
[2] Capacity or blocker
[3] Choosing to defer
[Enter] Unsure
[Esc] Cancel the change
```

Show the task description as well. Never prompt for Roll/Rock or other
scheduler changes, sync/import, initial due dates, unchanged dates, or earlier
dates. Batch and noninteractive operations must not hang waiting for input;
unknown provenance must not be silently classified as manual.

The installed `task` wrapper already supports terminal prompts for direct
starts. It is a candidate owner for interaction. Verify a safe path for both
`modify` and editor-based `edit` before selecting the insertion point. Hooks
receive task JSON through stdin; do not mix a terminal question into that JSON
stream. Verify cancellation occurs before saving the new due date.

## Goal

Remember intentional manual postponements and add a modest, capped urgency
boost so repeatedly deferred work remains visible.

## Current Understanding

- Taskwarrior 3.5.0 is installed. The `task` entry point is the `time` project's
  wrapper. Roll/Rock help belongs to this project; the latest documented release
  is `2026.09.24.1`. Installed Crunch differs from the repository copy.
- Crunch currently reads only the new task and calculates pressure from current
  `due`, `remaining`, and `progress`. Personal configuration maps its levels to
  urgency coefficients.
- Roll updates linked dates with hooks disabled. Its automatic updates therefore
  bypass the existing Crunch modify hook. This is useful for excluding those
  updates, but does not establish that every other change is manual.
- The user chose ordinary `modify`/`edit` due changes, excluding known automation,
  and a modest urgency boost with a cap.
- Due changes made by Roll, Rock, or another scheduler must never count, even
  when the user invokes that scheduler manually. A direct manual edit of a root
  is separate from the downstream changes that Roll produces.

## Estimated Complexity

Medium. Recording a date difference is small; reliable attribution, corrections,
copied tasks, and dates overwritten by Roll require focused integration checks.

## Minimal Files to Inspect

Already inspected: `hooks/crunch.py`, its tests, `config/taskrc.example`, Crunch
and Roll documentation, Roll's modification path, local entry points, and
installed Crunch. Before implementation, inspect any additional identified
automatic caller that changes due dates. Read the paired tracking project
instructions before changing their code; no controller change is planned.
For the interactive prompt, inspect `time/task_wrapper.py`, the corresponding
`ttt` copy if present, both projects' `AGENTS.md`, and integration docs.

## Possible Approaches

1. Extend the existing Crunch modify hook to record ordinary manual edits.
2. Require a dedicated postpone command to declare intent reliably.

The user selected the first workflow. A dedicated command remains unnecessary
unless ordinary edits cannot be distinguished adequately from automation.

## Recommended Approach

Keep postponement pressure separate from Crunch's workload pressure. Store four
UDAs on the existing task: count, cumulative manual delay in days, last
postponement timestamp, and a derived LOW/MED/HIGH pressure level.

Count an active task's existing due date moving later through an eligible
manual `modify` or `edit`. Measure each positive difference between the old and
new due timestamps in elapsed days; sum those differences. Initial due dates,
unchanged dates, earlier dates, and removed dates do not add postponements.
Earlier dates do not automatically erase history. Provide an explicit reset for
mistakes or a legitimate replacement deadline. New recurring/copied tasks start
with no postponement history.

Exclude all Roll/Rock and other scheduler-generated due changes. A command name
alone is insufficient evidence: a scheduler can issue `modify` internally.
Establish caller provenance or an explicit automation marker where needed;
do not guess that an unattributed change is manual.

### Reasons and urgency

Do not infer laziness from a date change. Distinguish an optional reason for a
specific postponement: deadline changed, capacity/blocker, choosing to defer,
or unsure. Keep recording manual postponements regardless of reason, so the
history remains factual.

Recommended interpretation: a genuine replacement deadline adds no avoidance
boost; repeated capacity/blocker postponements warrant review of workload or
dependencies; choosing to defer can receive the modest boost. An unsure reason
should prompt review rather than an automatic judgment. These are proposed
policies, not settled user preferences.

The prompt captures the reason at the time of postponement. If
reason-based scoring is selected, retain reason per event or separate qualifying
totals. A single last-reason field must never reclassify all earlier
postponements. The four aggregate UDAs above alone cannot support that policy.

Provisional scoring: `weight = count + total_manual_days / 7`. Use LOW below 3,
MED from 3 to below 6, and HIGH from 6 upward, with urgency boosts of +1, +2,
and +3 respectively. Zero history has no level or boost. For example, one
one-day postponement adds +1; three one-day postponements add +2; six add +3.
These thresholds are a starting proposal, not validated preferences.
They assume all eligible manual postponements contribute; revise that assumption
before implementation if reasons should exempt particular events.

The cap limits only this contribution. Overall urgency can still fall when the
new deadline reduces normal due pressure. Do not promise that every postponement
increases the total score.

## Implementation Steps

1. Confirm the old/new JSON and command metadata on Taskwarrior 3.5.0 in an
   isolated database. Identify automated modify callers and exclusions. Settle
   whether reasons are informational or alter urgency before fixing storage;
   prove interactive prompt and cancellation paths for `modify` and `edit`.
2. Extend the existing hook and UDA configuration. Reject ambiguous attribution
   from counting; preserve unrelated fields and tracking ownership.
3. Add a readable history summary and explicit reset behavior. Document the
   amount calculation, tentative bands, and exclusions.
4. Prove manual edits count once; Roll/Rock commands, other scheduler updates,
   imports, sync, undo, initial
   dates, and new task copies do not inflate history. Check corrections, missing
   remaining estimates, and the +3 cap. A flexible Roll edit that is overwritten
   must not count; resolve that path before shipping. Verify scripts cannot hang
   on the prompt and cancellation leaves the original due date intact.
5. Compare three representative tasks' rankings before and after postponement.
   Stop when counting and ranking match the agreed behavior.

## Dependencies

None. Reuse Python's standard library and Taskwarrior UDAs.

## Risks

Command metadata identifies commands, not human intent: scripts can also use
`modify`. Existing installed Crunch differs from source and must be compared
before deployment. Live hook/config replacement requires separate inspection
and approval. A separate pressure field avoids reclassifying workload pressure
or depending on a `remaining` estimate.

## Questions

The workflow and cap direction are answered. Exact thresholds remain tentative;
validate them against a few real ranking expectations during implementation.
Reason-based exemptions remain an open product choice; do not implement the
all-postponements formula as settled policy until that choice is resolved.

## Not Doing

No feature implementation or live installation in this planning task. No
external database, full event log, historical backfill, automatic decay,
mandatory explanations, or tracking lifecycle change. Enter can select Unsure.

## Evidence

An isolated check with installed Taskwarrior 3.5.0 confirmed that numeric UDA
values 1 and 10 receive the same presence coefficient, while string LOW/HIGH
values can receive different boosts. This matches the version-matched
[configuration manual](https://taskwarrior.org/docs/man/taskrc.5/).
Taskwarrior also documents command metadata in its
[hook API](https://taskwarrior.org/docs/hooks2/); installed behavior still needs
the integration check described above.
