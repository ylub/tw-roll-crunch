import datetime as dt
import io
import json
import unittest
import subprocess
import os
import time
import runpy
from pathlib import Path
from unittest.mock import Mock, patch

from roll_crunch import crunch_enabled, crunch_modifications, working_hours, load_crunch_work_hours
from roll_crunch import workload_summary, load_flexible_sunday_hours, load_excluded_projects, project_excluded

from hooks import crunch


NOW = dt.datetime(2026, 10, 26, 14, tzinfo=dt.timezone.utc)


class CrunchTests(unittest.TestCase):
    def setUp(self):
        zone = patch.dict(os.environ, TZ="America/Chicago")
        zone.start()
        time.tzset()
        self.addCleanup(time.tzset)
        self.addCleanup(zone.stop)

    def test_exact_thresholds_and_neighbors(self):
        now = dt.datetime(2026, 10, 26, 15, tzinfo=dt.timezone.utc)
        # Monday 10:00 to 13:00 local supplies exactly three working hours.
        for seconds, expected in ((1079, "LOW"), (1080, "MED"), (1081, "MED"),
                                  (2699, "MED"), (2700, "HIGH"), (2701, "HIGH"),
                                  (5399, "HIGH"), (5400, "CRITICAL"), (5401, "CRITICAL")):
            with self.subTest(seconds=seconds):
                self.assertEqual(crunch.crunch_level(
                    {"remaining": f"PT{seconds}S", "due": "20261026T180000Z"}, now), expected)

    def test_work_windows_and_calendar(self):
        def date(value):
            return dt.datetime.fromisoformat(value).replace(tzinfo=dt.timezone.utc)
        for start, end, expected in (
            ("2026-10-26T13:00", "2026-10-26T15:00", 1),
            ("2026-10-26T20:30", "2026-10-27T14:00", 0),
            ("2026-10-30T17:00", "2026-11-02T16:00", 1.5),
            ("2026-03-06T18:00", "2026-03-09T15:00", 1.5),
            ("2026-10-26T14:00", "2026-10-30T23:00", 29.5),
        ):
            with self.subTest(start=start, end=end):
                self.assertEqual(working_hours(date(start), date(end)), expected)
        start, end = date("2026-10-26T14:00"), date("2026-10-26T23:00")
        self.assertEqual(working_hours(start, end, calendar={start.date(): 0}), 0)
        self.assertEqual(working_hours(start, end, calendar={start.date(): .5}), 3)
        self.assertEqual(working_hours(start, end, work_hours={0: ("09:00", "16:30")}), 7.5)

    def test_pressure_is_monotonic_and_progress_has_no_bonus(self):
        due = "20261028T170000Z"
        ranks = {"LOW": 0, "MED": 1, "HIGH": 2, "CRITICAL": 3}
        values = [ranks[crunch.crunch_level({"remaining": f"PT{hours}H", "due": due}, NOW)]
                  for hours in (.25, .5, 1, 2, 4, 8, 16, 32)]
        self.assertEqual(values, sorted(values))
        task = {"remaining": "PT2H", "due": due}
        values = [ranks[crunch.crunch_level(task, NOW + dt.timedelta(hours=hours))]
                  for hours in (0, 4, 8, 12, 24, 36, 48, 60)]
        self.assertEqual(values, sorted(values))
        self.assertEqual(crunch.crunch_level(dict(task, progress=0), NOW),
                         crunch.crunch_level(dict(task, progress=100), NOW))

    def test_refresh_rejects_concurrent_task_changes(self):
        command = runpy.run_path(str(Path(__file__).resolve().parent.parent / "task_crunch"))
        task = {"uuid": "A", "id": 1, "status": "pending", "description": "Concurrent",
                "remaining": "PT1H", "due": "20200101T000000Z", "crunch": "LOW"}
        replies = [Mock(stdout=json.dumps([task])),
                   Mock(stdout=json.dumps([dict(task, due="20990101T000000Z")]))]
        with patch.dict(command["main"].__globals__,
                        load_crunch_work_hours=lambda _: None, load_calendar=lambda _: None,
                        load_flexible_sunday_hours=lambda _: 0,
                        load_excluded_projects=lambda _: (),
                        crunch_enabled=lambda _: True, run=Mock(side_effect=replies)), \
             patch("sys.stdout", new_callable=io.StringIO), \
             patch("sys.stderr", new_callable=io.StringIO) as error:
            self.assertEqual(command["main"](["--apply"]), 1)
            self.assertIn("changed during refresh", error.getvalue())
            self.assertEqual(command["main"].__globals__["run"].call_count, 2)

    def test_project_exclusions_match_hierarchy_and_clear_scores(self):
        excluded = ("oraysa.quiz.pre",)
        for project, expected in (("oraysa.quiz.pre", True), ("oraysa.quiz.pre.extra", True),
                                  ("oraysa.quiz.prepare", False), ("oraysa.quiz", False), ("", False)):
            task = {"uuid": "a", "status": "pending", "project": project, "remaining": "PT1H",
                    "due": "20200101T000000Z", "crunch": "CRITICAL", "crunch_display": "CRITICAL"}
            self.assertEqual(project_excluded(task, excluded), expected)
            self.assertEqual(crunch.crunch_level(task, NOW, excluded_projects=excluded), None if expected else "CRITICAL")
            if expected:
                self.assertEqual(crunch_modifications(task, NOW, excluded_projects=excluded), ["crunch:", "crunch_display:"])
                text = "\n".join(workload_summary([task], NOW, excluded_projects=excluded))
                self.assertIn("1 tasks omitted", text)
                self.assertIn("Overdue carried forward: 0h", text)
                self.assertIn("0 tasks missing estimates; 0 undated tasks", text)
        with patch("roll_crunch.subprocess.run", return_value=Mock(stdout="crunch.exclude.projects oraysa.quiz.pre, home,\n")):
            self.assertEqual(load_excluded_projects("task"), ("oraysa.quiz.pre", "home"))

    def test_excluded_glyph_without_estimate_or_due(self):
        task = {"project": "oraysa.quiz.pre", "crunch": "HIGH", "crunch_display": "old"}
        with patch("sys.stdin", io.StringIO(json.dumps(task))), \
             patch("sys.stdout", new_callable=io.StringIO) as output, \
             patch.object(crunch, "load_excluded_projects", return_value=("oraysa.quiz.pre",)):
            self.assertEqual(crunch.main(), 0)
        result = json.loads(output.getvalue())
        self.assertNotIn("crunch", result)
        self.assertEqual(result["crunch_display"], "")
        self.assertEqual(crunch_modifications(result, excluded_projects=("oraysa.quiz.pre",)), [])

    def test_cumulative_overload_keeps_early_shortfall_and_counts_once(self):
        tasks = [{"uuid": str(n), "status": "pending", "remaining": "PT2H",
                  "due": "20261026T170000Z"} for n in range(2)]
        text = "\n".join(workload_summary(tasks + [tasks[0]], NOW))
        self.assertIn("By 10-26 12:00: 4.00h work / 3.00h fixed", text)
        self.assertIn("OVER by 1.00h", text)
        self.assertIn("fixed margin; timing unverified", text)

    def test_overdue_waiting_and_incomplete_inputs(self):
        tasks = [
            {"uuid": "a", "status": "pending", "remaining": "PT2H", "due": "20261025T170000Z"},
            {"uuid": "b", "status": "waiting", "remaining": "PT3H", "due": "20261026T170000Z"},
            {"uuid": "c", "status": "pending", "due": "20261026T170000Z"},
            {"uuid": "d", "status": "pending", "remaining": "PT1H"},
            {"uuid": "e", "status": "completed", "remaining": "PT99H", "due": "20261026T170000Z"},
        ]
        text = "\n".join(workload_summary(tasks, NOW))
        self.assertIn("Overdue carried forward: 2h across 1 tasks", text)
        self.assertIn("5.00h work / 3.00h fixed", text)
        self.assertIn("1 tasks missing estimates; 1 undated tasks", text)

    def test_sunday_is_flexible_and_respects_calendar_and_fixed_windows(self):
        now = dt.datetime(2026, 11, 1, 15, tzinfo=dt.timezone.utc)
        tasks = [{"uuid": "a", "status": "pending", "remaining": "PT1H", "due": "20261101T170000Z"}]
        sunday = now.date()
        cases = (({}, {}, "0.00h fixed + up to 2.00h flexible: needs 1.00h"),
                 ({sunday: 0}, {}, "0.00h fixed + up to 0.00h flexible: OVER by 1.00h"),
                 ({sunday: .5}, {}, "0.00h fixed + up to 1.00h flexible: needs 1.00h"),
                 ({}, {6: ("09:00", "12:00")}, "6.00h fixed + up to 0.00h flexible"))
        for calendar, hours, expected in cases:
            with self.subTest(calendar=calendar, hours=hours):
                text = "\n".join(workload_summary(tasks, now, calendar=calendar,
                                                work_hours=hours, flexible_sunday=2))
                self.assertIn(expected, text)
                self.assertIn("timing", text)
        afternoon = now + dt.timedelta(hours=5)
        tasks[0]["due"] = "20261101T220000Z"
        text = "\n".join(workload_summary(tasks, afternoon, calendar={sunday: .5}, flexible_sunday=2))
        self.assertIn("By 11-01 16:00: 1.00h work / 0.00h fixed + up to 0.00h flexible", text)

    def test_flexible_sunday_validation(self):
        for raw in ("nan", "inf", "-1", "25", "nonsense"):
            with self.subTest(raw=raw), patch("roll_crunch.subprocess.run",
                    return_value=Mock(stdout="crunch.flex.sun " + raw)):
                with self.assertRaises(ValueError):
                    load_flexible_sunday_hours("task")
        with patch("roll_crunch.subprocess.run", return_value=Mock(stdout="crunch.flex.sun 2")):
            self.assertEqual(load_flexible_sunday_hours("task"), 2)

    def test_refresh_timeout_is_visible_even_when_quiet(self):
        command = runpy.run_path(str(Path(__file__).resolve().parent.parent / "task_crunch"))
        with patch.dict(command["main"].__globals__,
                        load_crunch_work_hours=Mock(side_effect=subprocess.TimeoutExpired("task show", 30))), \
             patch("sys.stdout", new_callable=io.StringIO) as output, \
             patch("sys.stderr", new_callable=io.StringIO) as error:
            self.assertEqual(command["main"](["--apply", "--quiet"]), 1)
        self.assertEqual(output.getvalue(), "")
        self.assertIn("timed out", error.getvalue())
        self.assertIn("0 tasks refreshed", error.getvalue())

    def test_no_work_before_future_deadline_is_critical(self):
        self.assertEqual(crunch.crunch_level(
            {"remaining": "PT10M", "due": "20261026T130000Z"},
            dt.datetime(2026, 10, 26, 12, tzinfo=dt.timezone.utc)), "CRITICAL")

    def test_crunch_work_settings_validation(self):
        for text, expected in (("", None), ("crunch.work.sun 10:00-12:00", ("10:00", "12:00")),
                               ("crunch.work.sun off", None)):
            with patch("roll_crunch.subprocess.run", return_value=subprocess.CompletedProcess([], 0, text, "")):
                self.assertEqual(load_crunch_work_hours("task").get(6), expected)
        for text in ("crunch.work.mon 15:30-09:00", "crunch.work.mon 25:00-26:00", "crunch.work.foo off"):
            with self.subTest(text=text), patch("roll_crunch.subprocess.run",
                    return_value=subprocess.CompletedProcess([], 0, text, "")):
                with self.assertRaises(ValueError):
                    load_crunch_work_hours("task")

    def test_automated_score_changes_include_decreases_and_clears(self):
        task = {"remaining": "PT4H", "due": "20990101T000000Z", "progress": 0, "crunch": "CRITICAL", "crunch_display": "old"}
        self.assertEqual(crunch_modifications(task), ["crunch:LOW", "crunch_display:" + crunch.CRUNCH_DISPLAY["LOW"]])
        self.assertEqual(task["crunch"], "CRITICAL")
        self.assertEqual(crunch_modifications({"remaining": "PT0S", "crunch": "HIGH",
                                              "crunch_display": "old"}),
                         ["crunch:", "crunch_display:"])
        self.assertEqual(crunch_modifications({}), [])

    def test_automated_scores_require_both_string_udas(self):
        for settings, expected in (
            ("", False),
            ("uda.crunch.type string", False),
            ("uda.crunch.type string\nuda.crunch_display.type numeric", False),
            ("uda.crunch.type string\nuda.crunch_display.type string", True),
        ):
            with self.subTest(settings=settings), patch(
                "roll_crunch.subprocess.run",
                return_value=subprocess.CompletedProcess([], 0, settings, ""),
            ) as run:
                self.assertEqual(crunch_enabled("task"), expected)
                self.assertIn("rc.hooks=0", run.call_args.args[0])

    def test_roll_reminder_only_for_added_or_changed_predecessor(self):
        for old, new, expected in (
            (None, {"roll": "A"}, True),
            ({}, {"roll": "A"}, True),
            ({"roll": "A"}, {"roll": "B"}, True),
            ({"roll": "A"}, {"roll": "A", "remaining": "PT1H"}, False),
            ({"roll": "A"}, {}, False),
            (None, {}, False),
        ):
            with self.subTest(old=old, new=new):
                lines = ([old] if old is not None else []) + [new]
                with patch("sys.stdin", io.StringIO("\n".join(map(json.dumps, lines)))), patch(
                    "sys.stdout", new_callable=io.StringIO
                ) as output:
                    self.assertEqual(crunch.main(), 0)
                result = output.getvalue().splitlines()
                self.assertEqual(json.loads(result[0]), crunch.update_task(new))
                self.assertEqual(len(result), 2 if expected else 1)
                if expected:
                    self.assertEqual(result[1], "Roll reminder: check whether following tasks need their roll: links updated.")

    def test_phoenix_tag_follows_duration(self):
        for fields, expected in (
            ({"phoenix": "PT90M"}, [""]),
            ({"phoenix": "PT90M", "tags": ["home", ""]}, ["home", ""]),
            ({"phoenix": "PT90M", "phoenix_count": 0}, [""]),
            ({"phoenix": "", "tags": ["home", ""]}, ["home"]),
            ({"tags": [""]}, []),
            ({"tags": ["home"]}, ["home"]),
            ({}, []),
        ):
            with self.subTest(fields=fields), patch("sys.stdin", io.StringIO(json.dumps(fields))), patch(
                "sys.stdout", new_callable=io.StringIO
            ) as output:
                self.assertEqual(crunch.main(), 0)
                task = json.loads(output.getvalue())
                self.assertEqual(task.get("tags", []), expected)
                self.assertEqual(task.get("phoenix"), fields.get("phoenix"))

    def test_levels(self):
        cases = (
            ({"remaining": "PT4H", "progress": 10, "due": "20261126T170000Z"}, "LOW"),
            ({"remaining": "PT1H", "progress": 0, "due": "20261026T203000Z"}, "MED"),
            ({"remaining": "PT5H45M", "progress": 50, "due": "20261028T170000Z"}, "HIGH"),
            ({"remaining": "PT1H", "progress": 0, "due": "20260109T000000Z"}, "CRITICAL"),
        )
        for task, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(crunch.crunch_level(task, NOW), expected)

    def test_no_score_unsets_crunch(self):
        task = {"remaining": "PT4H", "progress": 25, "crunch": "HIGH", "crunch_display": "old"}
        self.assertEqual(crunch.update_task(task, NOW), {"remaining": "PT4H", "progress": 25})

    def test_missing_remaining_unsets_crunch(self):
        task = {"crunch": "LOW", "crunch_display": "old"}
        self.assertEqual(crunch.update_task(task, NOW), {})

    def test_optional_tag_does_not_reduce_level(self):
        task = {"remaining": "PT1H", "progress": 0, "due": "20260109T000000Z", "tags": ["optional"]}
        self.assertEqual(crunch.crunch_level(task, NOW), "CRITICAL")

    def test_zero_remaining_work_has_no_crunch(self):
        self.assertIsNone(crunch.crunch_level({"remaining": "PT0S", "progress": 50}, NOW))

    def test_progress_does_not_reduce_remaining(self):
        task = {"remaining": "PT8H", "progress": 100, "due": "20261028T203000Z"}
        self.assertEqual(crunch.crunch_level(task, NOW), "HIGH")

    def test_high_display_uses_clock_alert_glyph(self):
        task = {"remaining": "PT5H45M", "progress": 50, "due": "20261028T170000Z"}
        self.assertEqual(crunch.update_task(task, NOW)["crunch_display"], "\U000f0955 HIGH")


if __name__ == "__main__":
    unittest.main()
