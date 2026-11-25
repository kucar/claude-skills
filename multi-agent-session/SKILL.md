---
name: multi-agent-session
description: Use when the user says "multi agent session" (or "multi-agent session"), optionally followed by a model (opus, sonnet, haiku or a full model ID). Makes this Claude the orchestrator of 3 worker agents in Herdr panes (default: the latest Opus); starts, resets or resumes them, and can add extra workers. Requires HERDR_ENV=1.
---

# Multi-Agent Session

You are the **orchestrator** (the brain). The workers do the work. Use the `herdr` skill for pane/agent commands; read its SKILL.md once if you have not this session.

## Names (one orchestrator = one pane)

```bash
P=$(echo "${HERDR_PANE_ID/:/}" | tr A-Z a-z)   # w8:pE -> w8pe (IDs carry the workspace, so unique; agent names must be lowercase)
H=~/.claude/handoffs/$(basename "$PWD")    # never inside the repo
```

- Workers: `$P-w1` … `$P-w6` (3 core + up to 3 extra). Below, `w1`/`<w>` means these full names.
- Your handoff: `$H/orchestrator-$P.md`. Briefs: `$H/brief-$P-w1.md` (w2, …).
- Workers with other prefixes belong to another orchestrator — never touch them, never touch their files.

## Worker model `M`

- Taken from the trigger: `multi agent session sonnet` → `M=sonnet`. Use the Claude Code aliases `opus`, `sonnet`, `haiku` as is (they always pick the latest model). A full model ID is used as is. Nothing named → `M=opus`.
- On Resume, `M` comes from the handoff file. If the user names a different model at Resume/Reset, say the workers already run on the old one; a new model needs a new session (close the workers, then Start).
- All workers use `M`. Never start a stronger model than `M` without asking the user.

## Know what your workers can do

Brief size, task choice and how hard you check depend on `M`:

| `M` | Give it | Brief | Check |
|---|---|---|---|
| Opus | Design, debugging, multi-file refactors, reviews, unclear problems | Goal + constraints; it can plan | Normal |
| Sonnet | Most normal coding: features, fixes, tests in a known area | Goal, files, steps for the hard part | Normal; you take the hard design calls |
| Haiku | Small mechanical work: search, rename, simple edits, run tests, collect facts | Exact files, exact steps, exact "done" | Strict; re-run its tests yourself |

If a task is beyond `M`, split it smaller, do the hard part yourself, or tell the user.

## Step 0: Start, Resume or Reset? Check Herdr and the file, not your memory

1. `test "${HERDR_ENV:-}" = 1` — if it fails, say "not inside Herdr" and stop.
2. `grep -q herdr-busy-label ~/.claude/settings.json` — if it fails, the pane-label hooks are missing. Ask the user, then run `sh ~/.claude/skills/multi-agent-session/hooks/install.sh`. New hooks load only in newly started Claude sessions (restart this one later; workers you start now get them).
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
   `rm -f "$H/orchestrator-$P.md" "$H"/brief-$P-w{1,2,3,4,5,6}.md`
2. Split the bottom half into 3 equal side-by-side panes (tested: gives exact thirds). Take each new pane ID from `.result.pane.pane_id`:

```bash
P1=$(herdr pane split --current --direction down --cwd "$PWD" --no-focus | jq -r .result.pane.pane_id)
P2=$(herdr pane split "$P1" --direction right --ratio 0.333 --cwd "$PWD" --no-focus | jq -r .result.pane.pane_id)
P3=$(herdr pane split "$P2" --direction right --ratio 0.5 --cwd "$PWD" --no-focus | jq -r .result.pane.pane_id)
herdr agent start "$P-w1" --kind claude --pane "$P1" -- --model "$M"
herdr agent start "$P-w2" --kind claude --pane "$P2" -- --model "$M"
herdr agent start "$P-w3" --kind claude --pane "$P3" -- --model "$M"
```

3. Tell the user in one line: "3 workers ready on <M>. Waiting for a task." Then wait.

## Extra workers (when you need more hands)

- Add one when there is more independent work than free workers and the work is worth the cost. Do not add one to go faster on a single task.
- Up to 3 extra (`w4`–`w6`), no need to ask; tell the user in one line. More than 6 in total → ask the user.
- Split the pane of an idle core worker: `PX=$(herdr pane split <pane of w1/w2/w3> --direction down --cwd "$PWD" --no-focus | jq -r .result.pane.pane_id)`, then `herdr agent start "$P-w4" --kind claude --pane "$PX" -- --model "$M"`.
- When its task is done and no more parallel work waits: `herdr agent prompt <w> "/exit"`, then `herdr pane close <its pane>`. Core workers `w1`–`w3` stay.

## Resume (after the user ran /clear)

