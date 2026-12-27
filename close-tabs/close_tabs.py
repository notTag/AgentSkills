#!/usr/bin/env python3
"""Close Project Tracker agent tabs that have no open questions.

Preview by default; --close closes. Close recipes and the typing guard mirror
TERMINAL_TAB_RECIPES / typingGuard in ProjectTracker electron-app
src/shared/orchestrator.ts.
"""
import glob
import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import time
import urllib.parse

HOME = os.path.expanduser("~")
DATABASE_PATH = f"{HOME}/Library/Application Support/Project999/project999.sqlite"
LANE_ORCHESTRATOR_PREFIX = "AUTORUN-ORCHESTRATOR-"
LEAD_ORCHESTRATOR_PREFIX = "AUTORUN-LEAD-ORCHESTRATOR"
TYPING_IDLE_SECONDS = 30
CLOSE_TIMEOUT_SECONDS = 15
TYPING_REASON = "you may be typing in it"

# ponytail: Terminal.app is left out (its recipe needs a focus-stealing ⌘W);
# port it from orchestrator.ts if Auto Run is ever pointed at Terminal.
TERMINAL_BY_APP_BUNDLE = {"Ghostty.app": "ghostty", "iTerm.app": "iterm2", "Warp.app": "warp"}

LIST_TABS = {
    "ghostty": 'tell application "Ghostty" to set titles to name of every tab of every window',
    "iterm2": 'tell application "iTerm" to set titles to name of every session of every tab of every window',
}
FOCUSED_TAB = {
    "ghostty": 'tell application "Ghostty" to if frontmost then get name of selected tab of front window',
    "iterm2": 'tell application "iTerm" to if frontmost then get name of current session of current window',
}
CLOSE_TAB = {
    "ghostty": """on run argv
set wantedTitle to item 1 of argv
tell application "Ghostty"
repeat with w in windows
repeat with t in tabs of w
if name of t is wantedTitle then
close tab t
return
end if
end repeat
end repeat
end tell
end run""",
    "iterm2": """on run argv
set wantedTitle to item 1 of argv
tell application "iTerm"
repeat with w in windows
repeat with t in tabs of w
repeat with s in sessions of t
if name of s is wantedTitle then
close s
return
end if
end repeat
end repeat
end repeat
end tell
end run""",
}


def run(*command):
    completed = subprocess.run(command, capture_output=True, text=True, timeout=20)
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or f"{command[0]} failed")
    return completed.stdout.strip()


# --- Pure rules -------------------------------------------------------------

def session_role(name):
    if name.startswith(LEAD_ORCHESTRATOR_PREFIX):
        return "lead"
    if name.startswith(LANE_ORCHESTRATOR_PREFIX):
        return "orchestrator"
    if re.match(r"\d+-\S", name):
        return "ticket"
    return None


def open_question_count(message):
    counts = re.findall(r"Open Questions[*_`]*:[*_`\s]*(\d+)", message, re.IGNORECASE)
    return int(counts[-1]) if counts else None


def description_has_open_questions(description):
    section = re.search(
        r"^## Open questions[ \t]*$(.*?)(?=^#{1,2} |\Z)",
        description or "",
        re.IGNORECASE | re.MULTILINE | re.DOTALL,
    )
    if not section:
        return False
    body = section.group(1).strip()
    return not re.fullmatch(r"([-*]\s*)?(none\.?)?", body, re.IGNORECASE)


def lane_token(lane_name):
    return re.sub(r"\s+", "-", lane_name.strip()).upper()


def session_lane_token(name):
    """Lane part of a session name; long lane names are cut, so match by prefix."""
    if session_role(name) == "ticket":
        return name.split("-", 1)[1].upper()
    return name[len(LANE_ORCHESTRATOR_PREFIX):].split(" · ")[0].upper()


def lane_id_for(name, lanes):
    token = session_lane_token(name)
    exact = [lane_id for lane_id, lane_name in lanes if lane_token(lane_name) == token]
    matches = exact or [lane_id for lane_id, lane_name in lanes if lane_token(lane_name).startswith(token)]
    return matches[0] if len(matches) == 1 else None


def question_reason(session):
    count = open_question_count(session["last_message"])
    if count is None:
        return "open question count unknown"
    return f"{count} open question(s)" if count else None


def ticket_keep_reason(session, ticket):
    questions = question_reason(session)
    if questions:
        return questions
    if session["status"] != "idle":
        return f"still working ({session['status']})"
    if ticket is None:
        return "ticket not found in the tracker"
    if description_has_open_questions(ticket["description"]):
        return "ticket has open questions"
    if session["lane_id"] is None:
        return "can't tell which lane this tab belongs to"
    if ticket["lane_id"] == session["lane_id"]:
        return "ticket is still in this tab's lane"
    return None


