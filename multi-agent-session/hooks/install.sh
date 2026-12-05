#!/bin/sh
# Adds the Herdr pane-label hooks and the orchestrator Stop guard (bin/ma.py guard) to ~/.claude/settings.json.
# Safe to run again. The guard does nothing outside a multi-agent-session orchestrator pane.
set -eu
S="$HOME/.claude/settings.json"
D="$(cd "$(dirname "$0")/.." && pwd)"
H="$D/hooks/herdr-busy-label.sh"
G="$D/bin/ma.py"
chmod +x "$H" "$G"
mkdir -p "$(dirname "$S")"; [ -f "$S" ] || echo '{}' > "$S"
B="$S.bak-$(date +%Y%m%d-%H%M%S)"
cp "$S" "$B"
tmp=$(mktemp)
jq --arg h "sh '$H'" --arg g "python3 '$G' guard" '
  def entry(c; t): {hooks: [{type: "command", command: c, timeout: t}]};
  def clean: map(select(any(.hooks[]?; .command | test("herdr-busy-label|ma\\.py.* guard")) | not));
  .hooks //= {}
  | .hooks.UserPromptSubmit = ((.hooks.UserPromptSubmit // []) | clean) + [entry($h + " busy"; 5)]
  | .hooks.Stop             = ((.hooks.Stop // []) | clean) + [entry($h + " idle"; 5), entry($g; 10)]
  | .hooks.StopFailure      = ((.hooks.StopFailure // []) | clean) + [entry($h + " idle"; 5)]
' "$S" > "$tmp" && mv "$tmp" "$S"
echo "Herdr label hooks and the Stop guard installed in $S (backup: $B). Restart Claude sessions to load them."
