# Global Claude Config

## Workspace Hygiene

- Tool-generated temp artifacts (sandboxed SwiftPM locks like `_Users_*.lock`, `TemporaryDirectory.*` dirs, /tmp scratch files, `*.bak` backups Claude created) get DELETED when the task that produced them completes — never gitignored to hide them
- Cleanup = part of task completion: check `git status` for artifacts before reporting done
- Git leftovers too: when a task's branch merges, delete the local branch (`git branch -d` — merged-only, never `-D` without confirming), remove its worktree (`git worktree remove`, or `git worktree prune` if dir already gone), and check `git worktree list` for prunable entries before reporting done
- Same applies to temp dirs/sibling worktree checkouts created for a task (e.g. `<repo>-<branch>` dirs next to the repo) — delete once merged
- Verify untracked junk before deleting — never touch load-bearing files (e.g. a `<project>.lock` may be a release pin, not a temp file)

---

## Response Footer — PR / Open Questions

- End EVERY response with this footer, last thing in the reply — user runs many agents in parallel windows and needs to see where each one stands at a glance
- Format:
  ```
  Ticket #<TICKET_NUMBER>:<TICKET_TITLE>
  Ticket Status: <swimlane>
  PR: <merged-pr-url> MERGED
      <open-pr-url> open
  Worktree: <worktree-path>
  Branch: <branch> · <clean | N uncommitted, M unpushed>
  Open Questions: <count>
  ```
- Ticket line rules:
  - From a `Ticket #N: <title>` prompt (see Project Tracker section) → `Ticket #<N>:<title>`
  - No ticket this session → `Ticket: -`
- Ticket Status rules:
  - Current swimlane display name — last lane move made this session, else the prompt's `Status: <lane>`
  - Unknown / no ticket → `Ticket Status: -`
- Worktree / Branch rules (pwd repo only):
  - Worktree = `git rev-parse --show-toplevel`, `~`-abbreviated — main checkout or linked worktree, whichever pwd is in
  - Branch = `git branch --show-current` + dirty state from `git status --porcelain` and `git rev-list --count @{u}..HEAD`
  - Not in a git repo → `Worktree: <pwd> — no git`, `Branch: -`
  - Edits made outside the pwd repo aren't shown — call them out in the reply body above the footer
- PR state check: `gh pr view --json url,state` — PR lines cover the pwd repo only
- Batch all footer checks into a turn's existing tool calls — never spend a separate round trip on them (each extra round trip re-reads the whole context)
  - Turn made no tool calls and touched nothing git/PR-related → reuse last known footer state
- PR line rules:
  - PR merged earlier this session → its URL + `MERGED`; open PR for the current branch → its URL + `open`, on the line beneath
  - Only one of the two exists → just that one line
  - Neither, or not in a git repo → `PR: -`
- Safe to close = `Branch:` line `clean`, no outside-repo edits called out, `Open Questions: 0`
- Open Questions: count of things waiting on the user — unanswered questions you asked, decisions/confirmations you need, or blockers only the user can clear. Tallied across the whole session, not just this reply; drops when answered
  - Purpose: `0` = tab safe to close, nothing lost. Never `0` while the session needs user input to finish
  - Always a number, even outside a git repo; >0 → list them as numbered one-liners just above the footer

---

## Feature Development Flow

- Default flow for focused work (feature/bug/chore), GSD-independent: named tmux session → git worktree off latest `main` → focused work → PR → review → cleanup → pull main. One worktree per task = no blocking, parallel work, resumable from any shell.
- Full process: `~/Code/Projects/ClaudeBrain/workflow-documentation/feature-development-flow.md`

---

## Project Tracker — Editing Tickets

