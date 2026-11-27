# Roll

Roll keeps the due dates of dependent tasks aligned with the work before them.
It runs as a Taskwarrior `on-exit` hook and uses only Python's standard library.

## Model

Each pending or waiting rolling task identifies one predecessor by UUID in
`roll`. Roll chooses a base date from that predecessor:

- completed predecessor: its `end` timestamp
- pending or waiting predecessor: its `due` timestamp

The task's `roll_offset` is applied to that base date. With an included calendar,
the offset counts available time; otherwise it counts elapsed time. The ordinary
relationship is:

```text
task due = predecessor base + roll_offset
```

When an ordinary task's predecessor completes, Roll applies that calculation
one final time and removes the child's `roll` and `roll_offset`. The child is
then independent, so later due-date edits remain in place. Existing links to
already-completed predecessors are released without changing the current due
date. Later tasks are calculated from that retained date in the same update.
Fixed milestones keep their links for slack calculation.

For example:

```text
A --2d--> B --4d--> C (checkpoint) --> D --> E (flexible leaf)
```

Here B follows A by two days, and C follows B by four days. C can hold an
intermediate checkpoint. E remains a flexible leaf unless you mark it as a
fixed Rock finish-line.

## Fields

### `roll`

Stores the UUID of this task's predecessor. An absent value leaves the task
outside the rolling chain.

```sh
task TASK_ID modify roll:PREDECESSOR_UUID
```

### `roll_offset`

Stores the calculated duration between a predecessor's base date and this
task's due date. When the linked task has both `remaining` and a matching
`roll.capacity.PROJECT`, Roll sets it to:

```text
without calendar: remaining hours / weekly capacity * 7 calendar days
with calendar: remaining hours / weekly capacity * 6 workdays
```

Without a calendar, Saturday and Sunday count. With an included calendar,
Roll uses six normal 8h15 workdays per week and treats the stored offset as
available time; `P1D` means one workday. Without a calendar, the value is
rounded to a 30-minute slot. The offset is recalculated after task changes.
Tasks without capacity or `remaining` keep their existing offset.

### `roll_manual`

Set `roll_manual:yes` to keep a linked task's `roll_offset` from being replaced
by capacity auto-spacing. Roll still moves its due date from the predecessor,
so this is the right choice for a once-daily task:

```sh
task TASK_ID modify roll_manual:yes roll_offset:P1D
```

Clear the override with `task TASK_ID modify roll_manual:` to return to automatic
capacity spacing. When the predecessor completes and Roll releases the link, it
also clears `roll_manual`.

### `phoenix`

Set a positive duration to create a new task with the same description when
this task completes. The new task is due after the completion time. It keeps
the project and tags, but not Roll fields or tracking session data.

The add/modify hook adds the `` tag while `phoenix` is set and removes it
when that field is cleared. Follow-up copies keep the tag only while they
have their own `phoenix` setting; the final copy loses it. Existing tasks
receive the tag when next modified.

```sh
task TASK_ID modify phoenix:PT90M phoenix_wait:yes phoenix_count:2
```

`phoenix_count:2` makes two additional copies, for three loads total. Each
copy is due 90 minutes after the previous one is completed. `phoenix_wait:yes`
hides each copy from normal task lists until its due time. Without it, each
copy is visible right away. Omit `phoenix_count` for one copy. Set
`phoenix_count:0` to stop future copies.

### `roll_at`

Use `roll_at:10:00` with `roll_offset:P1D` to schedule the next task at 10:00
on the next available local date. Finishing Tuesday at 08:21 schedules Wednesday
at 10:00, rather than Tuesday at 17:00. `P2D` counts two available dates.

```sh
task chain 2 modify roll_offset:P1D roll_at:10:00
```

The preview skips the unlinked root and retains fixed deadlines. Confirm only
after reviewing it. Use `task chain 2 modify roll_at:` to remove this mode.
It also works through `track -i` without changing the shell.

The offset must be a positive whole number of days (`P1D`, `P2D`, or `1d`).
`roll_at` requires a 24-hour `HH:MM` time. With a calendar, times must be
08:45–17:00; closed dates and half-days that cannot accommodate the requested
time are skipped. Without a calendar, every date counts and any clock time is
allowed. Local dates preserve the requested time across daylight saving changes.

Automatic capacity spacing leaves `roll_at` tasks alone. Clearing `roll_at`
restores ordinary duration-based scheduling; any `roll_manual:yes` remains
until cleared separately. Roll still releases a completed predecessor link,
retaining the newly scheduled due date and clearing the child's Roll settings.
Rock and fixed-date projections use the same rule; fixed due dates remain fixed.
Existing tasks without `roll_at` keep their prior scheduling behavior.

### `roll_fixed`

Marks a due date as fixed instead of freely rolling it.

