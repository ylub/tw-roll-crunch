# Crunch priority pressure

Crunch answers: **How strongly should I prioritize this task, given its deadline
and remaining work?** It measures each task separately, not whether your combined
workload fits.

## Inputs

- `remaining`: your current estimate of work left. Enter minutes as `30min` or
  `PT30M`, hours as `18h`, or days as `2d`. A duration day is 24 hours, not a workday.
  Update this estimate after work sessions. Taskwarrior 3.5 interprets `30m` as
  months, so do not use that shorthand for direct Taskwarrior input.
- `due`: the task's deadline, including its time of day.
- `progress`: optional information; it does not change Crunch or reduce `remaining`.

```sh
task TASK_ID modify remaining:18h progress:25
```

## Calculation

**Pressure = remaining hours / working hours between now and due.**

| Pressure | Crunch |
|---|---|
| Under 10% | LOW |
| 10% to under 25% | MED |
| 25% to under 50% | HIGH |
| 50% or more | CRITICAL |

For example, three remaining hours with twelve working hours before the deadline
is 25%, or `HIGH`. These thresholds are priority cues, not a guarantee of failure
or success. `CRITICAL` starts before the task consumes all available time.

An overdue task with work left is `CRITICAL`. So is a future deadline with no
working time available before it. Zero remaining work, a missing/invalid estimate,
or a missing/invalid deadline clears both Crunch fields. A preview explains
missing inputs. There are no starting, progress, or easy-task bonuses.

## Working hours

Exclude projects from both individual Crunch scores and cumulative workload:

```ini
crunch.exclude.projects=oraysa.quiz.pre,personal
```

Use a comma-separated list of exact project names. Each entry also excludes
its dotted subprojects: `oraysa.quiz.pre.extra` matches `oraysa.quiz.pre`, but
`oraysa.quiz.prepare` does not. No wildcard syntax is needed. Omit or clear
the setting to include all projects again.

`task ready` or `task-crunch --apply` clears the urgency-bearing `crunch` score
and sets `crunch_display` to `` only on excluded pending and waiting tasks.
This marker also appears without an estimate or deadline. Add/modify hooks and automatic Roll/chain
scoring honor the same rule. Excluded work contributes neither estimated hours
nor missing-input counts to the workload summary. Preview explains exclusions.
Task deadlines, dependencies, and ordinary Taskwarrior due urgency remain active.

Default windows use the computer's local time zone, including daylight saving:

- Monday through Thursday: 09:00–15:30.
- Friday: 09:00–12:30.
- Saturday and Sunday: off.

Override individual weekdays in Taskwarrior configuration:

```ini
crunch.work.mon=09:00-16:30
crunch.work.sun=10:00-12:00
crunch.work.sat=off
```

Supported suffixes are `mon`, `tue`, `wed`, `thu`, `fri`, `sat`, and `sun`.
Windows must use `HH:MM-HH:MM`, ending later on the same day. A weekday not
configured keeps its default. Invalid settings block scoring with an error.

Crunch respects the existing `roll.calendar.DATE` and date-range settings:
`0` removes that day's window, `0.5` caps it at local noon, and `1` keeps the
configured window. This does not change Roll's 08:45–17:00 schedule or make an
unconfigured weekend available. Working windows do not subtract breaks,
meetings, competing tasks, or account for motivation. Timewarrior is not read
by the calculator.

## Preview and refresh

```sh
task_crunch            # fresh scores; no task writes
task_crunch --apply   # refresh saved Crunch fields on pending tasks
task-crunch           # equivalent installed command
task-crunch --summary # cumulative demand versus capacity through upcoming deadlines
```

Run the executable directly; wrapping it in a Taskwarrior `execute` alias can
run Taskwarrior exit hooks outside the command. Both modes ignore the current
Taskwarrior context and disable hooks and
garbage collection. Preview shows saved and fresh levels, local due dates, estimated work versus
available hours, and calculation time. `--apply` requires both string UDAs and
writes only changed `crunch` / `crunch_display` values, using durable UUIDs.
It checks each task for changes before writing and stops on a mismatch or error;
a failed refresh may be partial. Normal Taskwarrior modification metadata is
updated. Task dates, estimates, dependencies, and tracking fields are untouched.

Adding or modifying a task recalculates its saved score. Roll and chain building
also refresh scores when they change dates or estimates with hooks disabled.
They all use this same calculator and calendar/work-hour settings. Automated
writes require both score UDAs to be configured as strings.

Saved levels do not update just because time passes. Run `task_crunch` for a
fresh view; use `--apply` to update the levels used by ordinary reports and
urgency sorting. If your configuration assigns urgency weights to Crunch levels,
those weights are unchanged by this calculation.

The `time` / `ttt` Taskwarrior wrapper refreshes scores automatically before
`task ready`, including filtered ready reports. It uses the same calculator
through `task_crunch --apply --summary`, then displays the ordinary ready report
with your filters and context preserved. The refresh itself covers all pending
tasks. Failure stops the report with an error; successful refreshes show a compact workload summary.
Other reports and abbreviated command names do not trigger a refresh.
Each Taskwarrior subprocess has a 30-second timeout. A failure can leave a
partial refresh; rerun after resolving the error.

`task-crunch` and `task_crunch` now use the same installed executable. Older
standalone `task-crunch` scripts used a different formula and ran hooks during
updates. Back up that script before replacing it with the new command link.

## Combined workload

The summary checks every distinct deadline in the next 14 days and the end of
that period. At each checkpoint it sums estimated work due by then, including
overdue work. It includes pending and waiting tasks once per UUID, regardless
of report filters. It shows the earliest checkpoint needing more than fixed
capacity, the largest shortfall after flexible capacity, and the 14-day total.
Waiting tasks contribute demand but their saved scores are not refreshed.

Demand above fixed plus flexible capacity is marked `OVER`. Demand that fits
only with flexible hours is marked as needing flexible time, with timing
unconfirmed. Spare fixed capacity is a margin, not a promise of feasibility:
dependencies, start restrictions, interruptions, and estimate errors remain.
Missing estimates and undated unfinished work are reported separately. These
counts can overlap; unknown work is never treated as proof that everything fits.

For unscheduled Sunday capacity, set:

```ini
crunch.flex.sun=2
```

This adds up to two tentative hours per Sunday overlapping a checkpoint's
interval. It never creates a fixed work window or changes individual scores.
Sunday deadlines and a Sunday already in progress retain unconfirmed timing
and unused hours. Calendar closures remove the allowance; half days halve it
and allow it only before noon. A fixed `crunch.work.sun` window replaces the
flexible allowance, preventing double counting. Omit the setting for zero
flexible hours. Values must be finite numbers from 0 through 24.

`--summary` shows only this summary. Plain preview shows it above individual
scores. `--apply --quiet` remains silent and refreshes pending scores only.
