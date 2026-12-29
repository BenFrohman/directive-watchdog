import copy
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import watchdog as w

START = datetime(2026, 1, 5, 15, 0, tzinfo=timezone.utc)  # 09:00 Chicago
EXAMPLE_NOW = "2026-01-05T15:00:00-06:00"


def at(h):
    return (START + timedelta(hours=h)).isoformat()


def task(**kw):
    t = {"id": "t1", "title": "Finish the task", "status": "open", "created_at": at(0)}
    t.update(kw)
    return t


def blocked(**kw):
    t = task(status="blocked", blocker={
        "kind": "sign-in", "detail": "Browser is signed out",
        "action": "Sign in to X.", "since": at(0),
    })
    t.update(kw)
    return t


def run(t, h, **kw):
    kw.setdefault("quiet_hours", "off")
    return w.scan([t], START + timedelta(hours=h), **kw)


def cat(t, h, **kw):
    return run(t, h, **kw)["tasks"][0]["category"]


def cli(*args, stdin=None):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "watchdog.py")] + list(args),
        input=stdin, text=True, capture_output=True, env=env, cwd=str(ROOT))


@pytest.mark.parametrize("h,expected", [
    (0, "ok"), (2.99, "ok"), (3, "stalled"), (12, "stalled"),
])
def test_open_task_stall_boundary(h, expected):
    assert cat(task(), h) == expected


def test_progress_resets_inactivity():
    assert cat(task(last_progress_at=at(2)), 4) == "ok"
    assert cat(task(last_progress_at=at(2)), 5) == "stalled"


@pytest.mark.parametrize("status", ["done", "cancelled"])
def test_closed_tasks_are_silent(status):
    report = run(task(status=status), 100)
    assert report["tasks"][0]["category"] == "ok"
    assert w.render(report) == ""
    assert w.render(report, "instant") == ""


@pytest.mark.parametrize("kind,label", list(w.KIND_LABELS.items()))
def test_instant_alert_for_every_blocker_kind(kind, label):
    t = blocked()
    t["blocker"]["kind"] = kind
    report = run(t, 0)
    assert report["tasks"][0]["category"] == "blocked"
    assert w.render(report, "instant") == (
        "[BLOCKED] Finish the task | %s: Browser is signed out | Action: Sign in to X." % label)


def test_instant_alert_stops_after_delivery():
    assert w.render(run(blocked(reminders=[at(0)]), 1), "instant") == ""


def test_new_blocker_gets_new_instant_alert():
    t = blocked(reminders=[at(0)])
    t["blocker"]["since"] = at(1)
    report = run(t, 1)
    assert report["tasks"][0]["category"] == "blocked"
    assert "Sign in to X." in w.render(report, "instant")


def test_missed_instant_alert_is_caught_by_sweep():
    report = run(blocked(), 10)
    assert report["tasks"][0]["category"] == "stalled"
    assert "[STILL OPEN]" in w.render(report, "chat")
    assert w.render(report, "sms") == ""


@pytest.mark.parametrize("h,expected", [
    (3, "ok"), (5.99, "ok"), (6, "stalled"),
])
def test_reminder_cooldown(h, expected):
    assert cat(task(reminders=[at(0)]), h) == expected


def test_latest_reminder_controls_cooldown():
    assert cat(task(reminders=[at(4), at(0)]), 6) == "ok"
    assert cat(task(reminders=[at(4), at(0)]), 10) == "stalled"


@pytest.mark.parametrize("h,expected", [
    (5.99, "blocked"), (6, "escalate"), (20, "escalate"),
])
def test_escalation_boundary(h, expected):
    assert cat(blocked(reminders=[at(0)]), h) == expected


def test_escalation_starts_at_first_reminder():
    t = blocked(reminders=[at(1), at(4)])
    assert cat(t, 6.99) == "blocked"
    assert cat(t, 7) == "escalate"


def test_repeated_reminders_do_not_postpone_escalation():
    assert cat(blocked(reminders=[at(0), at(3), at(5.5)]), 6) == "escalate"


