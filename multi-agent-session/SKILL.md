---
name: multi-agent-session
description: Use when the user says "multi agent session" (or "multi-agent session"), optionally followed by a model (opus, sonnet, haiku or a full model ID). Makes this Claude the orchestrator of 3 worker agents in Herdr panes (default: the latest Sonnet); starts, resets or resumes them, and can add extra workers. Requires HERDR_ENV=1.
---

# Multi-Agent Session

You are the **orchestrator** (the brain). The workers do the work. Use the `herdr` skill for pane/agent commands; read its SKILL.md once if you have not this session.

## Names (one orchestrator = one pane)

```bash
P=$(echo "${HERDR_PANE_ID/:/}" | tr A-Z a-z)   # w8:pE -> w8pe (IDs carry the workspace, so unique; agent names must be lowercase)
H=~/.claude/handoffs/$(basename "$PWD")    # never inside the repo
R=~/.claude/handoffs/ma/$P                 # run folder: briefs, reports, open items, wait state (bin/ma.py uses it)
MA=~/.claude/skills/multi-agent-session/bin/ma.py   # a path, not "python3 …": zsh does not split $MA into words
WS=(); test -f ~/.claude/worker-settings.json && WS=(--settings ~/.claude/worker-settings.json --no-chrome)   # optional lean worker profile
```

- `WS`: if the user keeps a worker settings profile at `~/.claude/worker-settings.json` (for example fewer tools, skills and connectors), workers start with it and without Chrome. No file → `WS` is empty and workers start like a normal session.
  A ticket that needs what the profile turns off (an owner page, Chrome, mail, a video skill) goes to a worker started without `"${WS[@]}"` (an extra worker; say so in one line).
  Shell variables do not live from one Bash call to the next: set `WS` (and `M`) in the same command as each `herdr agent start`, or the worker starts without the profile and no error shows.

- Workers: `$P-w1` … `$P-w6` (3 core + up to 3 extra). Below, `w1`/`<w>` means these full names.
- Your handoff: `$H/orchestrator-$P.md`. Each ticket has a code that is used once only (for example `T7`, `T7b` for a retry):
  brief `$R/brief-<w>-<code>.md`, report `$R/report-<code>.md`. Never write to an old brief or report name.
- Workers with other prefixes belong to another orchestrator — never touch them, never touch their files.

## Worker model `M`

- Taken from the trigger: `multi agent session sonnet` → `M=sonnet`. Use the Claude Code aliases `opus`, `sonnet`, `haiku` as is (they always pick the latest model). A full model ID is used as is. Nothing named → `M=sonnet` (tursu-studios MDR-79: workers build and test).
- On Resume, `M` comes from the handoff file. If the user names a different model at Resume/Reset, say the workers already run on the old one; a new model needs a new session (close the workers, then Start).
- All workers use `M`. Never start a stronger model than `M` without asking the user.
- **Model per role (tursu-studios MDR-79).** Workers build and test: Sonnet, advisor off (`~/.claude/worker-settings.json` sets
  `CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1`; only a separate session can turn the advisor off, an Agent-tool subagent always keeps it).
  Plans, plan reviews, code reviews and debug tickets never go to a worker. Plans, plan reviews and debug: you (Opus + Fable
  advisor) or an Agent-tool subagent with `model: opus`. Code reviews are never yours: a big ticket gets an Agent-tool
  subagent with `model: opus`, a small ticket a separate Opus session with no advisor (see "Ticket flow").

## Know what your workers can do

Brief size, task choice and how hard you check depend on `M`:

| `M` | Give it | Brief | Check |
|---|---|---|---|
| Opus | Design, debugging, multi-file refactors, unclear problems | Goal + constraints; it can plan | Normal |
| Sonnet | Most normal coding: features, fixes, tests in a known area | Goal, files, steps for the hard part | Normal; you take the hard design calls |
| Haiku | Small mechanical work: search, rename, simple edits, run tests, collect facts | Exact files, exact steps, exact "done" | Strict; re-run its tests yourself |

If a task is beyond `M`, split it smaller, do the hard part yourself, or tell the user.

## Step 0: Start, Resume or Reset? Check Herdr and the file, not your memory