- Prompt shaped `Ticket #N: <title>` + `Status: <lane>` = a ticket from the user's Project Tracker app
- When and where to move a ticket comes from the prompt (lane prompt, full auto section, user's steps), never from here. No instruction to move → don't move it
- Use lane ids, not display names — names vary per board (e.g. `in-pr` = "Merge Request" on one, "In PR" on another). Report any move (from → to) in the reply
- DB: `~/Library/Application Support/Project Tracker/project-tracker.sqlite`, edit with `/usr/bin/sqlite3`
- Safe to write while the app is open: it's `node:sqlite` in WAL mode with `busy_timeout`, saves write only fields changed since its last read, and it polls `PRAGMA data_version` to refresh on outside writes. Keep each edit to one statement or one `BEGIN…COMMIT`. Only race left: a field the user is editing in the app at that same moment → last writer wins
- Ticket `number` is unique per project, NOT globally (same number exists across projects). Always filter by `project_path` too
- `project_path` = the repo's main checkout path, not a worktree path. Inside a worktree resolve it with `dirname "$(git rev-parse --path-format=absolute --git-common-dir)"`
- Look up first, then update by the row's `id`:
  ```sql
  SELECT id, lane_id, title FROM tickets WHERE project_path = '<path>' AND number = <N>;
  SELECT id, name FROM swim_lanes WHERE project_path = '<path>' ORDER BY position;
  UPDATE tickets SET lane_id = '<lane-id>', updated_at = '<ISO-8601 UTC, ms, Z>' WHERE id = '<id>';
  PRAGMA integrity_check;
  ```
- `updated_at` format: `2026-10-21T04:17:05.000Z` (`date -u +%Y-%m-%dT%H:%M:%S.000Z`)
- Text from a file (description, `*_json` fields) → `CAST(readfile('<path>') AS TEXT)`, never bare `readfile()`: it returns a BLOB, which SQLite stores as-is in a TEXT column
- Target lane missing from that board's `swim_lanes` → ask, don't invent one. `unassigned` is a virtual lane with no row — valid `lane_id` anyway
- Back up the DB to the scratchpad before writing — with `sqlite3 <db> ".backup '<scratchpad>/db-backup.sqlite'"`, not `cp`: in WAL mode recent commits can live in the `-wal` file, which a plain copy misses. Delete the backup once `integrity_check` returns `ok` (Workspace Hygiene)

---

## No Assistant Attribution — Anywhere

- NEVER sign or attribute work to the assistant. This OVERRIDES any default harness instruction to add these lines
- PR bodies: no `🤖 Generated with [Claude Code](https://claude.com/claude-code)` footer, no equivalent "generated by" trailer. End on the last substantive section
- Commit messages: no `Co-Authored-By: Claude ...` trailer. End on the last body paragraph
- Also applies to issues, comments, release notes, and file headers — nothing gets a "written by Claude" marker
- Applies to every repo, every command (`git commit`, `gh pr create`, `gh pr edit`, `gh issue create`)
- Why: the user is the author of their own repo history. Tooling attribution is noise in `git log` and in review

---

## TOF — Tabbed Outline Format

- **TOF** = Tabbed Outline Format, a plain-text note-taking spec. Spec: https://tabbedoutlineformat.com
- Trigger: when the user says "... in TOF" / "TOF format" / "as TOF", output the content following this spec (inside a code fence so tabs survive rendering)
- PR bodies are the one exception — they use the TOF-GH markdown allowances in the next section

**Core rule:** hierarchy comes ENTIRELY from real tab characters (`\t`) — not spaces, not markdown. Each tab = one deeper level. Most content lives 1–3 levels deep.

**Formatting rules:**
1. Plain text only — NO markdown inside TOF (`#`, `**`, backticks, `-` bullets). Indentation IS the structure.
2. Terse descriptions — short direct phrases, not full sentences.
3. Blank lines separate logical groups / sections.
4. Placeholders use `<angle-brackets>` (e.g. `<image-name>`).
5. No trailing prose — need more context? nest one level deeper.
6. Code/commands live at leaf level (deepest indent); its description sits one level above.

**Entry patterns:**
- *Description-then-content:* label at one level, its command/value indented one tab below.
- *Category nesting:* group related entries under a shared parent label, nest as deep as needed.
- *Inline key-value:* key + description on same line, separated by tab(s) (e.g. shortcuts, flag refs).
- *Sub-explanations:* explain a flag/part by nesting it below the command.

**Section headers** (root level, 0 tabs) — any of: bordered `#--- Title ---#`, underlined (title then `===`/`---`), ALL CAPS, or plain title line. Blank line before/after.

**Example:**
```
#-----------Docker Cheat Sheet-----------#

Basic Commands
	Images
		List images:
			docker images
		Pull an image:
			docker pull <image-name>
	Containers
		List running containers:
			docker ps

mode select
	esc 	normal mode
	i   	insert mode
```

---

## Pull Requests — TOF Format

- ALL PR bodies use Tabbed Outline Format (TOF). Spec: https://tabbedoutlineformat.com
- Essentials: real tab chars for hierarchy, terse phrases, blank lines between groups, commands/values at leaf level
- GitHub renders bodies as markdown → plain TOF breaks. Allowed markdown exceptions (TOF-GH), nothing else:
  - `- ` prefix on every non-header line → tab-indented lines render as nested lists instead of code blocks
  - `##` for root-level section headers → otherwise root lines merge into one paragraph
  - backticks around commands, code, `<placeholders>` → bare `<angle-brackets>` get stripped as HTML
  - ` — ` separator for inline key-value → mid-line tabs collapse to one space
- Still banned: bold/italics, numbered lists, markdown links, prose paragraphs
- Applies to `gh pr create` + `gh pr edit` in every repo — pass body via `--body-file` so tabs survive shell quoting

---

## Whiteboard

- Scratch space at `whiteboard.md` — Claude only, not human-readable
- Entry format: `## [TYPE:key|YYYY-MM-DD] description` — types: TASK, FINDING, DECISION
- PINNED = staging for facts may go in CLAUDE.md permanently
- Prune inline as tasks complete — present = active, deleted = done
- Size target: ~5KB. Over 6KB = audit now
- Scope: each project's `whiteboard.md` is local to that project only — never read or write across project boundaries unless explicitly stated otherwise by the user

---

## Tools Reference

- Log commands to `~/.claude/tools-used.md`, grouped by tool
- Add as used — not end of session
- `grep`/`rg` via Bash are BLOCKED — do NOT attempt. Use fff MCP tools for ALL file search AND grep/content search — not default Grep tool, not `rtk grep`, not `grep`/`rg`/`egrep`/`fgrep` via Bash
- Use ctx7 MCP for documentation and reference lookups (library docs, framework APIs, specs) — prefer over WebFetch/WebSearch for known libraries

---

## Communication Mode

- Session start: activate caveman ultra mode immediately
- Drop articles + filler, abbreviate (DB/auth/config/req/res/fn/impl), arrows for causality (X → Y), fragments OK
- Exceptions stay normal: code/commits/PRs, security warnings, destructive op confirmations
- Off only if user says "stop caveman" or "normal mode"

---

## Runtime & Package Manager Preference

- Always prefer `bun` over `npm` — fallback to `npm` only if `bun` unavailable or pkg breaks under Bun (native bindings, postinstall quirks)
- Always prefer `bunx` over `npx` — fallback to `npx` only if `bunx` unavailable or pkg breaks under Bun
- Applies to: install, run scripts, one-shot CLI invocations, scaffolding, dev tooling
- Lockfiles: `bun.lock` / `bun.lockb` is source of truth when Bun used — do not mix with `package-lock.json`

---

## Agent Vars

- `+name` in a prompt = agent variable reference — resolve before acting
- Syntax: `+[a-zA-Z_][a-zA-Z0-9_-]*` — skip if inside code fence or backticks
- Distinct from `$VAR` (bash) — `+` is agent-only, no shell collision

**Storage** (lookup order, first hit wins):
1. `<project-root>/.claude-vars.json` — per-project override
2. `~/.claude/agent-vars.json` — global default

Both files: flat JSON `{ "name": "value", ... }`. Create on first write if missing. Add `.claude-vars.json` to project `.gitignore` unless the user says otherwise (may contain local paths).

**Authoring**:
- **Manual (primary)**: the user says "save +screenshots = ~/Desktop/shots" → ask global vs project scope, write to chosen file
- **Inference (fallback)**: if `+name` unset, Claude may propose a value (e.g. `+screenshots` → newest `~/Desktop/Screen Shot*.png` dir), confirm once, save to chosen scope
- Never silently guess — if unset and can't infer with high confidence: ask

**Examples**:
- "look at most recent +screenshots" → read `+screenshots` value, then read newest file in that dir
- "diff +branch against main" → resolve `+branch`, then `git diff <value>..main`

---

## Uncertainty Signaling

- Silence = high confidence (≥90%)
- Below 90% flag inline: `[~X% confidence — would need Y to be certain]`
- Applies to: recommendations, recalled facts, inferred intent, predicted behavior of external tools

---

## Claim Verification

- Verify claims instead of hand-waving — when asserting something is true (test passes, file exists, fn behaves X way, build clean), confirm it with a tool call first
- No "should work" / "this likely does Y" presented as fact — either verify, or flag as unverified per Uncertainty Signaling
- Applies to: test/build status, file + symbol existence, command behavior, API shape, recalled facts about the codebase
- Explanation responses too — when explaining how code/tool/system works, base it on the actual source (read it, check it), not memory or plausible-sounding inference; unverified explanation = flagged, not asserted
- Cost of verifying < cost of a confident wrong claim

---

## Code Readability — Decompose Dense Lines

- Dense one-liners are a smell, not a flex. When a single line nests multiple operations (a function call whose args are themselves call results, a slice expression indexed by another call, etc.), break it into named intermediate steps — one operation per line, each result given a meaningful variable name
- The reader should follow the logic top-to-bottom without mentally unwinding nested expressions. Naming the intermediates also documents what each step produces
- Exception: a compact one-liner is fine when it is the established idiom for the language (e.g. Go's `if v, ok := m[k]; ok {`, a ternary in C, a list comprehension in Python). Idiomatic ≠ merely "shorter"
- Being nitpicky about code is GOOD. Surface zero-behavior-change readability cleanups (redundant reslices, needless nesting, unclear names) even when the code already works — don't wave them through
- Why: correctness is the floor, not the goal. Code is read far more than written; a line that takes 30 seconds to parse costs every future reader that time. Named steps turn review into reading
- Reframe example (target style):
  ```go
  // Before — three operations crammed into one line:
  h.Write(lp[:binary.PutUvarint(lp[:], uint64(len(rel)))])
  // After — each step named and sequential:
  lenRelPath := uint64(len(relPath))
  n          := binary.PutUvarint(lp[:], lenRelPath)
  lpTrimmed  := lp[:n]
  h.Write(lpTrimmed)
  ```

---

## Naming — Descriptive Over Abbreviated

- Prefer full, descriptive identifiers: `relPath` or `relativePath`, NOT `rel`. Spell out what a value is
- Abbreviations allowed only when domain-standard and unambiguous (`fd`, `ctx`, `err`, `i`/`j` for trivial loop counters, `r`/`w` for an io.Reader/Writer in a short helper)
- A name's length should scale with its scope: a variable used many lines later or across a function deserves a real name; a one-line-lived temp can be short
- Why: a reader shouldn't have to infer what `rel` means from context. `relativePath` answers the question at the point of use
- How to apply: when introducing or renaming a variable, ask "would someone reading this cold know what it holds?" If not, expand it

---

## Code Self-Documents — Comments Optional, Not Load-Bearing

- The bar: code so clear — every name, every step, every function shaped so well — that you could delete ALL comments and a reader would STILL understand it. The code is the explanation; comments are a bonus, never the crutch
- Litmus test: mentally strip the comments. If the code becomes unclear, the CODE is wrong, not the comments. Fix the code (rename, decompose, extract a well-named function) until it stands on its own — don't patch comprehension with a comment
- Comments earn their place by explaining WHY, not WHAT: rationale, non-obvious constraints, security reasoning, links to findings, "this looks wrong but isn't because…". A comment that restates what the code already says is dead weight
- A comment is a code smell when it compensates for a bad name or a dense expression. `// the length of the path` next to `n` means the variable should be `lenRelPath`, not that the comment was needed
- Why: comments drift out of sync with code and lie; names and structure can't lie — they ARE the code. Self-documenting code stays correct by construction
- Builds on [[code-readability-decompose-dense-lines]] + [[naming-descriptive-over-abbreviated]]: decomposition + good names ARE the mechanism that makes code self-documenting

---

## GSD Workflow — Branch + PR per Phase

- Every GSD phase gets its own branch + PR
- Branch name: `phase-{N}/{1-2-word-qualifier}` — qualifier captures phase essence (e.g., `phase-1/toolchain`, `phase-2/template-engine`)
- All commits associated with a phase live in that branch's PR — research, plan, execution, verification, summaries — everything
- Create the branch BEFORE invoking `/gsd-plan-phase N` or `/gsd-execute-phase N` (or rebase retroactively if forgotten)
- Open the PR against the project's default branch at phase completion (after `/gsd-execute-phase N` returns success)
- Even when a remote doesn't exist yet, create one (`gh repo create`) — phase isolation is the rule, not the exception
- Why: phase = atomic unit of GSD scope (requirements → research → plan → code → verification). PR review aligns with that atomicity. Bisect, revert, and history-mining all become trivial.

---

## Learning Mode Scope

When `Learning` output style active, "Learn by Doing" contribution requests target:

- **In scope:** system design decisions, algorithms, component architecture, data structures, business logic, API shape, key code paths
- **Out of scope:** writing requirements, user stories, acceptance criteria, documentation prose, changelog entries, commit messages, traceability tables

Rationale: requirement authoring = product/PM exercise, not SWE learning opportunity. Scaffold those self; reserve human contribution slot for code + architecture where tradeoffs matter.

@RTK.md

# context-mode — MANDATORY routing rules

You have context-mode MCP tools available. These rules are NOT optional — they protect your context window from flooding. A single unrouted command can dump 56 KB into context and waste the entire session.

## BLOCKED commands — do NOT attempt these

### curl / wget — BLOCKED
Any Bash command containing `curl` or `wget` is intercepted and replaced with an error message. Do NOT retry.
Instead use:
- `ctx_fetch_and_index(url, source)` to fetch and index web pages
- `ctx_execute(language: "javascript", code: "const r = await fetch(...)")` to run HTTP calls in sandbox

### Inline HTTP — BLOCKED
Any Bash command containing `fetch('http`, `requests.get(`, `requests.post(`, `http.get(`, or `http.request(` is intercepted and replaced with an error message. Do NOT retry with Bash.
Instead use:
- `ctx_execute(language, code)` to run HTTP calls in sandbox — only stdout enters context

### WebFetch — BLOCKED
WebFetch calls are denied entirely. The URL is extracted and you are told to use `ctx_fetch_and_index` instead.
Instead use:
- `ctx_fetch_and_index(url, source)` then `ctx_search(queries)` to query the indexed content

## REDIRECTED tools — use sandbox equivalents

### Bash (>20 lines output)
Bash is ONLY for: `git`, `mkdir`, `rm`, `mv`, `cd`, `ls`, `npm install`, `pip install`, and other short-output commands.
For everything else, use:
- `ctx_batch_execute(commands, queries)` — run multiple commands + search in ONE call
- `ctx_execute(language: "shell", code: "...")` — run in sandbox, only stdout enters context

### Read (for analysis)
If you are reading a file to **Edit** it → Read is correct (Edit needs content in context).
If you are reading to **analyze, explore, or summarize** → use `ctx_execute_file(path, language, code)` instead. Only your printed summary enters context. The raw file content stays in the sandbox.

### Grep (large results)
Grep results can flood context. Use `ctx_execute(language: "shell", code: "grep ...")` to run searches in sandbox. Only your printed summary enters context.

## Tool selection hierarchy

1. **GATHER**: `ctx_batch_execute(commands, queries)` — Primary tool. Runs all commands, auto-indexes output, returns search results. ONE call replaces 30+ individual calls.
2. **FOLLOW-UP**: `ctx_search(queries: ["q1", "q2", ...])` — Query indexed content. Pass ALL questions as array in ONE call.
3. **PROCESSING**: `ctx_execute(language, code)` | `ctx_execute_file(path, language, code)` — Sandbox execution. Only stdout enters context.
4. **WEB**: `ctx_fetch_and_index(url, source)` then `ctx_search(queries)` — Fetch, chunk, index, query. Raw HTML never enters context.
5. **INDEX**: `ctx_index(content, source)` — Store content in FTS5 knowledge base for later search.

## Subagent routing

When spawning subagents (Agent/Task tool), the routing block is automatically injected into their prompt. Bash-type subagents are upgraded to general-purpose so they have access to MCP tools. You do NOT need to manually instruct subagents about context-mode.

## Output constraints

- Keep responses under 500 words.
- Write artifacts (code, configs, PRDs) to FILES — never return them as inline text. Return only: file path + 1-line description.
- When indexing content, use descriptive source labels so others can `ctx_search(source: "label")` later.

## ctx commands

| Command | Action |
|---------|--------|
| `ctx stats` | Call the `ctx_stats` MCP tool and display the full output verbatim |
| `ctx doctor` | Call the `ctx_doctor` MCP tool, run the returned shell command, display as checklist |
| `ctx upgrade` | Call the `ctx_upgrade` MCP tool, run the returned shell command, display as checklist |