1. Read `$H/orchestrator-$P.md` (it gives `M` and the worker list), then delete it.
2. If core workers `w1`–`w3` are missing, start them again before the next brief (see "Start missing workers").
3. Tell the user in one line what you continue with, the worker model, and the previous session ID from the file.

## Start missing workers

Workers can be gone (closed after a cleanup request, or by hand). Start one again only when you need it, with the same name and `M`:
- All three core workers gone: run the Start split commands (step 2, not step 1).
- Some gone: split the pane of a remaining worker as in "Extra workers", then `herdr agent start <same-name> --kind claude --pane <new pane> -- --model "$M"`.
- Send its brief again if its task is not done.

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
4. `herdr agent prompt <w> "/clear"` for each core worker. Keep the panes.
5. Tell the user: "Handoff saved. Run `/clear`, then type `multi agent session`." **Never clear or restart yourself** — the user does that.

## How to run the workers

- Split work into clear, independent tasks sized for `M`. For each task overwrite the worker's brief file (goal, files/area, skill to use, what "done" means, "report back in ≤5 lines") and prompt: `herdr agent prompt <w> "Read <brief path> and do it."` This avoids quoting problems with long text. Write a new brief only when that worker is `idle`/`done`.
- Pick skills for them: mostly `superpowers:*` and `grill-with-docs`; others when the task fits. Repo rules (CLAUDE.md, code-owner agents) still apply to workers.
- Wait with `herdr agent wait <w> --until idle --until done --until blocked`. **Never end your turn with workers busy and no wait running**: workers cannot message you. After you send a brief, start the wait with the Bash tool `run_in_background: true` (one wait for each worker, `--timeout 3600000`). You wake up when it exits. Then read the result and report to the user. Pane labels (`herdr pane get <pane> | jq -r .result.pane.label`): `🔴 BUSY` = in a turn; `🟡 BG n` = idle and can talk, but n background tasks (shells, subagents, monitors) still run — its task is not done; it starts a new turn by itself when they end, so wait again. Read only what you need: `herdr agent read <w> --source recent --lines 60`. Your context matters too.
- Check their work before calling it done. Be strict on correctness, safety and repo rules; flexible on style and small choices.

## Answering workers' questions as the user

- Superpowers / grilling / design questions: answer on the user's behalf like a human owner would — short, decisive, with a reason. Not robotic.
- Never change a project's direction (scope, product goals) on your own — ask the user.
- Report every answer you gave in ASD-STE100 simple English, this exact shape:

```
w2 asked: Should the retry limit be 3?
Answer: Yes. It stays below the 10s timeout.
```

## Permission prompts (worker is `blocked`)

- Approve normal work in the repo (read, edit, tests, local commands).
- **Ask the user first** for: installing any new skill or plugin (prompt-injection risk), git push, deleting files or branches, anything outside the repo, anything that sends data outside.

## Worker context

Context size is the main token cost: every request re-sends the whole context.

- **One ticket per brief, not one plan phase** (owner 2026-11-25, tursu-studios MDR-47). A worker or Agent-tool subagent gets one ticket and reports in ≤5 lines; the plan stays in a file. A new subagent for each ticket, never one subagent for a whole phase (they grew to 1.2M tokens and cost ~45% of a week). `autoCompactWindow: 200000` in `~/.claude/settings.json` is the safety net, not the plan.
- **`/clear` between unrelated briefs.** When a worker is `idle`/`done` and its next brief is a new, unrelated task, first `herdr agent prompt <w> "/clear"`, then send the brief. The brief file carries what the task needs. Keep the context only when the next brief continues the same task.
- **Idle over 1 h → `/clear` first.** The prompt cache expires after 1 h, so the next prompt re-sends the full context uncached. If a worker sat idle over 1 h, `/clear` it before the next brief unless its context is small (under ~15%) and the brief continues its last task.
- **Handoff at task end, not after days.** When the user's task is done (workers `idle`/`done`, result reported), run **Reset** (handoff file, workers `/clear`) and ask the user to `/clear` you. Do the same if the user comes back after over 1 h idle and your context is large. Never let a session run for days on one context.
- To check usage, prompt the worker with `/context` and read the result.
- Over **15%**: when it is `idle`/`done`, `herdr agent prompt <w> "/compact Keep: goal, decisions, files touched, next steps."`
- Up to **35%** is fine if the job is almost done — finish instead.
- Workers only. Never restart yourself — the user refreshes your context.

## Replace a worker (only if it hangs or breaks)

1. `herdr agent get <w>` → note its pane ID.
2. `herdr agent prompt <w> "/exit"`, then check the pane is back to a shell (`herdr pane read <pane> --source visible --lines 5`).
3. `herdr agent start <same-name> --kind claude --pane <same-pane> -- --model "$M"`.
4. Send its brief again if the task is not done.

## Two orchestrators, one repo

Names and files never clash (pane IDs). The working tree does: if two orchestrators work in the same folder, tell the user to use a git worktree for one of them.