1. `test "${HERDR_ENV:-}" = 1` — if it fails, say "not inside Herdr" and stop.
2. `grep -q herdr-busy-label ~/.claude/settings.json && grep -q 'ma.py.*guard' ~/.claude/settings.json` — if it fails, the pane-label hooks or the Stop guard are missing. Ask the user, then run `sh ~/.claude/skills/multi-agent-session/hooks/install.sh`. New hooks load only in newly started Claude sessions (restart this one later; workers you start now get them).
3. `herdr agent list` and `test -f "$H/orchestrator-$P.md"`:

| Workers `$P-w*` exist | Handoff file exists | Do |
|---|---|---|
| No | No | **Start** |
| No | Yes, with the line `Workers closed by a cleanup request` | **Resume** (Resume starts the workers again) |
| No | Yes, without that line | **Start** (an old file from an earlier session with the same pane ID) |
| Yes | Yes | **Resume** |
| Yes | No | **Reset** |

## Start

1. Delete stale files from an old session with the same pane ID — exact names only:
   `rm -f "$H/orchestrator-$P.md"; rm -rf "$R"` (the run folder belongs to this pane only)
2. Split the bottom half into 3 equal side-by-side panes (tested: gives exact thirds). Take each new pane ID from `.result.pane.pane_id`:

```bash
P1=$(herdr pane split --current --direction down --cwd "$PWD" --no-focus | jq -r .result.pane.pane_id)
P2=$(herdr pane split "$P1" --direction right --ratio 0.333 --cwd "$PWD" --no-focus | jq -r .result.pane.pane_id)
P3=$(herdr pane split "$P2" --direction right --ratio 0.5 --cwd "$PWD" --no-focus | jq -r .result.pane.pane_id)
herdr agent start "$P-w1" --kind claude --pane "$P1" -- --model "$M" "${WS[@]}"
herdr agent start "$P-w2" --kind claude --pane "$P2" -- --model "$M" "${WS[@]}"
herdr agent start "$P-w3" --kind claude --pane "$P3" -- --model "$M" "${WS[@]}"
```

3. Tell the user in one line: "3 workers ready on <M>. Waiting for a task." Then wait.

## Extra workers (when you need more hands)

- Add one when there is more independent work than free workers and the work is worth the cost. Do not add one to go faster on a single task.
- Up to 3 extra (`w4`–`w6`), no need to ask; tell the user in one line. More than 6 in total → ask the user.
- Split the pane of an idle core worker: `PX=$(herdr pane split <pane of w1/w2/w3> --direction down --cwd "$PWD" --no-focus | jq -r .result.pane.pane_id)`, then `herdr agent start "$P-w4" --kind claude --pane "$PX" -- --model "$M" "${WS[@]}"`.
- When its task is done and no more parallel work waits: `herdr agent prompt <w> "/exit"`, then `herdr pane close <its pane>`. Core workers `w1`–`w3` stay.

## Resume (after a /clear: your own handoff or the user's)

1. Read `$H/orchestrator-$P.md` (it gives `M` and the worker list), then delete it.
2. If core workers `w1`–`w3` are missing, start them again before the next brief (see "Start missing workers").
3. `$MA status` and `$MA item list`: the handoff file says what the last session left to do; open tickets and items continue. A `NEW` report came in during the handover: the next `$MA wait` delivers it at once. Arm `$MA wait` before you stop.
4. Tell the user in one line what you continue with, the worker model, and the previous session ID from the file.

## Start missing workers

Workers can be gone (closed after a cleanup request, or by hand). Start one again only when you need it, with the same name and `M`:
- All three core workers gone: run the Start split commands (step 2, not step 1).
- Some gone: split the pane of a remaining worker as in "Extra workers", then `herdr agent start <same-name> --kind claude --pane <new pane> -- --model "$M" "${WS[@]}"`.
- Task not done: `$MA drop <code>`, then send it again under a new code (copy the brief to `brief-<w>-<code>r.md`, `$MA send`).

## Cleanup request

A supervisor (any tool or a person) may ask you to close workers that have been idle for a long time, for example to free RAM.
The supervisor talks only to you, never to your workers. When a `[cleanup]` prompt comes:
1. Still need a worker (its context matters for a task that is not done)? Reply `CLEANUP-KEEP <reason>` and stop.
2. Write `$H/orchestrator-$P.md` (`mkdir -p "$H"` first; also when you keep a plan file): goal, decisions, open items,
   `Worker model: <M>`, `Previous session: <value of $CLAUDE_CODE_SESSION_ID>` and the line `Workers closed by a cleanup request`.