def orchestrator_keep_reason(session, remaining, running_ticket_numbers):
    questions = question_reason(session)
    if questions:
        return questions
    # "shell" is an orchestrator's poll sleep, not work.
    if session["status"] not in ("idle", "shell"):
        return f"still working ({session['status']})"
    same_board = [
        other for other in remaining
        if other["project"] == session["project"] and other["pid"] != session["pid"]
    ]
    if session["role"] == "lead":
        return f"{len(same_board)} agent tab(s) still open on its board" if same_board else None
    if session["lane_id"] is None:
        return "can't tell which lane it watches"
    watched = [o["name"] for o in same_board if o["role"] == "ticket" and o["lane_id"] == session["lane_id"]]
    if watched:
        return "still watching " + ", ".join(watched)
    if running_ticket_numbers:
        return "still watching " + ", ".join(f"#{number}" for number in running_ticket_numbers)
    return None


# --- Tracker database (read-only) -------------------------------------------

def open_tracker():
    uri = "file:" + urllib.parse.quote(DATABASE_PATH)
    connection = sqlite3.connect(uri + "?mode=ro", uri=True)
    try:
        connection.execute("SELECT 1 FROM tickets LIMIT 1")
    except sqlite3.OperationalError:
        # App closed: a WAL database without its -shm can't be opened read-only.
        # Without a -wal nothing is pending, so an immutable read is complete.
        if os.path.exists(DATABASE_PATH + "-wal"):
            raise
        connection = sqlite3.connect(uri + "?immutable=1", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def query(sql, *parameters):
    connection = open_tracker()
    try:
        return connection.execute(sql, parameters).fetchall()
    finally:
        connection.close()


def board_lanes(project):
    rows = query("SELECT id, name FROM swim_lanes WHERE project_path = ?", project)
    return [(row["id"], row["name"]) for row in rows]


def find_ticket(session):
    number = int(session["name"].split("-", 1)[0])
    rows = query(
        "SELECT lane_id, description, agent_run_json FROM tickets WHERE project_path = ? AND number = ?",
        session["project"], number,
    )
    return rows[0] if len(rows) == 1 else None


def running_tickets_in_lane(project, lane_id):
    rows = query(
        "SELECT number FROM tickets WHERE project_path = ? AND lane_id = ?"
        " AND json_extract(agent_run_json, '$.laneId') = lane_id"
        " AND json_extract(agent_run_json, '$.status') = 'running'",
        project, lane_id,
    )
    return [row["number"] for row in rows]


# --- Live sessions ----------------------------------------------------------

def process_table():
    table = {}
    for line in run("ps", "-axo", "pid=,ppid=,comm=").splitlines():
        pid, parent_pid, executable = line.split(None, 2)
        table[int(pid)] = (int(parent_pid), executable)
    return table


def ancestors(pid, processes):
    chain = []
    while pid in processes and pid > 1:
        chain.append(pid)
        pid = processes[pid][0]
    return chain


def terminal_of(pid, processes):
    for ancestor in ancestors(pid, processes):
        executable = processes[ancestor][1]
        for bundle, terminal in TERMINAL_BY_APP_BUNDLE.items():
            if f"/{bundle}/" in executable:
                return terminal
    return None


def is_same_process(pid, recorded_start):
    """Session files outlive their process, and pids get reused."""
    environment = {**os.environ, "TZ": "UTC", "LC_ALL": "C"}
    started = subprocess.run(
        ["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, env=environment
    ).stdout
    return bool(recorded_start) and started.split() == recorded_start.split()


def main_checkout(directory):
    # A finished ticket's worktree is often deleted while its tab is still open.
    existing_directory = directory
    while not os.path.isdir(existing_directory):
        existing_directory = os.path.dirname(existing_directory)
    try:
        git_directory = run(
            "git", "-C", existing_directory, "rev-parse", "--path-format=absolute", "--git-common-dir"
        )
        return os.path.dirname(git_directory)
    except (RuntimeError, OSError):
        return directory


def last_assistant_message(config_directory, session_id):
    transcripts = glob.glob(f"{config_directory}/projects/*/{session_id}.jsonl")
    if len(transcripts) != 1:
        return ""
    last_text = ""
    with open(transcripts[0], encoding="utf-8", errors="replace") as transcript:
        for line in transcript:
            if '"assistant"' not in line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if entry.get("type") != "assistant" or entry.get("isSidechain"):
                continue
            blocks = entry["message"]["content"]
            text = "\n".join(block["text"] for block in blocks if block.get("type") == "text")
            if text.strip():
                last_text = text
    return last_text


def load_session(session_file, processes):
    try:
        with open(session_file, encoding="utf-8") as handle:
            record = json.load(handle)
    except (OSError, ValueError):
        return None
    pid = record.get("pid")
    name = record.get("name") or ""
    role = session_role(name)
    if not role or pid not in processes or not is_same_process(pid, record.get("procStart")):
        return None
    config_directory = os.path.dirname(os.path.dirname(session_file))
    project = main_checkout(record["cwd"])
    return {
        "file": session_file,
        "pid": pid,
        "id": record["sessionId"],
        "name": name,
        "role": role,
        "status": record.get("status", "unknown"),
        "project": project,
        "lane_id": None if role == "lead" else lane_id_for(name, board_lanes(project)),
        "terminal": terminal_of(pid, processes),
        "last_message": last_assistant_message(config_directory, record["sessionId"]),
    }


def live_sessions():
    processes = process_table()
    own_processes = ancestors(os.getpid(), processes)
    sessions = {}
    for session_file in glob.glob(f"{HOME}/.claude*/sessions/*.json"):
        session = load_session(session_file, processes)
        if session and session["pid"] not in own_processes:
            sessions[session["pid"]] = session
    return sorted(sessions.values(), key=lambda session: session["name"])


# --- Tabs -------------------------------------------------------------------

def open_tab_titles(terminal):
    listing = run(
        "osascript", "-e", "set text item delimiters to linefeed",
        "-e", LIST_TABS[terminal], "-e", "titles as text",
    )
    return listing.splitlines()


def matching_titles(session, titles):
    """The session name, or a ticket tab title: <name>-<ticket title> · <session id start>."""
    id_suffix = f" · {session['id'][:8]}"
    return [
        title for title in titles
        if title == session["name"] or (title.startswith(session["name"]) and title.endswith(id_suffix))
    ]


def user_may_be_typing(terminal, title):
    try:
        idle_lines = run("ioreg", "-c", "IOHIDSystem").splitlines()
        idle_line = next(line for line in idle_lines if "HIDIdleTime" in line)
        idle_seconds = int(idle_line.split()[-1]) / 1e9
        if idle_seconds >= TYPING_IDLE_SECONDS:
            return False
        if terminal == "warp":
            front_app = run("lsappinfo", "front")
            return "dev.warp." in run("lsappinfo", "info", "-only", "bundleid", front_app)
        return run("osascript", "-e", FOCUSED_TAB[terminal]) == title
    except Exception:
        return True


def wait_until(condition):
    deadline = time.time() + CLOSE_TIMEOUT_SECONDS
    while time.time() < deadline:
        if condition():
            return True
        time.sleep(0.5)
    return False


def close_session(session, sessions, dry_run):
    """Close the session's tab. Returns why it stayed open, or None."""
    terminal = session["terminal"]
    if terminal is None:
        return "its terminal can't be scripted: close by hand"
    title = None
    if terminal != "warp":
        same_name = [o for o in sessions if o["name"] == session["name"] and o["terminal"] == terminal]
        titles = matching_titles(session, open_tab_titles(terminal))
        if len(titles) != 1 or len(same_name) != 1:
            return f"{len(titles)} tabs and {len(same_name)} sessions match its title: close by hand"
        title = titles[0]
    if dry_run:
        return None
    if user_may_be_typing(terminal, title):
        return TYPING_REASON
    if terminal == "warp":
        # Warp tabs run `<agent>; exit 0`, so ending the agent closes the tab.
        os.kill(session["pid"], signal.SIGTERM)
        ended = wait_until(lambda: session["pid"] not in process_table())
        return None if ended else "agent didn't exit after SIGTERM"
    run("osascript", "-e", CLOSE_TAB[terminal], title)
    closed = wait_until(lambda: title not in open_tab_titles(terminal))
    return None if closed else "tab is still open after the close"


# --- Main -------------------------------------------------------------------

def keep_reason(session, remaining):
    if session["role"] == "ticket":
        return ticket_keep_reason(session, find_ticket(session))
    running_numbers = []
    if session["role"] == "orchestrator" and session["lane_id"]:
        running_numbers = running_tickets_in_lane(session["project"], session["lane_id"])
    return orchestrator_keep_reason(session, remaining, running_numbers)


def process_session(session, remaining, sessions, dry_run):
    try:
        current = session if dry_run else load_session(session["file"], process_table())
        if current is None:
            return "already gone"
        return keep_reason(current, remaining) or close_session(current, sessions, dry_run)
    except Exception as error:
        return f"check failed: {error}"


def main():
    dry_run = "--close" not in sys.argv[1:]
    sessions = live_sessions()
    remaining = list(sessions)
    closed, kept = [], []
    # Tickets first: an orchestrator can go only once the tabs it watches have.
    for role in ("ticket", "orchestrator", "lead"):
        for session in [s for s in sessions if s["role"] == role]:
            reason = process_session(session, remaining, sessions, dry_run)
            if reason and reason != "already gone":
                kept.append(f"KEEP    {session['name']} — {reason}")
                continue
            remaining.remove(session)
            if not reason:
                closed.append(f"{'CLOSE ' if dry_run else 'CLOSED'}  {session['name']} ({session['terminal']})")
    print("\n".join(closed + kept) or "No orchestrator or ticket agent tabs are open.")


if __name__ == "__main__":
    main()
