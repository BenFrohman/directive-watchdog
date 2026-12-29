---
name: directive-watchdog
description: Alert the owner when an AI agent task is blocked or stalled, sweep for missed directives, and escalate unanswered blockers.
---

# Directive Watchdog

Author: Benjamin Stanley Frohman (ORCID 0009-0006-7068-3718)
License: MIT
Source: https://github.com/BenFrohman/directive-watchdog

## Record every directive

When the owner asks for a task, add it to a private JSON task file with status `open`. Use the schema in the repository README. Update `last_progress_at` only when real work advances. Mark the task `done` only after checking the result. Use `cancelled` only when the owner cancels it. A blocked task stays blocked until the blocker is resolved; never drop it silently.

## Layer 1: alert at once

When a task needs a sign-in, needs a permission, has a failed step or needs the owner's decision:

1. Set `status` to `blocked` and record the blocker kind, detail, time and the single action the owner needs to take.
2. Run `watchdog render --tasks tasks.json --mode instant`.
3. Send the alert to the owner in chat immediately, including during quiet hours.
4. After successful delivery, append the delivery time to `reminders`.

## Layer 2: sweep every three hours

Set up a daily routine at 09:00, 12:00, 15:00, 18:00 and 21:00 in the owner's time zone. The CLI defaults to America/Chicago; pass `--timezone` to change it.

1. Run `watchdog scan --tasks tasks.json --json`.
2. Run `watchdog render --tasks tasks.json --mode chat`.
3. Send all chat lines together as one message to the owner. If the output is empty, send nothing.
4. Append the delivery time to each delivered task's `reminders`.

If a blocker somehow never got its instant alert, also run `--mode instant` during the sweep and send any resulting alert. If the same task appears in both instant and chat output, send it once and record one reminder.

## Layer 3: text the owner

At each sweep, and whenever another check runs, render `watchdog render --tasks tasks.json --mode sms`. A blocked task escalates when its first reminder has gone unanswered for 6 hours. Text only the owner's own linked phone, using a channel the owner has connected. Record `escalated_at` after successful delivery. If no phone channel is available, tell the owner in chat what is missing. Keep phone numbers in the delivery service, not in the task file or alerts.

Record the time in `owner_response_at` when the owner responds. When a blocker is cleared, remove the `blocker` object, set the task to `open`, and update `last_progress_at`.

## Permissions and failures

- The CLI reads files and prints text. It sends nothing and needs no credentials.
- Keep task files, credentials and private project details out of public repositories and public posts.
- Don't bypass a missing permission or perform the blocked action by another route that the owner hasn't authorized.
- If the CLI exits with code 2, fix the reported input error and rerun it. Don't treat an error as an all-clear.
- If the owner wants different thresholds, pass the same options to every scan and render command.