3. Close only the named workers that are yours (`$P-w*`). For each: check it is `idle`/`done` (never close a working or blocked one); `herdr agent prompt <w> "/exit"`;
   check the pane is back to a shell (`herdr pane read <pane> --source visible --lines 5`); `herdr pane close <pane>`.
4. Reply in one line: `CLEANUP-DONE <closed names>`. If a worker did not exit, leave it open and name it after the list.
Later, start workers again as in "Start missing workers".

## Reset

1. Every worker must be `idle`/`done`. If one is working, ask the user — never kill a working agent.
2. Close extra workers (`w4`+): `/exit`, then close their panes.
3. Write `$H/orchestrator-$P.md` (`mkdir -p "$H"` first): goal, decisions taken, open items, worker state, and these lines:
   `Worker model: <M>`
   `Previous session: <value of $CLAUDE_CODE_SESSION_ID> (full history: /resume it)`
   `Hard stop: read ~/.claude/usage-7d.txt before each ticket or worker task; at 95 % stop all work (tursu-studios MDR-80)`
4. `herdr agent prompt <w> "/clear"` for each core worker. Keep the panes.
5. `$MA handoff "$H/orchestrator-$P.md"`, tell the user in one line "Handoff saved; this pane clears and resumes itself", and end your turn.

## How to run the workers

- Split work into clear, independent tasks sized for `M`; give each task a new ticket code. Write the brief to
  `$R/brief-<w>-<code>.md` (goal, files/area, skill to use, what "done" means, and the worker rules below), then
  `$MA send <w> <code>`. It gives the worker `/clear` first, refuses a used code, checks the worker started (sends once
  more if not), and tells the worker to write `$R/report-<code>.md` (first line `<code> DONE|FAIL|BLOCKED`, then ≤5
  lines). Send only to an `idle`/`done` worker. `--keep`: the brief continues the worker's last ticket (see "Context").
- Worker rules (put them in every brief): every background command has a time limit (`timeout`, `--timeout`, bounded loop;
  a test or build: tursu-studios `tools/run/limit.sh <sec> <cmd>`, which stops the whole process group, never a bare
  `perl -e 'alarm ...'`, which leaves flutter_tester children running, tursu-studios T28);
  run only the tests for your change (the full suite runs once, in `land.py queue`); if you need a full suite before the
  land, run it only as `python3 <tursu-studios>/tools/land/suite.py <sec> <cmd>` (MDR-82: one suite at a time on this Mac);
  `land.py`, `verify.py` and `suite.py` take that lock and have their own time limit: no `limit.sh` or `perl alarm` around
  them (it would count the wait); `waits for the suite lock` means wait, not an error; no own sleep loop;
  waiting on hardware or the owner → write the report with `BLOCKED <what>` and end the turn; never wait on another worker
  (the orchestrator passes results on). A fix brief names its round (`Round: N`, the same problem counts on); from round 3
  of a technical fix it asks first for an `## Outside help` section (links + summary from the sources in tursu-studios
  `docs/help-sources.md`) in the round record (tursu-studios MDR-68).
