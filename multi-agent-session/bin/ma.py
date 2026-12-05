#!/usr/bin/env python3
"""multi-agent-session runtime (studio MDR-59). Never write your own wait loop: use this.

  ma.py send <worker> <code>              prompt the worker with $R/brief-<worker>-<code>.md; a code is used once only
  ma.py drop <code>                       close a ticket that will get no report (resent under a new code, worker gone)
  ma.py wait                              sleep until the first new event of an open ticket or item, print it, exit
  ma.py item add <who> <minutes> <text>   open item with an owner and a due time (wakes `wait` when due)
  ma.py item done <id> | item list
  ma.py guard                             Stop hook: block the orchestrator's stop while work is open and no wait runs

Run folder R = $MA_DIR or ~/.claude/handoffs/ma/<P>  (P = $HERDR_PANE_ID lowercased, no ':'; workers are <P>-wN).
A ticket is finished only when its worker is idle AND $R/report-<code>.md exists (first line: <code> DONE|FAIL|BLOCKED).
"""
import json, os, re, subprocess, sys, time
from pathlib import Path

HERDR = os.environ.get("HERDR", "herdr")
POLL = float(os.environ.get("MA_POLL", 15))
STRAY = float(os.environ.get("MA_STRAY", 1200))      # idle + background task this long, no report = stray
QUIET = float(os.environ.get("MA_QUIET", 2700))      # nothing changed this long = NO-PROGRESS
LIMIT = float(os.environ.get("MA_MAX", 10800))       # hard limit of one wait
SEND_WAIT = float(os.environ.get("MA_SEND_WAIT", 20))
CODE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def pane_p():
    return os.environ.get("HERDR_PANE_ID", "").replace(":", "").lower()


def run_dir(p):
    d = os.environ.get("MA_DIR")
    return Path(d) if d else Path.home() / ".claude/handoffs/ma" / p


def herdr(*a):
    r = subprocess.run([HERDR, *a], capture_output=True, text=True, timeout=30)
    try:
        return json.loads(r.stdout or r.stderr or "{}")
    except ValueError:
        return {}


def agents(p):
    res = herdr("agent", "list").get("result")
    if res is None:
        raise RuntimeError("herdr agent list failed")
    return {a["name"]: a for a in res.get("agents", []) if (a.get("name") or "").startswith(p + "-w")}


def lines(f):
    return [l for l in f.read_text().splitlines() if l.strip()] if f.exists() else []


def seen(R):
    return set(lines(R / "seen"))


def mark(R, keys):
    with open(R / "seen", "a") as f:
        f.writelines(k + "\n" for k in keys)


def sent(R):
    return [l.split()[:2] for l in lines(R / "sent")]  # [code, worker]


def report(R, code):
    return R / f"report-{code}.md"


def open_tickets(R):
    s = seen(R)
    return {c: w for c, w in sent(R) if f"done:{c}" not in s}


def open_items(R):
    items, done = {}, set()
    for l in lines(R / "items"):
        j = json.loads(l)
        if "done" in j:
            done.add(j["done"])
        else:
            items[j["id"]] = j
    return {i: j for i, j in items.items() if i not in done}


def wait_alive(R):
    try:
        os.kill(int((R / "wait.pid").read_text()), 0)
        return True
    except (OSError, ValueError):
        return False


def die(msg, code=1):
    print(msg)
    sys.exit(code)


# ---------- send ----------
def send(R, p, w, code):
    w = f"{p}-{w}" if re.fullmatch(r"w\d+", w) else w
    if not CODE.match(code):
        die(f"ERROR bad ticket code {code!r}")
    brief, rep = R / f"brief-{w}-{code}.md", report(R, code)
    if not brief.exists():
        die(f"ERROR write {brief} first")
    if any(c == code for c, _ in sent(R)) or rep.exists():
        die(f"ERROR ticket code {code} was already used in this run: give the work a new code")
    a = agents(p).get(w)
    if not a:
        die(f"ERROR no worker {w} in herdr")
    if a.get("agent_status") not in ("idle", "done"):
        die(f"ERROR {w} is {a.get('agent_status')}: send a brief only to an idle worker")
    seq0 = a.get("state_change_seq")
    text = (f"Read {brief} and do ticket {code}. When you stop, write {rep}: first line '{code} DONE', "
            f"'{code} FAIL' or '{code} BLOCKED', then at most 5 lines.")
    def record():
        with open(R / "sent", "a") as f:
            f.write(f"{code} {w} {int(time.time())}\n")
    for _ in range(2):  # herdr: a sent prompt does not prove a started turn; check, then send once more
        herdr("agent", "prompt", w, text)
        end = time.time() + SEND_WAIT
        while time.time() < end:
            a = agents(p).get(w) or {}
            if a.get("agent_status") in ("working", "blocked") or a.get("state_change_seq") != seq0:
                record()
                die(f"SENT {code} to {w}", 0)
            time.sleep(min(POLL, 1))
    record()  # the prompt may have arrived: the code is used
    die(f"ERROR {w} did not start ticket {code} after 2 prompts: read its pane")


