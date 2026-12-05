#!/usr/bin/env python3
"""Fake herdr for test_ma.py. Agents are $FAKE/agents/<name>.json (same shapes as herdr 0.9.5).
`agent prompt` logs to $FAKE/prompts.log and starts a turn (working, seq+1), unless $FAKE/agents/<name>.drop exists
(then the prompt is lost once)."""
import json, os, sys
from pathlib import Path

F = Path(os.environ["FAKE"])
A = F / "agents"


def load(name):
    f = A / f"{name}.json"
    return json.loads(f.read_text()) if f.exists() else None


def out(o, rc=0):
    print(json.dumps(o))
    sys.exit(rc)


a = sys.argv[1:]
if a[:2] == ["agent", "list"]:
    out({"id": "cli:agent:list", "result": {"agents": [json.loads(f.read_text()) for f in sorted(A.glob("*.json"))]}})
if a[:2] == ["agent", "get"]:
    g = load(a[2])
    out({"id": "cli:agent:get", "result": {"agent": g, "type": "agent_info"}} if g else
        {"error": {"code": "agent_not_found", "message": f"agent target {a[2]} not found"}, "id": "cli:agent:get"}, 0 if g else 1)
if a[:2] == ["pane", "get"]:
    g = next((json.loads(f.read_text()) for f in A.glob("*.json") if json.loads(f.read_text())["pane_id"] == a[2]), None)
    out({"id": "cli:pane:get", "result": {"pane": {**g, "label": g.get("label", "")}}} if g else
        {"error": {"code": "pane_not_found"}}, 0 if g else 1)
if a[:2] == ["agent", "prompt"]:
    with open(F / "prompts.log", "a") as h:
        h.write(f"{a[2]}\t{a[3]}\n")
    drop = A / f"{a[2]}.drop"
    if drop.exists():
        drop.unlink()
    else:
        g = load(a[2])
        g.update(agent_status="working", state_change_seq=g["state_change_seq"] + 1)
        (A / f"{a[2]}.json").write_text(json.dumps(g))
    out({"id": "cli:agent:prompt", "result": {"type": "ok"}})
out({"error": {"code": "unknown_command"}}, 2)