- `checkpoint` keeps an intermediate due date fixed while the chain continues.
- `vacation` and `off` behave like `checkpoint`, with their own display markers.
- `night` behaves like `checkpoint` for a manually timed 20:00–23:00 local due date.
- `finish-line` stores a fixed finish-line milestone for the chain.

The older values `yes`, `true`, `on`, and `fixed` remain accepted as aliases
for the same finish-line behavior. New configuration should use a named
checkpoint or `finish-line`, because those values state the intent.

Any other nonempty value is rejected with a warning, and Roll leaves that task
unchanged. This prevents a typo from turning a fixed milestone into a rolling
due date.

### `roll_slack`

The label is "Schedule cushion (elapsed hours)". For a fixed task, this is the
elapsed time between projected arrival and the fixed due date. The projection
follows the whole chain and treats earlier fixed milestones as ordinary
rolling tasks instead of schedule resets.

Positive slack means the projected chain arrives early; zero means it reaches
the fixed date; negative slack means it arrives late.

Treat `roll_slack` as Roll output. Do not use it as a substitute for
`roll_offset`.

### `r_mark`

Roll writes a compact display marker for Taskwarrior reports. `󰍃 +GAP` means an
ordinary rolling child, ` finish-line` marks a fixed finish-line deadline,
and `󰩈 checkpoint`, `󰂒 vacation`, `󱁕 off`, and `󰖔 night` mark fixed checkpoints. It is
output only; edit `roll`, `roll_offset`, and `roll_fixed` instead.

## Fixed dates