# ---------- wait ----------
def events(R, p, now, bgfirst):
    """Return (events, fingerprint). Event = (key, line, push)."""
    ag, ev, fp = agents(p), [], []
    for code, w in sorted(open_tickets(R).items()):
        a, rep = ag.get(w), report(R, code)
        if not a:
            ev.append((f"gone:{code}", f"GONE {w} ({code}): the worker is not in herdr", False))
            continue
        st, seq = a.get("agent_status"), a.get("state_change_seq")
        fp.append((w, st, seq, rep.exists()))
        if st == "blocked":
            ev.append((f"blocked:{w}:{seq}", f"BLOCKED {w} ({code}): a permission prompt or question waits", True))
        elif st == "unknown":
            ev.append((f"unknown:{w}:{seq}", f"UNKNOWN {w} ({code}): herdr cannot read its state; read its pane", False))
        elif st in ("idle", "done"):
            if rep.exists():
                first = (lines(rep) or ["(empty report)"])[0][:200]
                ev.append((f"done:{code}", f"REPORT {w} ({code}): {first}", first.split()[1:2] == ["BLOCKED"]))
                continue
            label = (herdr("pane", "get", a.get("pane_id", "")).get("result", {}).get("pane", {}).get("label") or "")
            m = re.search(r"BG (\d+)", label)
            if not m:
                ev.append((f"idle:{w}:{seq}", f"IDLE-NO-REPORT {w} ({code}): its turn ended with no {rep.name}", False))
            else:
                k = f"{w}:{seq}"
                bgfirst.setdefault(k, now)
                age = now - bgfirst[k]
                if age >= STRAY:
                    ev.append((f"stray:{k}", f"STRAY-BG {w} ({code}): idle {int(age // 60)} min with {m.group(1)} "
                                             f"background task(s) and no report: stop them or tell the owner", False))
    for i, it in sorted(open_items(R).items()):
        if now >= it["due"]:
            ev.append((f"item:{i}", f"OVERDUE item {i} ({it['who']}): {it['text']}", it["who"] == "owner"))
    return ev, fp


def wait(R, p):
    pidf = R / "wait.pid"
    pidf.write_text(str(os.getpid()))
    bgf = R / "bgfirst.json"
    try:
        bgfirst = json.loads(bgf.read_text()) if bgf.exists() else {}
        start = last = time.time()
        prev = None
        while True:
            now = time.time()
            try:
                ev, fp = events(R, p, now, bgfirst)
            except Exception as e:  # herdr down, bad file: wake, never wait blind
                die(f"ERROR wait cannot read the workers: {e}")
            bgf.write_text(json.dumps(bgfirst))
            s = seen(R)
            new = [e for e in ev if e[0] not in s]
            if new:
                mark(R, [k for k, _, _ in new])
                for _, line, push in new:
                    print(line)
                    if push:
                        print(f"PUSH: {line}")
                return 0
            if fp != prev:
                prev, last = fp, now
            if not open_tickets(R) and not open_items(R):
                die("NOTHING-OPEN: no open ticket or item", 0)
            if now - last >= QUIET or now - start >= LIMIT:
                state = ", ".join(f"{w} {st}" for w, st, _, _ in fp) or "no worker"
                die(f"NO-PROGRESS: nothing changed for {int((now - last) // 60)} min ({state}): read the panes", 0)
            time.sleep(POLL)
    finally:
        if pidf.exists() and pidf.read_text() == str(os.getpid()):
            pidf.unlink()


# ---------- items ----------
def item(R, a):
    f = R / "items"
    if a[:1] == ["add"] and len(a) >= 4:
        i = 1 + sum(1 for l in lines(f) if '"id"' in l)
        with open(f, "a") as h:
            h.write(json.dumps({"id": i, "due": time.time() + float(a[2]) * 60, "who": a[1], "text": " ".join(a[3:])}) + "\n")
        die(f"ITEM {i} open: {a[1]}, due in {a[2]} min", 0)
    if a[:1] == ["done"] and len(a) == 2:
        with open(f, "a") as h:
            h.write(json.dumps({"done": int(a[1])}) + "\n")
        die(f"ITEM {a[1]} done", 0)
    if a[:1] == ["list"]:
        for i, it in open_items(R).items():
            print(f"{i} {it['who']} due {time.strftime('%H:%M', time.localtime(it['due']))}: {it['text']}")
        return 0
    die(__doc__, 2)


# ---------- Stop guard ----------
def guard():
    try:
        hook = json.load(sys.stdin)
    except ValueError:
        hook = {}
    p = pane_p()
    if hook.get("stop_hook_active") or os.environ.get("HERDR_ENV") != "1" or not p:
        return 0
    R = run_dir(p)
    if not R.is_dir() or wait_alive(R):
        return 0  # not an orchestrator (normal sessions and workers stop here), or a wait runs
    t, it = open_tickets(R), open_items(R)
    if not t and not it:
        return 0
    try:
        if not agents(p):
            return 0  # workers closed: the session is over
    except Exception:
        return 0
    what = ", ".join([f"{c} ({w})" for c, w in t.items()] + [f"item {i}" for i in it])
    print(json.dumps({"decision": "block", "reason": (
        f"multi-agent-session: open work {what} and no wait runs. Run `python3 {Path(__file__).resolve()} wait` "
        "with run_in_background: true, then stop.")}))
    return 0


def main(argv):
    if argv[:1] == ["guard"]:
        return guard()
    p = pane_p()
    if not p and not os.environ.get("MA_DIR"):
        die("ERROR not inside Herdr (no HERDR_PANE_ID)")
    R = run_dir(p)
    R.mkdir(parents=True, exist_ok=True)
    if argv[:1] == ["send"] and len(argv) == 3:
        return send(R, p, argv[1], argv[2])
    if argv[:1] == ["drop"] and len(argv) == 2:
        if argv[1] not in open_tickets(R):
            die(f"ERROR {argv[1]} is not an open ticket")
        mark(R, [f"done:{argv[1]}"])
        die(f"DROPPED {argv[1]}", 0)
    if argv == ["wait"]:
        return wait(R, p)
    if argv[:1] == ["item"]:
        return item(R, argv[1:])
    die(__doc__, 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
