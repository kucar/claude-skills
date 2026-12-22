#!/usr/bin/env python3
"""Fake-worker test of bin/ma.py (studio MDR-59). Run: python3 ~/.claude/skills/multi-agent-session/tests/test_ma.py
3 fake workers (tests/fake_worker.sh) on a fake herdr (tests/fakeherdr.py) replay the wait faults of the custom-dice
RCA (F7 incidents A-I). The skill counts as working only when this passes."""
import json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path

T = Path(__file__).resolve().parent
MA_PY = T.parent / "bin/ma.py"
P = "tp1"
STRAY, QUIET = 1.5, 2.5


class MA(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.R, self.F = d / "run", d / "fake"
        self.R.mkdir(), (self.F / "agents").mkdir(parents=True)
        fh = d / "herdr"
        fh.write_text(f"#!/bin/sh\nexec python3 '{T / 'fakeherdr.py'}' \"$@\"\n")
        fh.chmod(0o755)
        self.env = {**os.environ, "HERDR": str(fh), "FAKE": str(self.F), "MA_DIR": str(self.R), "HERDR_ENV": "1",
                    "HERDR_PANE_ID": "t:p1", "MA_POLL": "0.1", "MA_STRAY": str(STRAY), "MA_QUIET": str(QUIET),
                    "MA_MAX": "20", "MA_SEND_WAIT": "1", "MA_PROJECTS": str(d / "projects"), "CLAUDE_CODE_SESSION_ID": "",
                    "MA_CTX_KEEP": "100000", "MA_CTX_SOFT": "120000", "MA_CTX_ORCH": "150000"}
        (d / "projects/proj").mkdir(parents=True)
        self.projects = d / "projects/proj"
        for i in (1, 2, 3):
            self.agent(f"w{i}", "idle")
        self.procs = []

    def tearDown(self):
        for p in self.procs:
            p.kill()
            p.wait()
        self.tmp.cleanup()

    def agent(self, w, status, label=""):
        (self.F / "agents" / f"{P}-{w}.json").write_text(json.dumps({
            "agent": "claude", "agent_status": status, "name": f"{P}-{w}", "pane_id": f"t:p{w}", "state_change_seq": 1,
            "label": label, "agent_session": {"value": f"sid-{w}"}}))

    def log(self, sid, tokens, age=0, compact_to=None, advisor=False):  # a Claude session log whose last call carried `tokens`
        f = self.projects / f"{sid}.jsonl"
        u = {"input_tokens": 5, "cache_read_input_tokens": tokens - 5}
        if advisor:  # an advisor call: the top-level sum also counts the advisor's uncached copy of the transcript
            u = {"input_tokens": tokens + 4, "cache_read_input_tokens": tokens - 4, "iterations": [
                {"type": "message", "input_tokens": 2, "cache_read_input_tokens": tokens - 4},
                {"type": "advisor_message", "input_tokens": tokens},
                {"type": "message", "input_tokens": 2, "cache_read_input_tokens": tokens - 2}]}
        rows = [{"type": "assistant", "message": {"usage": u}}]
        if compact_to is not None:
            rows.append({"type": "system", "subtype": "compact_boundary", "compactMetadata": {"postTokens": compact_to}})
        f.write_text("not json\n" + "".join(json.dumps(r) + "\n" for r in rows))
        os.utime(f, (time.time() - age, time.time() - age))

    def orchestrator(self, status="working"):  # this pane (HERDR_PANE_ID t:p1) as herdr shows it
        (self.F / "agents" / "orch.json").write_text(json.dumps({
            "agent": "claude", "agent_status": status, "name": "orch", "pane_id": "t:p1", "state_change_seq": 1,
            "agent_session": {"value": "sid-orch"}}))

    def worker(self, w, *steps):  # a fake worker runs in the background
        self.procs.append(subprocess.Popen(["sh", str(T / "fake_worker.sh"), f"{P}-{w}", *steps], env=self.env))

    def ma(self, *a, stdin="{}", env=None):
        t = time.time()
        r = subprocess.run([sys.executable, str(MA_PY), *a], env={**self.env, **(env or {})}, input=stdin,
                           capture_output=True, text=True, timeout=30)
        return r.stdout.strip(), time.time() - t, r.returncode

    def ticket(self, code, w):  # an open ticket, as `send` leaves it
        with open(self.R / "sent", "a") as f:
            f.write(f"{code} {P}-{w} 0\n")

    # --- send: codes are never reused; a lost prompt is sent once more (incidents F, I) ---
    def test_send_unique_codes_and_lost_prompt(self):
        (self.R / f"brief-{P}-w1-T1.md").write_text("do T1")
        out, _, rc = self.ma("send", "w1", "T1")
        self.assertEqual((out, rc), (f"SENT T1 to {P}-w1", 0))
        self.assertIn("do ticket T1", (self.F / "prompts.log").read_text())
        (self.R / f"brief-{P}-w2-T1.md").write_text("same code again")
        self.agent("w1", "idle")
        for w in ("w1", "w2"):
            out, _, rc = self.ma("send", w, "T1")
            self.assertIn("already used", out)
            self.assertEqual(rc, 1)
        out, _, rc = self.ma("send", "w3", "T9")
        self.assertIn("write", out)  # no brief file, no send
        (self.R / f"brief-{P}-w2-T2.md").write_text("do T2")
        (self.F / "agents" / f"{P}-w2.drop").touch()  # the first prompt is lost
        out, _, rc = self.ma("send", "w2", "T2")
        self.assertEqual((out, rc), (f"SENT T2 to {P}-w2", 0))
        self.assertEqual((self.F / "prompts.log").read_text().count(f"{P}-w2\t"), 2)
        self.agent("w3", "working")
        (self.R / f"brief-{P}-w3-T3.md").write_text("do T3")
        out, _, _ = self.ma("send", "w3", "T3")
        self.assertIn("only to an idle worker", out)

    # --- F: wait for ANY worker, not all ---
    def test_wakes_on_first_finished_worker(self):
        for i in (1, 2, 3):
            self.agent(f"w{i}", "working")
            self.ticket(f"T{i}", f"w{i}")
        self.worker("w1", "t=0.4", "r=T1:DONE", "s=idle")
        out, dt, _ = self.ma("wait")
        self.assertEqual(out, f"REPORT {P}-w1 (T1): T1 DONE")
        self.assertLess(dt, 1.5)

    # --- D, B: an idle worker with a report is done, whatever its BG label says ---
    def test_finished_worker_with_bg_label_is_done(self):
        self.agent("w1", "idle", "🟡 BG 1")
        self.ticket("T1", "w1")
        (self.R / "report-T1.md").write_text("T1 DONE\n")
        out, dt, _ = self.ma("wait")
        self.assertEqual(out, f"REPORT {P}-w1 (T1): T1 DONE")
        self.assertLess(dt, 1)

    # --- C3: a report written while the worker still works is not the end ---
    def test_interim_report_waits_for_idle(self):
        self.agent("w1", "working")
        self.ticket("T1", "w1")
        (self.R / "report-T1.md").write_text("T1 BLOCKED interim\n")
        self.worker("w1", "t=1", "r=T1:DONE", "s=idle")
        out, dt, _ = self.ma("wait")
        self.assertEqual(out, f"REPORT {P}-w1 (T1): T1 DONE")
        self.assertGreaterEqual(dt, 0.9)

    # --- A, G: idle with a background task and no report: wake after STRAY, not before; then no re-wake ---
    def test_stray_background_task(self):
        self.agent("w2", "idle", "🟡 BG 1")
        self.ticket("T2", "w2")
        out, dt, _ = self.ma("wait")
        self.assertTrue(out.startswith(f"STRAY-BG {P}-w2 (T2)"), out)
        self.assertGreaterEqual(dt, STRAY)
        out, dt, _ = self.ma("wait")  # re-armed: the same stray state does not wake again
        self.assertTrue(out.startswith("NO-PROGRESS"), out)
        self.assertGreaterEqual(dt, QUIET - 0.2)

    def test_stray_default(self):
        env = {k: v for k, v in self.env.items() if k != "MA_STRAY"}
        code = f"import runpy; print(runpy.run_path({str(MA_PY)!r})['STRAY'])"
        out = subprocess.run([sys.executable, "-B", "-c", code], env=env, capture_output=True, text=True, check=True).stdout
        self.assertEqual(float(out), 2700)

    def test_stray_wins_a_tie_with_quiet(self):  # the defaults are equal (2700 s): STRAY-BG must still fire
        self.env["MA_STRAY"] = str(QUIET)
        self.agent("w2", "idle", "🟡 BG 1")
        self.ticket("T2", "w2")
        out, _, _ = self.ma("wait")
        self.assertTrue(out.startswith(f"STRAY-BG {P}-w2"), out)

    def test_stray_age_survives_rearm(self):  # a wait stopped early does not reset the stray clock
        self.agent("w2", "idle", "🟡 BG 1")
        self.ticket("T2", "w2")
        self.ticket("T1", "w1")
        self.agent("w1", "working")
        self.worker("w1", "t=1", "s=idle")  # wakes the first wait (IDLE-NO-REPORT) before STRAY
        out, _, _ = self.ma("wait")
        self.assertTrue(out.startswith(f"IDLE-NO-REPORT {P}-w1"), out)
        out, dt, _ = self.ma("wait")
        self.assertTrue(out.startswith(f"STRAY-BG {P}-w2"), out)
        self.assertLess(dt, STRAY - 0.5)

    # --- C, E: a worker waits on a permission prompt: wake + one PUSH; re-arm does not repeat it ---
    def test_blocked_worker_one_push(self):
        for i in (1, 2):
            self.agent(f"w{i}", "working")
            self.ticket(f"T{i}", f"w{i}")
        self.worker("w2", "t=0.3", "s=blocked")
        out, dt, _ = self.ma("wait")
        self.assertEqual(out.splitlines(), [f"BLOCKED {P}-w2 (T2): a permission prompt or question waits",
                                            f"PUSH: BLOCKED {P}-w2 (T2): a permission prompt or question waits"])
        self.assertLess(dt, 1.5)
        self.worker("w1", "t=0.8", "r=T1:DONE", "s=idle")
        out, _, _ = self.ma("wait")  # same block: no new wake, no second PUSH
        self.assertEqual(out, f"REPORT {P}-w1 (T1): T1 DONE")
        self.worker("w2", "s=working", "t=0.3", "s=blocked")  # a new block later: one new PUSH
        out, _, _ = self.ma("wait")
        self.assertEqual(out.count("PUSH:"), 1)

    # --- I, F: the worker ends its turn with no report (stale brief, a question in text) ---
    def test_idle_without_report(self):
        self.agent("w3", "working")
        self.ticket("T3", "w3")
        self.worker("w3", "t=0.3", "s=idle")
        out, dt, _ = self.ma("wait")
        self.assertEqual(out, f"IDLE-NO-REPORT {P}-w3 (T3): its turn ended with no report-T3.md")
        self.assertLess(dt, 1.5)

    # --- a ticket resent under a new code: drop the old one, or it stays open forever ---
    def test_drop_and_resend(self):
        self.agent("w1", "working")
        self.ticket("T1", "w1")
        self.worker("w1", "t=0.2", "s=idle")
        self.assertTrue(self.ma("wait")[0].startswith(f"IDLE-NO-REPORT {P}-w1 (T1)"))
        self.assertEqual(self.ma("drop", "T1")[0], "DROPPED T1")
        self.assertIn("not an open ticket", self.ma("drop", "T1")[0])
        (self.R / f"brief-{P}-w1-T1r.md").write_text("again")
        self.assertEqual(self.ma("send", "w1", "T1r")[0], f"SENT T1r to {P}-w1")
        self.worker("w1", "t=0.2", "r=T1r:DONE", "s=idle")
        self.assertEqual(self.ma("wait")[0], f"REPORT {P}-w1 (T1r): T1r DONE")
        self.assertEqual(self.ma("wait")[0], "NOTHING-OPEN: no open ticket or item")
        self.assertEqual(self.ma("guard")[0], "")

    # --- A: a worker waits on hardware or the owner and says so in its report: one PUSH ---
    def test_blocked_report_pushes(self):
        self.ticket("T4", "w1")
        (self.R / "report-T4.md").write_text("T4 BLOCKED Redmi not on USB\n")
        self.assertEqual(self.ma("wait")[0].splitlines(), [f"REPORT {P}-w1 (T4): T4 BLOCKED Redmi not on USB",
                                                           f"PUSH: REPORT {P}-w1 (T4): T4 BLOCKED Redmi not on USB"])

    # --- G: a hung script, nothing changes: NO-PROGRESS at the limit, not before ---
    def test_hung_worker_no_progress(self):
        self.agent("w1", "working")
        self.ticket("T1", "w1")
        out, dt, _ = self.ma("wait")
        self.assertTrue(out.startswith("NO-PROGRESS"), out)
        self.assertIn(f"{P}-w1 working", out)
        self.assertGreaterEqual(dt, QUIET - 0.2)
        self.assertLess(dt, QUIET + 2)

    # --- H: the worker finished before the wait started ---
    def test_finished_before_wait(self):
        self.ticket("T1", "w1")
        (self.R / "report-T1.md").write_text("T1 FAIL tests red\n")
        out, dt, _ = self.ma("wait")
        self.assertEqual(out, f"REPORT {P}-w1 (T1): T1 FAIL tests red")
        out, _, _ = self.ma("wait")
        self.assertEqual(out, "NOTHING-OPEN: no open ticket or item")

    def test_gone_worker_and_herdr_down(self):
        self.ticket("T1", "w1")
        self.worker("w1", "gone")
        self.procs[-1].wait()
        out, _, _ = self.ma("wait")
        self.assertTrue(out.startswith(f"GONE {P}-w1"), out)
        self.ticket("T2", "w2")
        out, dt, rc = self.ma("wait", env={"HERDR": "/usr/bin/false"})
        self.assertTrue(out.startswith("ERROR"), out)
        self.assertLess(dt, 1)

    # --- open items have an owner and a time ---
    def test_overdue_item(self):
        out, _, _ = self.ma("item", "add", "owner", "0.01", "TestFlight build 12 not installed")
        self.assertEqual(out, "ITEM 1 open: owner, due in 0.01 min")
        out, dt, _ = self.ma("wait")
        self.assertEqual(out.splitlines()[0], "OVERDUE item 1 (owner): TestFlight build 12 not installed")
        self.assertTrue(out.splitlines()[1].startswith("PUSH:"))
        self.assertGreaterEqual(dt, 0.5)
        self.ma("item", "done", "1")
        self.assertEqual(self.ma("item", "list")[0], "")

    # --- Stop guard (E, H) ---
    def test_stop_guard_context_limit(self):
        self.log("sid-big", 160000)
        self.log("sid-ok", 140000)
        big = '{"session_id": "sid-big"}'
        out = json.loads(self.ma("guard", stdin=big)[0])
        self.assertEqual(out["decision"], "block", "over the hard limit: no open work needed")
        self.assertIn("HANDOFF-NOW: your context is 160k", out["reason"])
        self.assertEqual(self.ma("guard", stdin='{"session_id": "sid-ok"}')[0], "")
        self.assertEqual(self.ma("guard", stdin='{"session_id": "sid-big", "stop_hook_active": true}')[0], "")
        self.assertEqual(self.ma("guard", stdin=big, env={"MA_DIR": str(self.R / "none")})[0], "")  # not an orchestrator
        w = subprocess.Popen(["sleep", "30"])  # a running wait does not excuse the size
        self.procs.append(w)
        (self.R / "wait.pid").write_text(str(w.pid))
        self.assertIn("HANDOFF-NOW", self.ma("guard", stdin=big)[0])
        (self.R / "handoff.pid").write_text(str(w.pid))
        self.assertEqual(self.ma("guard", stdin=big)[0], "", "the handoff runs: the stop is allowed")
        (self.R / "handoff.pid").unlink()
        for i in (1, 2, 3):
            (self.F / "agents" / f"{P}-w{i}.json").unlink()
        self.assertEqual(self.ma("guard", stdin=big)[0], "", "workers closed: the session is over")

    def test_stop_guard(self):
        self.agent("w1", "blocked")  # E replay: w1 on an owner prompt, w2/w3 working, no wait armed
        for i in (1, 2, 3):
            self.ticket(f"T{i}", f"w{i}")
        out, _, rc = self.ma("guard")
        self.assertEqual(json.loads(out)["decision"], "block")
        self.assertIn("T1", json.loads(out)["reason"])
        self.assertEqual(self.ma("guard", stdin='{"stop_hook_active": true}')[0], "")  # never a stop loop
        self.assertEqual(self.ma("guard", env={"HERDR_ENV": ""})[0], "")
        self.assertEqual(self.ma("guard", env={"MA_DIR": str(self.R / "none")})[0], "")  # normal session / worker
        for i in (1, 2, 3):
            self.agent(f"w{i}", "working")  # nothing new to report: the wait keeps sleeping
        w = subprocess.Popen([sys.executable, str(MA_PY), "wait"], env=self.env, stdout=subprocess.DEVNULL)
        self.procs.append(w)
        time.sleep(0.5)
        self.assertEqual(self.ma("guard")[0], "", "a wait runs: the stop is allowed")
        w.kill(), w.wait()
        self.assertEqual(json.loads(self.ma("guard")[0])["decision"], "block")
        self.ma("item", "add", "owner", "60", "x")
        with open(self.R / "seen", "a") as f:
            f.write("done:T1\ndone:T2\ndone:T3\n")
        self.assertEqual(json.loads(self.ma("guard")[0])["decision"], "block", "an open item needs a wait too")
        self.ma("item", "done", "1")
        self.assertEqual(self.ma("guard")[0], "", "all work closed")


    # --- context: a worker with a used context gets /clear before a new ticket; --keep only while small and warm ---
    def test_send_clears_used_worker(self):
        prompts = lambda: [l.split("\t")[1] for l in (self.F / "prompts.log").read_text().splitlines()]
        (self.R / f"brief-{P}-w1-T1.md").write_text("x")
        self.assertEqual(self.ma("send", "w1", "T1")[0], f"SENT T1 to {P}-w1")  # no log yet: fresh, no /clear
        self.assertNotIn("/clear", prompts())
        self.agent("w1", "idle")
        self.log("sid-w1", 60_000)
        (self.R / f"brief-{P}-w1-T2.md").write_text("x")
        self.assertEqual(self.ma("send", "w1", "T2")[0].splitlines(),
                         [f"CLEARED {P}-w1 (context 60k) before T2; `send … --keep` continues its last ticket",
                          f"SENT T2 to {P}-w1"])
        self.assertEqual(prompts()[-2], "/clear")
        self.agent("w1", "idle")
        self.log("sid-w1", 60_000)
        (self.R / f"brief-{P}-w1-T3.md").write_text("x")
        self.ma("send", "w1", "T3", "--keep")
        self.assertNotEqual(prompts()[-2], "/clear", "--keep on a small, warm context keeps it")
        for tokens, age in ((130_000, 0), (60_000, 3700)):
            self.agent("w1", "idle")
            self.log("sid-w1", tokens, age)
            code = f"T{tokens}"
            (self.R / f"brief-{P}-w1-{code}.md").write_text("x")
            out = self.ma("send", "w1", code, "--keep")[0]
            self.assertTrue(out.startswith(f"CLEARED {P}-w1 despite --keep"), out)
            self.assertEqual(prompts()[-2], "/clear")
        self.agent("w1", "idle")
        self.log("sid-w1", 130_000, compact_to=30_000)  # compacted: the size after the compaction counts
        (self.R / f"brief-{P}-w1-T4.md").write_text("x")
        self.assertEqual(self.ma("send", "w1", "T4", "--keep")[0], f"SENT T4 to {P}-w1")

    # --- the orchestrator sees its own context on each wake, and HANDOFF-NOW above the limit ---
    def test_orchestrator_context_line(self):
        self.orchestrator()
        self.ticket("T1", "w1")
        (self.R / "report-T1.md").write_text("T1 DONE\n")
        self.log("sid-orch", 90_000)
        self.assertEqual(self.ma("wait")[0].splitlines(), [f"REPORT {P}-w1 (T1): T1 DONE", "ORCH-CTX 90k"])
        self.log("sid-orch", 90_000, advisor=True)  # an advisor call does not double the context
        self.assertEqual(self.ma("wait")[0].splitlines()[-1], "ORCH-CTX 90k")
        self.log("sid-orch", 130_000)
        self.assertTrue(self.ma("wait")[0].splitlines()[-1].startswith(
            "FINISH-THEN-HANDOFF: your context is 130k (soft limit 120k, hard 150k)"))
        self.log("sid-orch", 160_000)
        out = self.ma("wait")[0].splitlines()
        self.assertEqual(out[0], "NOTHING-OPEN: no open ticket or item")
        self.assertTrue(out[1].startswith("HANDOFF-NOW: your context is 160k (limit 150k)"), out)
        self.log("sid-w1", 42_000)
        out = self.ma("status")[0].splitlines()
        self.assertEqual(out[0], f"T1 {P}-w1: T1 DONE")
        self.ticket("T2", "w2")
        (self.R / "report-T2.md").write_text("T2 FAIL\n")  # came in after the last wait: the next wait delivers it
        out = self.ma("status")[0].splitlines()
        self.assertEqual(out[1], f"T2 {P}-w2: NEW T2 FAIL")
        out.pop(1)
        self.assertEqual(out[1], f"{P}-w1 idle: context 42k, idle 0 min")
        self.assertEqual(out[2], f"{P}-w2 idle: fresh")

    # --- self-handoff: when the turn has ended, the pane gets /clear, then the resume prompt; stop allowed meanwhile ---
    def test_handoff_clears_and_resumes(self):
        self.orchestrator("working")
        self.ticket("T1", "w1")
        self.agent("w1", "working")
        hf = self.R / "handoff.md"
        self.assertIn("write the handoff file", self.ma("handoff", str(hf))[0])
        hf.write_text("goal\nWorker model: opus\n")
        w = subprocess.Popen([sys.executable, str(MA_PY), "wait"], env=self.env, stdout=subprocess.DEVNULL)
        self.procs.append(w)
        time.sleep(0.5)
        out, _, rc = self.ma("handoff", str(hf))
        self.assertEqual(rc, 0)
        self.assertTrue(out.startswith("HANDOFF armed"), out)
        self.assertIsNotNone(w.wait(timeout=5), "the old wait is stopped")
        self.assertEqual(self.ma("guard")[0], "", "the handoff runs: the stop is allowed")
        time.sleep(0.5)
        self.assertFalse((self.F / "prompts.log").exists(), "no /clear while the turn runs")
        self.orchestrator("idle")
        for _ in range(50):
            if not (self.R / "handoff.pid").exists():
                break
            time.sleep(0.1)
        self.assertEqual((self.F / "prompts.log").read_text().splitlines(),
                         ["t:p1\t/clear", "t:p1\tmulti agent session"])
        self.assertEqual(json.loads(self.ma("guard")[0])["decision"], "block", "handoff over: T1 needs a wait again")
        self.orchestrator("working")
        self.ma("handoff", str(hf))
        self.assertIn("already runs", self.ma("handoff", str(hf))[0])


if __name__ == "__main__":
    unittest.main(verbosity=1)
