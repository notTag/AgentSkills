---
name: close-tabs
version: 1.0.0
description: |
  Close every Project Tracker orchestrator tab and ticket-agent tab that has no
  open questions, using the same close rules the Auto Run orchestrators follow
  (ticket left its lane, exact single match, never while the user is typing).
  Ghostty, iTerm2 and Warp. Trigger on "/close-tabs", "close the agent tabs",
  "close idle/finished agents", "close tabs with no open questions", "clean up
  orchestrator tabs".
allowed-tools:
  - Bash
---

# close-tabs: close agent tabs with nothing left to ask

`close_tabs.py` (next to this file) makes every decision. Don't close a tab it
kept, and don't write your own `osascript` or `kill`.

## Steps

1. Preview: `python3 <skill-dir>/close_tabs.py`. Show the user the CLOSE lines.
2. Nothing under CLOSE → report the KEEP reasons and stop.
3. Close: `python3 <skill-dir>/close_tabs.py --close`. Running this skill is the
   go-ahead, so don't ask again. If the user asked only to list or preview,
   stop after step 1. State is re-checked before each close.
4. Any `you may be typing in it` → `sleep 35`, run `--close` once more, then
   report what is still open. The user typing the command counts as input, so
   this is common when they are in Warp.

## Rules the script applies

- Only sessions named `AUTORUN-ORCHESTRATOR-…`, `AUTORUN-LEAD-ORCHESTRATOR…` or
  `<ticket number>-<lane>`. Other Claude tabs are never touched, nor is the
  session running this skill.
- No open questions = the session's last message says `Open Questions: 0`. No
  count there → unknown → kept.
- Ticket tab: also needs the agent idle, the ticket out of that tab's lane, and
  no unanswered `## Open questions` section in the ticket.
- Lane orchestrator: also needs no ticket agent still running or kept in its
  lane. Lead orchestrator: also needs no other agent tab left on its board.
  (The app never closes orchestrators; this skill does because the user asked.)
- Any check that fails or errors keeps the tab.

## Report

- Closed: one line per tab.
- Kept: one line per tab with its reason, tabs with open questions first.
- `close by hand` lines: list them for the user.

Source of the rules: `src/shared/orchestrator.ts` and
`src/shared/orchestratorDefaultPrompts.ts` in `ProjectTracker/electron-app`.
If those recipes change, update `close_tabs.py`.