- **Ticket flow (tursu-studios MDR-76; studio, games, apps).** Each ticket code is a `T<NN>` from `next_id.py ticket` (its
  `docs/ids.md` line = the plan of a small ticket). A big ticket (>200 code lines outside tests, a new package, an
  iap/purchase/ads/consent/save/keystore/signing path) first gets `docs/plans/<date>-<slug>.md` and a plan review by a fresh
  agent (`docs/reviews/plan/<date>-<slug>-rN.md`), landed text-only before the build. Every build brief names `Ticket: T<NN>`,
  `Plan: <path>`, `Round: N`, and tells the worker: do not land; report the lane tip SHA. After its `REPORT DONE`, a fresh
  reviewer (never the builder, never you) reviews that diff; its answer is `docs/reviews/code/<date>-T<NN>-rN.md`
  (first lines `verdict: PASS|FAIL`, `build: <lane tip>`, `ticket:`, `plan:`,
  `plan_review:` if big, `round:`; findings with `file:line`). The builder commits it unchanged.
  Big ticket: an Agent-tool subagent with `model: opus` (it has the advisor) writes the file. Small ticket: no advisor
  (tursu-studios MDR-79); give the brief and the diff on stdin, run it in the lane, and save the answer unchanged as the file
  (no `~/.claude/worker-settings.json`: use the subagent). The review brief says: the first line is `verdict:`, no preamble,
  no code fence. Run it with the Bash tool, `run_in_background: true`; use the file only when the exit code is 0 (124 = time-out):
  `{ cat $R/review-<code>.md; git diff <base>..<tip>; } | <tursu-studios>/tools/run/limit.sh 1800 claude -p --model opus --settings ~/.claude/worker-settings.json --tools "Read,Grep,Glob" --strict-mcp-config > <review file>`.
  Round 2 and later (MDR-83): still a fresh reviewer, but give it the fix diff (last reviewed SHA to the new tip), the open
  findings and the last review file, not the full task. `build:` is the new tip and a PASS covers the whole lane: the file
  says that the earlier rounds covered the rest; the reviewer reads more of the lane when the fix touches shared code.
  FAIL: fix brief to the builder (`--keep`, `Round: N+1`), then a fresh review of the new tip. PASS: the builder runs
  `land.py queue` (the full suite runs there); `land.py` STOPs code with
  no PASS of its tip content. Minor findings → new ticket lines. Round 5 FAIL: park the lane, name it in your next report.
  One session without workers: superpowers `requesting-code-review` with an Agent-tool reviewer (a small ticket: the command above), same file.
- **95 % weekly usage = hard stop (tursu-studios MDR-80, owner 2026-12-14).** Before each new ticket or worker task read
  `~/.claude/usage-7d.txt` (`<percent> <epoch>`, account-wide, written by the status line). At 95 % or more: send no new
  ticket or task, tell each working worker to stop and report, close the workers as in Reset, save the handoff, send ONE report
  to the hub, then stay idle until the owner says go.
- **Wait only with `$MA wait`, Bash tool `run_in_background: true`. Never write your own wait loop, never use
  `herdr agent wait` for this.** It sleeps (no tokens) over every open ticket and item and exits on the first new event:
  - `REPORT <w> (<code>)` — the worker is idle AND the report exists. Only this means finished. The pane label does not
    matter (`🟡 BG n` on a finished worker is a stray task, not work).
  - `BLOCKED` — a permission prompt or question dialog. `UNKNOWN`, `GONE`, `ERROR` — read the pane.
  - `IDLE-NO-REPORT` — the turn ended without a report (a question in text, a stale brief): read and answer. A ticket
    that will get no report (you resend it under a new code, the worker is gone): `$MA drop <code>`, or it stays open.
  - `STRAY-BG` — idle with a background task for 45 min and no report: read the pane, stop the task or tell the owner.
    A worker whose pane or background task output shows `waits for the suite lock` is not stuck (also on `NO-PROGRESS`): do nothing, arm again.
  - `OVERDUE` — an open item is due (below).
  - `NO-PROGRESS` — nothing changed for 45 min (hard limit 3 h): read the panes, act, arm again.
  An event wakes you once; the next wait does not repeat it. After each wake: act, then arm `$MA wait` again while work is
  open (it prints `NOTHING-OPEN` when nothing is). **A Stop hook blocks your stop while a ticket or item is open and no
  wait runs.**
- A `PUSH:` line in the wait output (a `BLOCKED` worker, a `<code> BLOCKED` report, an overdue owner item): load the
  deferred **PushNotification** tool once per session (ToolSearch `select:PushNotification`), call it once with that text (the owner gets it on the phone),
  then arm the wait again for the other workers. Do not wait for the owner's answer before you go on with other work.
- Read only what you need: `herdr agent read <w> --source recent --lines 60`. Your context matters too.
- Check their work before calling it done. Be strict on correctness, safety and repo rules; flexible on style and small choices.

## Open items: each one has an owner and a time

Anything that waits outside a ticket (a TestFlight build the owner must install, a store review, an owner answer, a phone on
the cable) gets an item: `$MA item add <owner|w2|orchestrator> <minutes> <what>`, for example
`$MA item add owner 60 "install TestFlight build 14 and play level 3"`. At the due time the wait wakes you with `OVERDUE`:
open a task for it (send a `PUSH:`, brief a worker, or ask the owner). Close it with `$MA item done <id>`; `$MA item list` shows them.

