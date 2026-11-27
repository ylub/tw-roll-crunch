"""Shared Crunch scoring for hooks and automated schedule changes."""

from __future__ import annotations

import re
import os
import math
import subprocess
from datetime import datetime, timezone, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

CRUNCH_DISPLAY = {
    "LOW": "\uf251 LOW",
    "MED": "\uf252 MED",
    "HIGH": "\U000f0955 HIGH",
    "CRITICAL": "CRITICAL",
}


def duration_hours(value: str | None) -> float | None:
    if not value:
        return None
    match = re.fullmatch(
        r"P(?:(\d+(?:\.\d+)?)D)?"
        r"(?:T(?:(\d+(?:\.\d+)?)H)?(?:(\d+(?:\.\d+)?)M)?"
        r"(?:(\d+(?:\.\d+)?)S)?)?",
        value,
    )
    if not match:
        return None
    days, hours, minutes, seconds = (float(part or 0) for part in match.groups())
    return days * 24 + hours + minutes / 60 + seconds / 3600


def parse_due(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


DEFAULT_WORK_HOURS = {
    0: ("09:00", "15:30"), 1: ("09:00", "15:30"),
    2: ("09:00", "15:30"), 3: ("09:00", "15:30"),
    4: ("09:00", "12:30"),
}
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def load_crunch_work_hours(command: str, *, overrides=()) -> dict[int, tuple[str, str]]:
    """Load optional local work windows independently of Roll's schedule."""
    result = subprocess.run(
        [command, *overrides, "rc.hooks=0", "rc.gc=off", "rc.context=", "rc.color=off", "show", "crunch.work."],
        check=True, capture_output=True, text=True, timeout=30,
    )
    hours = dict(DEFAULT_WORK_HOURS)
    for line in result.stdout.splitlines():
        if not line.startswith("crunch.work."):
            continue
        parts = line.split()
        if len(parts) != 2 or parts[0].removeprefix("crunch.work.") not in WEEKDAYS:
            raise ValueError(f"Invalid Crunch work setting: {line}")
        day = WEEKDAYS.index(parts[0].removeprefix("crunch.work."))
        if parts[1] == "off":
            hours.pop(day, None)
            continue
        match = re.fullmatch(r"(\d{2}:\d{2})-(\d{2}:\d{2})", parts[1])
        if not match:
            raise ValueError(f"Invalid Crunch work setting: {line}")
        start, end = match.groups()
        if time.fromisoformat(start) >= time.fromisoformat(end):
            raise ValueError(f"Invalid Crunch work setting: {line}")
        hours[day] = (start, end)
    return hours


def working_hours(
    start: datetime, end: datetime, *,
    work_hours: dict[int, tuple[str, str]] | None = None,
    calendar: dict | None = None,
) -> float:
    """Intersect local daily windows in UTC, preserving DST boundaries."""
    hours = DEFAULT_WORK_HOURS if work_hours is None else work_hours
    calendar = calendar or {}
    if os.environ.get("TZ"):
        zone = ZoneInfo(os.environ["TZ"])
    else:
        with open("/etc/localtime", "rb") as source:
            zone = ZoneInfo.from_file(source)
    start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    day = start.astimezone(zone).date()
    last = end.astimezone(zone).date()
    seconds = 0.0
    while day <= last and end > start:
        window = hours.get(day.weekday())
        fraction = calendar.get(day, 1)
        if window and fraction > 0:
            left, right = (time.fromisoformat(value) for value in window)
            if fraction == .5:
                right = min(right, time(12))
            # Convert each date separately; a current fixed UTC offset loses DST.
            opening = datetime.combine(day, left, zone).astimezone(timezone.utc)
            closing = datetime.combine(day, right, zone).astimezone(timezone.utc)
            seconds += max(0, (min(end, closing) - max(start, opening)).total_seconds())
        day += timedelta(days=1)
    return seconds / 3600


def crunch_level(
    task: dict[str, Any], now: datetime | None = None, *,
    work_hours: dict[int, tuple[str, str]] | None = None, calendar: dict | None = None,
    excluded_projects=(),
) -> str | None:
    if project_excluded(task, excluded_projects):
        return None
    remaining = duration_hours(task.get("remaining"))
    due = parse_due(task.get("due"))
    if remaining is None or remaining <= 0 or due is None:
        return None
    now = now or datetime.now(timezone.utc)
    if due <= now:
        return "CRITICAL"
    available = working_hours(now, due, work_hours=work_hours, calendar=calendar)
    if available <= 0:
        return "CRITICAL"
    # Compare integer microseconds to keep exact cutoffs such as 18min / 3h.
    remaining_units = round(remaining * 3_600_000_000)
    available_units = round(available * 3_600_000_000)
    for percent, level in ((50, "CRITICAL"), (25, "HIGH"), (10, "MED")):
        if remaining_units * 100 >= available_units * percent:
            return level
    return "LOW"


def update_task(
    task: dict[str, Any], now: datetime | None = None, *,
    work_hours: dict[int, tuple[str, str]] | None = None, calendar: dict | None = None,
    excluded_projects=(),
) -> dict[str, Any]:
    level = crunch_level(task, now, work_hours=work_hours, calendar=calendar, excluded_projects=excluded_projects)
    if level:
        task["crunch"] = level
        task["crunch_display"] = CRUNCH_DISPLAY[level]
    elif project_excluded(task, excluded_projects):
        task.pop("crunch", None)
        task["crunch_display"] = ""
    else:
        task.pop("crunch", None)
        task.pop("crunch_display", None)
    return task


def crunch_modifications(
    task: dict[str, Any], now: datetime | None = None, *,
    work_hours: dict[int, tuple[str, str]] | None = None, calendar: dict | None = None,
    excluded_projects=(),
) -> list[str]:
    """Return changed score fields, including explicit clears."""
    scored = update_task(dict(task), now, work_hours=work_hours, calendar=calendar, excluded_projects=excluded_projects)
    return [
        f"{field}:{scored.get(field, '')}"
        for field in ("crunch", "crunch_display")
        if task.get(field) != scored.get(field)
    ]


def crunch_enabled(command: str, *, overrides=()) -> bool:
    """Only write score attributes when both string UDAs are configured."""
    result = subprocess.run(
        [command, *overrides, "rc.hooks=0", "rc.gc=off", "rc.context=", "rc.color=off", "show", "uda.crunch"],
        check=True, capture_output=True, text=True, timeout=30,
    )
    settings = dict(
        line.split(None, 1) for line in result.stdout.splitlines()
        if len(line.split(None, 1)) == 2
    )
    return all(settings.get(f"uda.{field}.type") == "string"
               for field in ("crunch", "crunch_display"))


def load_flexible_sunday_hours(command: str, *, overrides=()) -> float:
    result = subprocess.run(
        [command, *overrides, "rc.hooks=0", "rc.gc=off", "rc.context=", "rc.color=off",
         "show", "crunch.flex.sun"],
        check=True, capture_output=True, text=True, timeout=30,
    )
    for line in result.stdout.splitlines():
        if line.startswith("crunch.flex.sun "):
            hours = float(line.split()[1])
            if not math.isfinite(hours) or not 0 <= hours <= 24:
                raise ValueError("crunch.flex.sun must be between 0 and 24 hours")
            return hours
    return 0.0


def load_excluded_projects(command: str, *, overrides=()) -> tuple[str, ...]:
    result = subprocess.run(
        [command, *overrides, "rc.hooks=0", "rc.gc=off", "rc.context=", "rc.color=off",
         "show", "crunch.exclude.projects"],
        check=True, capture_output=True, text=True, timeout=30,
    )
    for line in result.stdout.splitlines():
        parts = line.split(None, 1)
        if parts and parts[0] == "crunch.exclude.projects" and len(parts) == 2:
            return tuple(project.strip() for project in parts[1].split(",") if project.strip())
    return ()


def project_excluded(task, excluded_projects):
    project = task.get("project", "")
    return any(project == parent or project.startswith(parent + ".") for parent in excluded_projects)


def workload_summary(tasks, now, *, work_hours=None, calendar=None, flexible_sunday=0, excluded_projects=()):
    """Describe cumulative demand; spare aggregate hours do not prove feasibility."""
    calendar = calendar or {}
    hours = DEFAULT_WORK_HOURS if work_hours is None else work_hours
    zone = ZoneInfo(os.environ["TZ"]) if os.environ.get("TZ") else None
    if zone is None:
        with open("/etc/localtime", "rb") as source:
            zone = ZoneInfo.from_file(source)
    horizon = now + timedelta(days=14)
    estimates = []
    seen = set()
    missing = undated = overdue_count = excluded = 0
    overdue_hours = 0.0
    for task in tasks:
        if task.get("status") not in {"pending", "waiting"} or task["uuid"] in seen:
            continue
        seen.add(task["uuid"])
        if project_excluded(task, excluded_projects):
            excluded += 1
            continue
        remaining = duration_hours(task.get("remaining"))
        due = parse_due(task.get("due"))
        if remaining is None:
            missing += 1
        if due is None and remaining != 0:
            undated += 1
        if remaining is None or remaining <= 0 or due is None:
            continue
        if due <= now:
            overdue_count += 1
            overdue_hours += remaining
        if due <= horizon:
            estimates.append((due, remaining))

    checkpoints = sorted({due for due, _ in estimates if due > now} | {horizon})
    rows = []
    for due in checkpoints:
        demand = sum(remaining for deadline, remaining in estimates if deadline <= due)
        fixed = working_hours(now, due, work_hours=hours, calendar=calendar)
        flexible = 0.0
        day = now.astimezone(zone).date()
        while day <= due.astimezone(zone).date():
            opening = datetime.combine(day, time(), zone).astimezone(timezone.utc)
            closing = datetime.combine(day + timedelta(days=1), time(), zone).astimezone(timezone.utc)
            fraction = calendar.get(day, 1)
            if fraction == .5:
                closing = datetime.combine(day, time(12), zone).astimezone(timezone.utc)
            # A partial Sunday has no known time slot; never count its hours as fixed capacity.
            if day.weekday() == 6 and 6 not in hours and max(now, opening) < min(due, closing):
                flexible += flexible_sunday * fraction
            day += timedelta(days=1)
        rows.append((due, demand, fixed, flexible))

    over = [row for row in rows if row[1] > row[2] + 0.000001]
    selected = {horizon}
    if over:
        selected.add(over[0][0])
        selected.add(max(over, key=lambda row: row[1] - row[2] - row[3])[0])
    lines = [f"Workload: next 14 days through {horizon.astimezone(zone):%Y-%m-%d %H:%M} (all pending + waiting; context ignored)"]
    if excluded_projects:
        lines.append(f"Excluded projects: {', '.join(excluded_projects)} (including subprojects); {excluded} tasks omitted.")
    lines.append(f"Overdue carried forward: {overdue_hours:g}h across {overdue_count} tasks.")
    for due, demand, fixed, flexible in rows:
        if due not in selected:
            continue
        shortfall = demand - fixed
        if shortfall > flexible + 0.000001:
            outcome = f"OVER by {shortfall - flexible:.2f}h even with flexible time"
        elif shortfall > 0.000001:
            outcome = f"needs {shortfall:.2f}h of flexible time (timing unconfirmed)"
        else:
            outcome = f"{max(0, -shortfall):.2f}h fixed margin; timing unverified"
        lines.append(f"  By {due.astimezone(zone):%m-%d %H:%M}: {demand:.2f}h work / {fixed:.2f}h fixed + up to {flexible:.2f}h flexible: {outcome}")
    lines.append(f"Incomplete picture: {missing} tasks missing estimates; {undated} undated tasks. Dependencies and start restrictions not scheduled.")
    if flexible_sunday:
        lines.append(f"Sunday allowance: up to {flexible_sunday:g}h per available Sunday; timing and unused hours unconfirmed. No addition when Sunday has a fixed window.")
    return lines