def test_owner_response_prevents_escalation():
    t = blocked(reminders=[at(0)], owner_response_at=at(2))
    assert cat(t, 7) == "blocked"
    assert cat(t, 8) == "stalled"
    t["reminders"].append(at(8))
    assert cat(t, 13.99) == "blocked"
    assert cat(t, 14) == "escalate"


def test_escalation_is_not_repeated():
    t = blocked(reminders=[at(0)], escalated_at=at(6))
    assert cat(t, 6) == "blocked"
    assert cat(t, 12) == "stalled"
    assert w.render(run(t, 12), "sms") == ""


def test_open_task_never_escalates_to_phone():
    assert cat(task(reminders=[at(0)]), 48) == "stalled"


def test_progress_resets_escalation_clock():
    t = blocked(reminders=[at(0)], last_progress_at=at(5))
    assert cat(t, 6) == "blocked"


def test_custom_thresholds():
    assert cat(task(), 1, stall_hours=1) == "stalled"
    assert cat(task(), 4, stall_hours=5) == "ok"
    assert cat(task(reminders=[at(0)]), 3, remind_hours=2) == "stalled"
    assert cat(blocked(reminders=[at(0)]), 2, escalate_hours=2) == "escalate"


@pytest.mark.parametrize("when,quiet", [
    ("2026-01-05T00:00:00-06:00", True),
    ("2026-01-05T08:59:59-06:00", True),
    ("2026-01-05T09:00:00-06:00", False),
    ("2026-01-05T12:00:00-06:00", False),
    ("2026-01-05T15:00:00-06:00", False),
    ("2026-01-05T18:00:00-06:00", False),
    ("2026-01-05T21:00:00-06:00", False),
    ("2026-01-05T21:00:59-06:00", False),
    ("2026-01-05T21:01:00-06:00", True),
    ("2026-07-05T14:00:00Z", False),
    ("2026-07-05T13:59:00Z", True),
])
def test_default_quiet_hours(when, quiet):
    t = blocked(created_at="2026-01-01T00:00:00Z")
    t["blocker"]["since"] = t["created_at"]
    t["reminders"] = [t["created_at"]]
    report = w.scan([t], w.parse_time(when, "now"))
    assert report["quiet"] is quiet
    assert report["tasks"][0]["category"] == "escalate"
    assert report["tasks"][0]["notify"] is (not quiet)
    assert bool(w.render(report)) is (not quiet)


def test_instant_alerts_bypass_quiet_hours():
    report = run(blocked(), 16, quiet_hours="21:01-09:00")
    assert report["quiet"] is True
    assert w.render(report) == ""
    assert w.render(report, "instant").startswith("[BLOCKED]")


def test_custom_daytime_quiet_hours_and_timezone():
    assert run(task(), 1, quiet_hours="09:30-11:00")["quiet"] is True
    assert run(task(), 2, quiet_hours="09:30-11:00")["quiet"] is False
    # 10:00 Chicago is 16:00 UTC.
    assert run(task(), 1, quiet_hours="15:00-17:00", tz_name="UTC")["quiet"] is True


@pytest.mark.parametrize("value", [0, -1, float("nan"), float("inf"), 1e30])
@pytest.mark.parametrize("name", ["stall_hours", "remind_hours", "escalate_hours"])
def test_invalid_thresholds(name, value):
    with pytest.raises(w.InputError):
        run(task(), 1, **{name: value})


@pytest.mark.parametrize("kw", [
    {"quiet_hours": "25:00-09:00"}, {"quiet_hours": "bad"},
    {"quiet_hours": "09:00-09:00"}, {"tz_name": "Mars/Olympus"}, {"tz_name": "../bad"},
])
def test_invalid_time_configuration(kw):
    with pytest.raises(w.InputError):
        run(task(), 1, **kw)