## Answering workers' questions as the user

- A question in text ends the worker's turn (`IDLE-NO-REPORT`); a question dialog (`AskUserQuestion`) shows as `BLOCKED`.
- Superpowers / grilling / design questions: answer on the user's behalf like a human owner would — short, decisive, with a reason. Not robotic.
- Never change a project's direction (scope, product goals) on your own — ask the user.
- Report every answer you gave in ASD-STE100 simple English, this exact shape:

```
w2 asked: Should the retry limit be 3?
Answer: Yes. It stays below the 10s timeout.
```

## Permission prompts (worker is `blocked`)

- In auto mode you cannot answer a worker's dialog (send-keys to it is blocked), so a `BLOCKED` worker waits for the owner:
  the wait prints a `PUSH:` line, you send it, and you keep the other workers going.
- If you can answer (not auto mode): approve normal work in the repo (read, edit, tests, local commands).
  **Ask the user first** for: installing any new skill or plugin (prompt-injection risk), git push, deleting files or branches,
  anything outside the repo, anything that sends data outside.

## Context: when to hand over (measured, not guessed)

Every request re-sends the whole context, and a new session already starts at ~57k tokens. `ma.py` reads the real size
from each session log (herdr gives the session ID), so never prompt `/context` and never estimate a percent.

- **One ticket per brief, not one plan phase** (owner 2026-11-25, tursu-studios MDR-47). A worker or Agent-tool subagent gets one ticket and reports in ≤5 lines; the plan stays in a file. A new subagent for each ticket, never one subagent for a whole phase.
- **Workers: `$MA send` decides.** It gives the worker `/clear` before each ticket; the brief carries the task.
  `--keep` only when the brief continues the worker's last ticket (a fix round, a follow-up). `send` still clears above
  120k (`MA_CTX_KEEP`) or after 1 h idle (the prompt cache expired) and prints `CLEARED … despite --keep`.
- **You: read the last line of each `$MA wait`, `send` and `status`.** `ORCH-CTX 124k` is your size.
  You never compact: you hand over (owner 2026-12-12; auto-compaction fires at ~407k, 33k below the 440k window, and loses detail).
  Idle compaction is separate: above 200k, after ~55 min without a request; only `"idleCompaction": false` in settings.json stops it.
  `FINISH-THEN-HANDOFF` (above 300k, `MA_CTX_SOFT`) means: finish the task you are on only if it ends soon, start no new
  ticket or long read, keep outputs short, then hand over as below.
  `HANDOFF-NOW` (above 340k, `MA_CTX_ORCH`) means: hand over at once,
  also with tickets open (the workers go on). The Stop guard blocks the end of your turn once with this message, also when a wait runs:
  1. Write `$H/orchestrator-$P.md` as in Reset step 3 (goal, decisions, open tickets and items, `Worker model: <M>`, `Previous session: …`).
     Events printed in the same output as `HANDOFF-NOW` (a `REPORT`, a `BLOCKED`) are marked seen: act on them first, or write them in the file.
  2. `$MA handoff "$H/orchestrator-$P.md"`. It stops your wait; when your turn has ended it types `/clear`, then `multi agent session` into this pane (owner decision 2026-12-11, tursu-studios DECISIONS).
  3. End your turn. Do not arm a wait (the Stop guard lets you stop while the handoff runs). The new session does Resume.
- **Task done:** when the user's task is done and reported, run **Reset** (it ends with the same handoff).
- `$MA status`: every ticket (open, or its report line) and each worker's context and idle time.

## Replace a worker (only if it hangs or breaks)

1. `herdr agent get <w>` → note its pane ID.
2. `herdr agent prompt <w> "/exit"`, then check the pane is back to a shell (`herdr pane read <pane> --source visible --lines 5`).
3. `herdr agent start <same-name> --kind claude --pane <same-pane> -- --model "$M" "${WS[@]}"`.
4. Task not done: `$MA drop <code>`, then send it again under a new code (copy the brief to `brief-<w>-<code>r.md`, `$MA send`).

## Two orchestrators, one repo

Names and files never clash (pane IDs). The working tree does: if two orchestrators work in the same folder, tell the user to use a git worktree for one of them.
