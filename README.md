# Directive Watchdog: GBS Playbook 23

[![CI](https://github.com/BenFrohman/directive-watchdog/actions/workflows/ci.yml/badge.svg)](https://github.com/BenFrohman/directive-watchdog/actions/workflows/ci.yml)

On December 28, 2026, five flagged X posts were queued for deletion. The X connector had no delete tool, and the browser wasn't signed in. The posts sat there all day, and I only found out when I asked about them. This watchdog makes the agent tell me about a blocker right away, check again during the day, and prepare a text message if a blocker still has no answer.

## The three layers

1. **Instant blocker alert.** As soon as a task hits a sign-in, a missing permission, a failed step or a decision, the agent renders an alert saying what is blocked and the one action needed.
2. **Scheduled sweep.** Every 3 hours, from 9 AM to 9 PM every day (9 AM, 12 PM, 3 PM, 6 PM, 9 PM), check for open or blocked tasks with at least 3 hours without progress. Skip tasks reminded within the last 6 hours. Send one line per task. If nothing is due, send nothing.
3. **Phone escalation.** If a blocker has no owner response 6 hours after its first reminder, prepare a text for the owner's phone. Later reminders don't restart that clock.

The CLI only reads a JSON file and prints results. Your agent or scheduler runs it and delivers the messages. It never sends a message, changes a task file or contacts a network service.

## Run it

Python 3.9 or newer. No third-party Python packages and no tokens are needed. Time zones come from your operating system; on a minimal system without time zone data, install the system \`tzdata\` package.

\`\`\`bash
git clone https://github.com/BenFrohman/directive-watchdog.git
cd directive-watchdog
bash examples/dry_run.sh
\`\`\`

To get the \`watchdog\` command, install this checkout:

\`\`\`bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
watchdog scan --tasks examples/tasks.json --now 2026-01-05T15:00:00-06:00
watchdog render --tasks examples/tasks.json --now 2026-01-05T15:00:00-06:00
\`\`\`

Installing needs network access or cached build tools only for the Python build backend. You can skip installation and run \`python3 scripts/watchdog.py\` wherever this README uses \`watchdog\`. The scan and render commands themselves are offline.

The example at 3 PM Chicago time gives one line per task:

\`\`\`text
Scan at 2026-01-05T15:00:00-06:00 (America/Chicago)
ok        write-notes  Write release notes
blocked   grant-access  Update the project settings
stalled   build-report  Build the weekly report
escalate  delete-posts  Delete five flagged X posts
blocked   choose-format  Export the data
ok        archive-copy  Save a local copy
ok: 2, blocked: 2, stalled: 1, escalate: 1
\`\`\`

\`\`\`text
[TEXT OWNER] Delete five flagged X posts | Sign-in needed: The X connection has no delete tool and the browser is signed out | 6h 30m without progress | Action: Sign in to X in the browser.
[STILL OPEN] Build the weekly report | No progress recorded | 6h without progress | Action: Check this task and record progress or a blocker.
\`\`\`

The example uses a fixed date and time. For your own tasks, leave out \`--now\` to use the current time.

## Task file

Use a JSON list or an object containing a \`tasks\` list. Keep your real task file private.

\`\`\`json
{
  "tasks": [
    {
      "id": "delete-posts",
      "title": "Delete five flagged X posts",
      "status": "blocked",
      "created_at": "2026-01-05T08:00:00-06:00",
      "blocker": {
        "kind": "sign-in",
        "detail": "The X connection has no delete tool and the browser is signed out",
        "action": "Sign in to X in the browser.",
        "since": "2026-01-05T08:30:00-06:00"
      },
      "reminders": ["2026-01-05T09:00:00-06:00"]
    }
  ]
}
\`\`\`

| Field | Meaning |
|---|---|
| \`id\`, \`title\` | Required. Unique identifier and a short description. |
| \`status\` | Required: \`open\`, \`blocked\`, \`done\` or \`cancelled\`. |
| \`created_at\` | Required. ISO 8601 timestamp with \`Z\` or a UTC offset. |
| \`last_progress_at\` | Optional. Time of the latest real progress; defaults to \`created_at\`. |
| \`blocker\` | Required for blocked tasks and absent for other states. Contains \`kind\` (\`sign-in\`, \`permission\`, \`failed\`, \`decision\`), \`detail\`, one \`action\`, and \`since\`. |
| \`reminders\` | Optional list of times when an instant alert or chat reminder was successfully delivered. |
| \`owner_response_at\` | Optional time of the owner's latest response. |
| \`escalated_at\` | Optional time when the phone escalation was successfully delivered. |

Record notifications only after delivery succeeds. If delivery fails, leave the record unchanged so the alert remains due, and tell the owner through another available channel.

## Classification

Each active task measures inactivity from the latest of its creation, its last progress and the start of its current blocker. Thresholds are inclusive.

| Category | Rule, checked in this order |
|---|---|
| \`ok\` | The task is done or cancelled, or it is an open task that either made recent progress or is within its reminder cooldown. |
| \`escalate\` | The task is blocked, and the first reminder after the current inactivity began and after any owner response is at least 6 hours old. It has not already been escalated for that reminder. |
| \`stalled\` | The task has had no progress for at least 3 hours, and no reminder, escalation or owner response was recorded in the last 6 hours for the current period of inactivity. |
| \`blocked\` | The task is blocked but is not due for a sweep reminder or escalation. |

Escalation takes priority over a sweep reminder, so one task produces at most one line per sweep. After an escalation is recorded, later sweeps can still send chat reminders; that escalation is not repeated unless the owner responds and a later reminder goes unanswered, or a new period of inactivity begins. An open task with no blocker gets chat reminders and does not escalate to the phone.

## Options

Both \`scan\` and \`render\` accept these options.

| Option | Default | Meaning |
|---|---|---|
| \`--tasks\` | required | JSON file, or \`-\` for standard input |
| \`--now\` | current time | Fixed scan time with a time zone |
| \`--stall-hours\` | \`3\` | Hours without progress |
| \`--remind-hours\` | \`6\` | Cooldown after a reminder or owner response |
| \`--escalate-hours\` | \`6\` | Hours before an unanswered blocker escalates |
| \`--timezone\` | \`America/Chicago\` | IANA time zone |
| \`--quiet-hours\` | \`21:01-09:00\` | Local interval, or \`off\` |

The quiet interval includes its start and excludes its end. It can cross midnight. The default starts at 21:01 so the scheduled 9 PM sweep still runs during that minute. Quiet hours hold sweep reminders and phone escalations; they don't change the reported categories. Held alerts appear at a later scan outside quiet hours if they are still due. New blocker alerts bypass quiet hours.

\`watchdog scan --json\` prints categories, counts and notification flags. \`watchdog render\` defaults to \`--mode sweep\`. Use \`--mode instant\` for newly blocked tasks, \`--mode chat\` for sweep reminders only, or \`--mode sms\` for phone escalations only. Invalid input exits with code 2 and an error on standard error, so a broken task file isn't mistaken for an empty alert list.

## Schedule

For a local cron job, set the system's cron time zone to America/Chicago and use:

\`\`\`cron
0 9,12,15,18,21 * * * cd "$HOME/directive-watchdog" && python3 scripts/watchdog.py render --tasks "$HOME/tasks.json" --mode chat
\`\`\`

Cron prints the result; connect it to an agent that delivers the alerts and records delivery times. The scan is not a scheduler by itself. Give an agent [skill/SKILL.md](skill/SKILL.md) to run the full procedure.

## Credentials and permissions

No setup is required. The tool reads no environment secrets and needs no OAuth scopes. Any delivery channel your agent uses keeps its own credentials in environment variables and follows the owner's permission rules. Send alerts only to the task owner.

## Tests

\`\`\`bash
python3 -m pip install -r requirements-dev.txt
python3 -m pytest -q
\`\`\`

95 tests cover the classification boundaries, configurable thresholds, quiet hours, daylight saving time, rendering, invalid input and the command line. GitHub Actions runs them on Python 3.9 and 3.12.

## Paper

[paper/directive-watchdog.tex](paper/directive-watchdog.tex) describes the method, the test coverage and its limits.

## Citation

If you use this repository or its paper, cite it using [CITATION.cff](CITATION.cff).

\`\`\`bibtex
@software{frohman_directive_watchdog_2026,
  author = {Frohman, Benjamin Stanley},
  title  = {Directive Watchdog: Three-Layer Monitoring for AI Agent Tasks},
  year   = {2026},
  version = {1.0.0},
  doi     = {10.5281/zenodo.25737776},
  url    = {https://github.com/BenFrohman/directive-watchdog},
  note   = {ORCID: 0009-0006-7068-3718}
}
\`\`\`

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25737775.svg)](https://doi.org/10.5281/zenodo.25737775)

Zenodo concept DOI (all versions): [10.5281/zenodo.25737775](https://doi.org/10.5281/zenodo.25737775).  
Zenodo DOI for version 1.0.0: [10.5281/zenodo.25737776](https://doi.org/10.5281/zenodo.25737776).

## License

MIT. See [LICENSE](LICENSE).