@pytest.mark.parametrize("change", [
    {"id": ""}, {"id": 3}, {"title": None}, {"status": "running"},
    {"created_at": None}, {"created_at": "2026-01-05T15:00:00"},
    {"created_at": "yesterday"}, {"last_progress_at": at(100)},
    {"last_progress_at": at(-1)}, {"reminders": "none"}, {"reminders": [None]},
    {"reminders": [5]}, {"status": "blocked"}, {"typo": True},
    {"blocker": {}},
])
def test_invalid_tasks_fail(change):
    t = task()
    t.update(change)
    with pytest.raises(w.InputError):
        run(t, 4)


@pytest.mark.parametrize("field,value", [
    ("kind", "other"), ("kind", []), ("detail", ""), ("action", None),
    ("since", None), ("extra", "x"),
])
def test_invalid_blockers_fail(field, value):
    t = blocked()
    t["blocker"][field] = value
    with pytest.raises(w.InputError):
        run(t, 1)


@pytest.mark.parametrize("tasks", [[None], [task(), task()]])
def test_invalid_task_lists(tasks):
    with pytest.raises(w.InputError):
        w.scan(tasks, START)


def test_scan_does_not_modify_input():
    ts = [blocked()]
    before = copy.deepcopy(ts)
    w.scan(ts, START)
    assert ts == before


def test_render_keeps_each_alert_on_one_line():
    t = task(title="First\nSecond\r\nThird")
    output = w.render(run(t, 4))
    assert len(output.splitlines()) == 1
    assert "First Second Third" in output


def test_example_cli():
    p = cli("scan", "--tasks", "examples/tasks.json", "--now", EXAMPLE_NOW, "--json")
    assert p.returncode == 0, p.stderr
    report = json.loads(p.stdout)
    assert {t["id"]: t["category"] for t in report["tasks"]} == {
        "write-notes": "ok", "grant-access": "blocked", "build-report": "stalled",
        "delete-posts": "escalate", "choose-format": "blocked", "archive-copy": "ok",
    }
    assert report["counts"] == {"ok": 2, "blocked": 2, "stalled": 1, "escalate": 1}

    text = cli("scan", "--tasks", "examples/tasks.json", "--now", EXAMPLE_NOW)
    assert text.returncode == 0
    assert "ok: 2, blocked: 2, stalled: 1, escalate: 1" in text.stdout

    modes = {}
    for mode in ("sweep", "instant", "chat", "sms"):
        r = cli("render", "--tasks", "examples/tasks.json", "--now", EXAMPLE_NOW, "--mode", mode)
        assert r.returncode == 0, r.stderr
        modes[mode] = r.stdout.splitlines()
    assert len(modes["sweep"]) == 2
    assert modes["sweep"] == modes["sms"] + modes["chat"]
    assert len(modes["instant"]) == 1
    assert modes["instant"][0].startswith("[BLOCKED] Update the project settings")


def test_stdin_and_list_input():
    p = cli("render", "--tasks", "-", "--now", at(3), stdin=json.dumps([task(created_at="2026-01-05T15:00:00Z")]))
    assert p.returncode == 0, p.stderr
    assert p.stdout.startswith("[STILL OPEN]")


def test_empty_input_prints_nothing():
    p = cli("render", "--tasks", "examples/empty.json", "--now", EXAMPLE_NOW)
    assert (p.returncode, p.stdout, p.stderr) == (0, "", "")


@pytest.mark.parametrize("content", ["not json", "{}", '"text"', "null"])
def test_bad_json_exits_with_error(content):
    p = cli("render", "--tasks", "-", "--now", at(3), stdin=content)
    assert p.returncode == 2
    assert p.stdout == ""
    assert "watchdog: error:" in p.stderr


def test_missing_file_and_bad_now():
    for args in (
        ("scan", "--tasks", "does-not-exist.json"),
        ("scan", "--tasks", "examples/empty.json", "--now", "bad"),
    ):
        p = cli(*args)
        assert p.returncode == 2
        assert "watchdog: error:" in p.stderr


def test_cli_leaves_task_file_unchanged():
    path = ROOT / "examples" / "tasks.json"
    before = path.read_bytes()
    assert cli("render", "--tasks", str(path), "--now", EXAMPLE_NOW).returncode == 0
    assert path.read_bytes() == before