A checkpoint, vacation, off, or night marker is an intermediate boundary. Roll does
not overwrite its due date. A downstream task uses that fixed due date as its
ordinary predecessor base.
Rock cannot plan backward through these boundaries. If the path also has a
fixed finish-line, `task rock FINISH_ID` reports the boundary that blocks its
plan; inspect the downstream dates with `task chain NUMBER` instead.
`vacation` and `off` do not create a no-work calendar or set `wait:`. Use an
included `roll.calendar` file for days off; see the [calendar guide](setup-and-usage.md#days-off-and-half-days). Set a checkpoint's
due date and, if needed, Taskwarrior's `wait:` date yourself. Set a night
checkpoint's local due time between 20:00 and 23:00; Roll schedules later
flexible tasks in the next work window.

A finish-line (`roll_fixed:finish-line`) is the fixed milestone at the end of a
chain. Roll keeps that due date stable and uses `roll_slack` to expose whether
the fully projected chain arrives early or late. The literal Taskwarrior value
is:

```text
roll_fixed:finish-line
```

## Rock

Rock is the deadline-facing companion to Roll. Given an active finish-line,
`task rock FINISH_ID` walks its single active predecessor path backward and
prints the required root due date. By default it is a dry run; applying the
root-date command lets ordinary Roll schedule the rest of the chain forward.

`task rock FINISH_ID --apply` runs that root-date command when the plan has no
warnings. It refuses checkpoint, missing-link, completed-path, and branch
warnings instead of changing tasks.

Rock requires a complete active path. It stops at a checkpoint and refuses to
plan through completed or missing links. If the root feeds another active
branch, Rock warns before printing the command.

### Capacity cushion

Set weekly hours in `~/.taskrc`:

```ini
roll.capacity.posek=25
roll.capacity.posek.ch=8
```

The longest dotted project match wins, so `posek.ch_12` uses `posek=25` while
`posek.ch.section` uses `posek.ch=8`. `task chain` shows each finish-line
path with `SPARE WORK HOURS` as:

```text
Without a calendar:
elapsed hours from now to deadline * weekly capacity / 168 - total path remaining

With a calendar:
available work hours from now to deadline * weekly capacity / 49.5
- total path remaining
```

Positive hours are spare project work time; negative hours mean the path
needs more work time than is available. Schedule cushion (`roll_slack`) measures
elapsed time between projected arrival and deadline, including nights and days
off. `—` means capacity or a `remaining` estimate is missing, or Rock could not
complete the backward path, including at a checkpoint. An early
checkpoint is shown as `CHECKPOINT`; one fixed after Rock's needed date is
shown as `WARN`. This value is read fresh on every view and does not move due
dates or change `R_mark`.
The estimate counts only the hours left today and before the deadline on its
final day. Calendar work windows are 08:45–17:00 on full days and 08:45–12:00
on half days. Days off contribute no work hours. After the deadline, available
work time is zero and spare work time is the negative remaining estimate.

`task chain NUMBER` shows three values:

- Time until deadline: elapsed time, including nights and days off.
- Available project work time: estimated hours within your project allocation.
- Spare work time: available project hours minus the path's remaining work.

These estimates do not subtract work from competing chains. Available project
work time requires configured weekly capacity and a complete Rock path. Spare
work time also requires a remaining estimate for each task.

## Errors and cycles

Roll refuses to guess when a schedule cannot be calculated safely. Typical
errors include a predecessor UUID that does not resolve, a predecessor without
the required `due` or `end` timestamp, an unusable predecessor status, a fixed
task without a due date, and an invalid or missing `roll_offset`.

Dependency cycles have no valid first task. Roll detects a cycle, reports the
affected tasks, and leaves their dates unchanged. Fix the dependency graph and
run Taskwarrior again.

## Example

```sh
task TASK_ID modify roll:PREDECESSOR_UUID roll_offset:2d
task CHECKPOINT_ID modify roll:PREDECESSOR_UUID roll_offset:4d roll_fixed:checkpoint
task FINISH_ID modify roll:PREDECESSOR_UUID roll_offset:2d roll_fixed:finish-line
```

After changing a predecessor's due date or completing it, run any Taskwarrior
command normally. The `on-exit` hook recalculates affected rolling tasks.

## Chain a selected list

Use `task FILTER _zshuuids` to save existing tasks, then put the
`UUID:description` lines in the order you want. `.txt` and `.md` both work.

```sh
task project:YOUR_PROJECT _zshuuids > chain.txt
task roll chain chain.txt --start 2026-09-22 --finish 2026-10-07
```

`task roll chain` makes a flexible Roll path with no fixed finish-line: every
date, including the last, can move. Its `--finish` value is only the last
task's initial date. `task rock chain` accepts the same command but locks the
last task at `--finish` as its hard finish-line.

Without a calendar, Chain spreads tasks across the requested weekdays. With an
included calendar, it spreads tasks across available dates. Chain preserves normal Taskwarrior
`depends`, and writes `remaining` as estimated work left. It previews only.
`task roll chain` makes a flexible schedule; `task rock chain` makes the final
task a hard `roll_fixed:finish-line`.

`--remaining 40m` assigns one estimate to every selected task. Omit
`--remaining` to preserve each task's existing `remaining` value; Chain refuses
to apply when any selected task has no estimate and lists all missing tasks.

Several tasks may share a date when the list is longer than the available
dates. Chain places the first task on `--start` and the last task on
`--finish`; only `task rock chain` fixes that last date as a finish-line. The
root waits until the start date. Existing final-task due time is preserved for
a fixed finish-line; flexible times are limited to the work window. Absent a
due time, Chain uses `16:00Z` without a calendar or 16:00 local with
one. A Rock finish-line may be on a day off; a flexible finish and start must
be available dates.

## Chain browser

`task chain` groups active Roll links into numbered root-to-leaf paths. It
shows root, task count, start, finish or leaf, deadline, capacity, and schedule
status. Rock finish-lines show capacity; flexible paths show `—`. Branches
appear as separate rows.

With the add/modify Crunch hook installed, adding or changing a `roll:` value
prints a reminder to check whether following tasks need their links updated.

Run `task chain NUMBER` to show every task in one path. Use `task roll show`
only when you need the individual flexible Roll links and offsets. `task chains
view` remains the original compact summary, and `task roll view` remains an
alias for `task roll show`.

### Bulk-edit one chain

```sh
task chain
task chain 3 modify roll_offset:P1D
```

The second command previews affected tasks, projected dates, and milestone slack,
then asks for confirmation in the same invocation. An explicit offset adds
`roll_manual:yes` so capacity spacing cannot replace it. Offset/manual edits skip
an unlinked root; mixed edits in that command use the same linked-task selection.
Checkpoints and finish-lines retain their due dates. Shared tasks and downstream
branches can be affected; the preview identifies shared tasks and related dates.

Other supported changes are `remaining:2h`, `project:example`, `priority:H`,
`wait:due-72h`, `scheduled:due-96h`, `+tag`, and `-tag`.
Wait and scheduled expressions are evaluated by Taskwarrior for each task when
applied; they do not stay linked to later due-date changes. Use `wait:` or
`scheduled:` to clear those dates. Apply spacing changes first, then set due-relative
wait or scheduled dates in a separate command. Use `roll_manual:` to restore
capacity-based spacing.
Rewiring, due-date edits, tracking fields, lifecycle operations, and extra flags
are rejected. Noninteractive input prints the preview without writing.

Chain numbers describe the current list. Selection is resolved once to UUIDs;
confirmation never looks up that number again. If connected tasks or configuration
change during confirmation, the edit aborts and requires a fresh preview. A number
remembered from an older listing can already refer to a different path: always
check the preview. UUID checks do not lock out other Taskwarrior processes; avoid
concurrent edits during application. A failed bulk write may be partial and is
reported without automatic rollback or retry.

Inside `track -i`, use the same `task chain 3 modify ...` command, or bare
`chain 3 modify ...` when no installed program named `chain` takes precedence.
No tracker lifecycle changes are performed. Installation/upgrade must update the
CLI's `roll_schedule.py` copy with the Roll hook.
