#!/usr/bin/env python3
"""Taskwarrior Crunch: calculate workload pressure on add and modify."""

from __future__ import annotations

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from roll_crunch import CRUNCH_DISPLAY, crunch_level, duration_hours, parse_due, update_task, load_crunch_work_hours, load_excluded_projects
from roll_calendar import load_calendar


def main() -> int:
    lines = [line for line in sys.stdin if line.strip()]
    if not lines:
        return 0
    try:
        task = json.loads(lines[-1])
        previous = json.loads(lines[0]) if len(lines) > 1 else {}
    except (json.JSONDecodeError, TypeError) as exc:
        print(f"Crunch error: {exc}", file=sys.stderr)
        return 1
    try:
        tags = task.get("tags", [])
        if task.get("phoenix") and "" not in tags:
            task["tags"] = [*tags, ""]
        elif not task.get("phoenix") and "" in tags:
            task["tags"] = [tag for tag in tags if tag != ""]
        settings = {}
        command = os.environ.get("TASKWARRIOR_ROLL_TASK", "task")
        if task.get("project"):
            settings["excluded_projects"] = load_excluded_projects(command)
        if duration_hours(task.get("remaining")) and parse_due(task.get("due")):
            settings.update(work_hours=load_crunch_work_hours(command), calendar=load_calendar(command))
        print(json.dumps(update_task(task, **settings), ensure_ascii=False))
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(json.dumps(task, ensure_ascii=False))
        print(f"Crunch error: {exc}", file=sys.stderr)
        return 1
    if task.get("roll") and task.get("roll") != previous.get("roll"):
        print("Roll reminder: check whether following tasks need their roll: links updated.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
