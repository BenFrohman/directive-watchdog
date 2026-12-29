#!/usr/bin/env python3
"""Directive Watchdog: classify agent directives and render owner alerts offline.

Author: Benjamin Stanley Frohman
License: MIT
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

__version__ = "1.0.0"
CATEGORIES = ("ok", "blocked", "stalled", "escalate")
KIND_LABELS = {
    "sign-in": "Sign-in needed",
    "permission": "Permission needed",
    "failed": "Step failed",
    "decision": "Decision needed",
}
TASK_FIELDS = {
    "id", "title", "status", "created_at", "last_progress_at", "blocker",
    "reminders", "owner_response_at", "escalated_at",
}
BLOCKER_FIELDS = {"kind", "detail", "action", "since"}


class InputError(ValueError):
    """Invalid task data or configuration."""


def parse_time(value: Any, name: str) -> datetime:
    if not isinstance(value, str):
        raise InputError("%s must be an ISO 8601 timestamp with a time zone" % name)
    s = value[:-1] + "+00:00" if value.endswith("Z") else value
    if not re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", s):
        raise InputError("%s must be an ISO 8601 timestamp with a time zone" % name)
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        raise InputError("%s is not a valid ISO 8601 timestamp: %s" % (name, value))
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise InputError("%s needs a UTC offset or Z" % name)
    return dt.astimezone(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InputError("%s must be a non-empty string" % name)
    return " ".join(value.split())


def parse_clock(value: str) -> time:
    m = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", value)
    if not m:
        raise InputError("quiet hours must use HH:MM-HH:MM or 'off'")
    return time(int(m.group(1)), int(m.group(2)))


def parse_quiet(value: str) -> Optional[Tuple[time, time]]:
    if value == "off":
        return None
    parts = value.split("-")
    if len(parts) != 2:
        raise InputError("quiet hours must use HH:MM-HH:MM or 'off'")
    start, end = parse_clock(parts[0]), parse_clock(parts[1])
    if start == end:
        raise InputError("quiet hours start and end must differ; use 'off' to disable")
    return start, end


def is_quiet(now: datetime, tz: ZoneInfo, quiet: Optional[Tuple[time, time]]) -> bool:
    if quiet is None:
        return False
    clock = now.astimezone(tz).time().replace(tzinfo=None)
    start, end = quiet
    if start < end:
        return start <= clock < end
    return clock >= start or clock < end


def load_tasks(path: str) -> List[Any]:
    try:
        raw = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as e:
        raise InputError("cannot read task file: %s" % e)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise InputError("invalid JSON at line %d, column %d" % (e.lineno, e.colno))
    if isinstance(data, dict) and set(data) == {"tasks"}:
        data = data["tasks"]
    if not isinstance(data, list):
        raise InputError('task file must be a JSON list or an object with a "tasks" list')
    return data


def hours(delta: timedelta) -> float:
    return delta.total_seconds() / 3600.0


def classify(task: Any, now: datetime, stall: timedelta, cooldown: timedelta,
             escalation: timedelta) -> Dict[str, Any]:
    if not isinstance(task, dict):
        raise InputError("each task must be a JSON object")
    ident = text(task.get("id"), "task id")
    unknown = set(task) - TASK_FIELDS
    if unknown:
        raise InputError("task %s: unknown field(s): %s" % (ident, ", ".join(sorted(unknown))))
    title = text(task.get("title"), "task %s title" % ident)
    status = task.get("status")
    if status not in ("open", "blocked", "done", "cancelled"):
        raise InputError("task %s: status must be open, blocked, done or cancelled" % ident)
    created = parse_time(task.get("created_at"), "task %s created_at" % ident)

    def stamp(obj: Dict[str, Any], key: str, required: bool = False) -> Optional[datetime]:
        value = obj.get(key)
        label = "task %s %s" % (ident, key)
        if value is None:
            if required:
                raise InputError("%s is required" % label)
            return None
        dt = parse_time(value, label)
        if dt > now:
            raise InputError("%s is later than the scan time" % label)
        if dt < created:
            raise InputError("%s is earlier than created_at" % label)
        return dt

    progress = stamp(task, "last_progress_at") or created
    response = stamp(task, "owner_response_at")
    escalated = stamp(task, "escalated_at")
    raw_reminders = task.get("reminders", [])
    if not isinstance(raw_reminders, list):
        raise InputError("task %s: reminders must be a list of timestamps" % ident)
    reminders = []
    for r in raw_reminders:
        if r is None:
            raise InputError("task %s: reminders cannot contain null" % ident)
        reminders.append(stamp({"reminders": r}, "reminders", True))

    blocker = task.get("blocker")
    since = progress
    if status == "blocked":
        if not isinstance(blocker, dict):
            raise InputError("task %s: a blocked task needs a blocker object" % ident)
        unknown_b = set(blocker) - BLOCKER_FIELDS
        if unknown_b:
            raise InputError("task %s blocker: unknown field(s): %s" % (
                ident, ", ".join(sorted(unknown_b))))
        kind = blocker.get("kind")
        if not isinstance(kind, str) or kind not in KIND_LABELS:
            raise InputError("task %s blocker kind must be one of: %s" % (
                ident, ", ".join(KIND_LABELS)))
        detail = text(blocker.get("detail"), "task %s blocker detail" % ident)
        action = text(blocker.get("action"), "task %s blocker action" % ident)
        since = stamp(blocker, "since", True)
        problem = "%s: %s" % (KIND_LABELS[kind], detail)
    else:
        if blocker is not None:
            raise InputError("task %s: blocker is only allowed when status is blocked" % ident)
        kind = None
        problem = "No progress recorded"
        action = "Check this task and record progress or a blocker."

    result: Dict[str, Any] = {
        "id": ident,
        "title": title,
        "category": "ok",
        "problem": problem if status in ("open", "blocked") else "",
        "action": action if status in ("open", "blocked") else "",
        "idle_hours": 0.0,
        "instant": False,
    }
    if status in ("done", "cancelled"):
        return result

    # Only events belonging to the current blocker or period of inactivity count.
    base = max(progress, since)
    current = [r for r in reminders if r >= base]
    current_escalation = escalated if escalated is not None and escalated >= base else None

    result["idle_hours"] = round(hours(now - base), 2)
    notices = list(current)
    if current_escalation is not None:
        notices.append(current_escalation)
    if response is not None and response >= base:
        notices.append(response)

    if status == "blocked":
        result["category"] = "blocked"
        # The first alert is due until any alert for this blocker has been delivered.
        result["instant"] = not any(r >= since for r in reminders)

        unanswered = [r for r in current if response is None or r > response]
        if unanswered:
            # Later reminders do not restart the escalation clock.
            first = min(unanswered)
            already = current_escalation is not None and current_escalation >= first
            if not already and now - first >= escalation:
                result["category"] = "escalate"
                return result

    idle = now - base >= stall
    recent = any(now - n < cooldown for n in notices)
    if idle and not recent:
        result["category"] = "stalled"
    return result


def scan(tasks: List[Any], now: datetime, stall_hours: float = 3.0,
         remind_hours: float = 6.0, escalate_hours: float = 6.0,
         tz_name: str = "America/Chicago", quiet_hours: str = "21:01-09:00") -> Dict[str, Any]:
    values = []
    for name, value in (("stall-hours", stall_hours), ("remind-hours", remind_hours),
                        ("escalate-hours", escalate_hours)):
        if not math.isfinite(value) or value <= 0:
            raise InputError("--%s must be a positive finite number" % name)
        try:
            values.append(timedelta(hours=value))
        except OverflowError:
            raise InputError("--%s is too large" % name)
    try:
        tz = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        raise InputError("unknown time zone: %s" % tz_name)
    quiet = is_quiet(now, tz, parse_quiet(quiet_hours))
    results = []
    seen = set()
    for task in tasks:
        item = classify(task, now, values[0], values[1], values[2])
        if item["id"] in seen:
            raise InputError("duplicate task id: %s" % item["id"])
        seen.add(item["id"])
        due = item["category"] in ("stalled", "escalate")
        item["notify"] = bool(due and not quiet)
        results.append(item)
    return {
        "now": now.astimezone(tz).isoformat(),
        "timezone": tz_name,
        "quiet": quiet,
        "counts": {c: sum(1 for r in results if r["category"] == c) for c in CATEGORIES},
        "tasks": results,
    }


def duration(value: float) -> str:
    total_minutes = int(round(value * 60))
    h, m = divmod(total_minutes, 60)
    if h and m:
        return "%dh %dm" % (h, m)
    if h:
        return "%dh" % h
    return "%dm" % m


def line(prefix: str, item: Dict[str, Any]) -> str:
    return "[%s] %s | %s | %s without progress | Action: %s" % (
        prefix, item["title"], item["problem"], duration(item["idle_hours"]), item["action"])


def render(report: Dict[str, Any], mode: str = "sweep") -> str:
    lines = []
    tasks = report["tasks"]
    if mode == "instant":
        for item in tasks:
            if item["instant"]:
                lines.append("[BLOCKED] %s | %s | Action: %s" % (
                    item["title"], item["problem"], item["action"]))
        return "\n".join(lines)
    if mode in ("sweep", "sms"):
        for item in tasks:
            if item["notify"] and item["category"] == "escalate":
                lines.append(line("TEXT OWNER", item))
    if mode in ("sweep", "chat"):
        for item in tasks:
            if item["notify"] and item["category"] == "stalled":
                lines.append(line("STILL OPEN", item))
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="watchdog",
        description="Find blocked and stalled agent directives. Read-only; sends no messages.")
    p.add_argument("--version", action="version", version="%(prog)s " + __version__)
    sub = p.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("scan", "Classify every task as ok, blocked, stalled or escalate."),
        ("render", "Print the alerts due now. Print nothing when no alert is due."),
    ):
        s = sub.add_parser(name, help=help_text)
        s.add_argument("--tasks", required=True, help="task JSON file, or - for standard input")
        s.add_argument("--now", help="scan time as ISO 8601 with time zone (default: current time)")
        s.add_argument("--stall-hours", type=float, default=3.0,
                       help="hours without progress before a task stalls (default: 3)")
        s.add_argument("--remind-hours", type=float, default=6.0,
                       help="minimum hours between reminders (default: 6)")
        s.add_argument("--escalate-hours", type=float, default=6.0,
                       help="hours an unanswered blocker waits after its first reminder (default: 6)")
        s.add_argument("--timezone", default="America/Chicago",
                       help="IANA time zone for quiet hours (default: America/Chicago)")
        s.add_argument("--quiet-hours", default="21:01-09:00",
                       help="local quiet interval HH:MM-HH:MM, or off (default: 21:01-09:00)")
        if name == "scan":
            s.add_argument("--json", action="store_true", help="print the full report as JSON")
        else:
            s.add_argument("--mode", choices=("sweep", "instant", "chat", "sms"), default="sweep",
                           help="sweep: all due alerts; instant: new blockers; chat: reminders; "
                                "sms: phone escalations (default: sweep)")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        now = parse_time(args.now, "--now") if args.now else datetime.now(timezone.utc)
        report = scan(load_tasks(args.tasks), now, args.stall_hours, args.remind_hours,
                      args.escalate_hours, args.timezone, args.quiet_hours)
    except InputError as e:
        print("watchdog: error: %s" % e, file=sys.stderr)
        return 2
    if args.command == "render":
        output = render(report, args.mode)
        if output:
            print(output)
    elif args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print("Scan at %s (%s)%s" % (
            report["now"], report["timezone"], "; quiet hours, sweep alerts held" if report["quiet"] else ""))
        for item in report["tasks"]:
            print("%-9s %s  %s" % (item["category"], item["id"], item["title"]))
        print(", ".join("%s: %d" % (c, report["counts"][c]) for c in CATEGORIES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
