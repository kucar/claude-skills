#!/bin/sh
# A fake worker: plays steps on its herdr agent file $FAKE/agents/<name>.json and the run folder $MA_DIR.
# Steps: s=<status> (new state, seq+1)  bg=<n> (pane label "🟡 BG n", 0 = none)  r=<code>:<word> (write report)
#        t=<seconds> (sleep)  gone (the agent disappears)
set -eu
n=$1; shift
f="$FAKE/agents/$n.json"
for step in "$@"; do
  case $step in
    s=*) jq --arg s "${step#s=}" '.agent_status=$s | .state_change_seq+=1' "$f" > "$f.tmp" && mv "$f.tmp" "$f" ;;
    bg=0) jq '.label=""' "$f" > "$f.tmp" && mv "$f.tmp" "$f" ;;
    bg=*) jq --arg l "🟡 BG ${step#bg=}" '.label=$l' "$f" > "$f.tmp" && mv "$f.tmp" "$f" ;;
    r=*) c=${step#r=}; printf '%s %s\nfake report\n' "${c%%:*}" "${c#*:}" > "$MA_DIR/report-${c%%:*}.md" ;;
    t=*) sleep "${step#t=}" ;;
    gone) rm -f "$f" ;;
  esac
done
