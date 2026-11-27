#!/bin/sh
set -eu

root=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
command -v task >/dev/null 2>&1 || { echo "Taskwarrior not found." >&2; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "Python 3 not found." >&2; exit 1; }
python3 -c 'import sys; raise SystemExit(sys.version_info < (3, 10))' || {
    echo "Python 3.10 or newer is required." >&2
    exit 1
}
data=${TASKDATA:-$HOME/.task}
hooks=$data/hooks
bin=${TASKWARRIOR_ROLL_BIN:-$HOME/.local/bin}
mkdir -p "$hooks"
mkdir -p "$bin"

for target in on-exit-roll.py on-modify.crunch.py on-add.crunch.py; do
    [ ! -e "$hooks/$target" ] && [ ! -L "$hooks/$target" ] || {
        echo "Refusing to replace existing hook: $hooks/$target" >&2
        exit 1
    }
done

for target in roll_calendar.py roll_crunch.py; do
    [ ! -e "$data/$target" ] && [ ! -L "$data/$target" ] || {
        echo "Refusing to replace existing helper: $data/$target" >&2
        exit 1
    }
done

for target in task_roll_help task_rock task_chain task_chains task_crunch task-crunch roll_calendar.py roll_crunch.py roll_schedule.py; do
    [ ! -e "$bin/$target" ] && [ ! -L "$bin/$target" ] || {
        echo "Refusing to replace existing command: $bin/$target" >&2
        exit 1
    }
done

install -m 755 "$root/hooks/roll.py" "$hooks/on-exit-roll.py"
install -m 644 "$root/roll_calendar.py" "$data/roll_calendar.py"
install -m 644 "$root/roll_crunch.py" "$data/roll_crunch.py"
install -m 755 "$root/hooks/crunch.py" "$hooks/on-modify.crunch.py"
ln -s on-modify.crunch.py "$hooks/on-add.crunch.py"
install -m 644 "$root/hooks/roll.py" "$bin/roll_schedule.py"
install -m 755 "$root/task_roll_help" "$bin/task_roll_help"
install -m 644 "$root/roll_calendar.py" "$bin/roll_calendar.py"
install -m 644 "$root/roll_crunch.py" "$bin/roll_crunch.py"
install -m 755 "$root/task_rock" "$bin/task_rock"
install -m 755 "$root/task_chain" "$bin/task_chain"
install -m 755 "$root/task_chains" "$bin/task_chains"
install -m 755 "$root/task_crunch" "$bin/task_crunch"
ln -s task_crunch "$bin/task-crunch"

echo "Hooks installed in $hooks"
echo "Roll help installed at $bin/task_roll_help"
echo "Next, add this line to your Taskwarrior config (usually ~/.taskrc):"
echo "include $root/config/taskrc.example"
echo "Then verify the hooks with: task diagnostics"
