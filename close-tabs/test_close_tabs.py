"""Run: python3 test_close_tabs.py"""
import os
import subprocess
import tempfile

from close_tabs import (
    description_has_open_questions, lane_id_for, main_checkout, matching_titles,
    open_question_count, orchestrator_keep_reason, session_role, ticket_keep_reason,
)

LANES = [("in-dev", "In Dev"), ("in-development", "In Development"), ("prd", "PRD")]
NO_QUESTIONS = "Done.\nOpen Questions: 0"


def session(name, **overrides):
    base = {
        "name": name, "role": session_role(name), "pid": 1, "id": "df6515e5-8215", "project": "/p",
        "status": "idle", "lane_id": "in-dev", "last_message": NO_QUESTIONS,
    }
    return {**base, **overrides}


assert session_role("AUTORUN-LEAD-ORCHESTRATOR · p#1") == "lead"
assert session_role("AUTORUN-ORCHESTRATOR-IDEA · p#1") == "orchestrator"
assert session_role("29-In-Dev") == "ticket"
assert session_role("ClaudeBrain") is None

assert open_question_count("Open Questions: 2\nlater\nOpen Questions: 0") == 0
assert open_question_count("**Open Questions:** 3") == 3
assert open_question_count("no footer") is None

assert not description_has_open_questions("## Open questions\nNone.\n\n## Next\ntext")
assert not description_has_open_questions("no section")
assert description_has_open_questions("## Open questions\n1. Which one?")
assert description_has_open_questions("## Open questions\nNone of these are decided: price, tiers")

assert lane_id_for("29-In-Dev", LANES) == "in-dev"
assert lane_id_for("AUTORUN-ORCHESTRATOR-IN-DEVELOPMENT · p#1", LANES) == "in-development"
assert lane_id_for("29-In", LANES) is None

moved = {"lane_id": "in-qa", "description": ""}
assert ticket_keep_reason(session("29-In-Dev"), moved) is None
assert ticket_keep_reason(session("29-In-Dev"), {**moved, "lane_id": "in-dev"})
assert ticket_keep_reason(session("29-In-Dev", status="busy"), moved)
assert ticket_keep_reason(session("29-In-Dev", last_message="Open Questions: 1"), moved)
assert ticket_keep_reason(session("29-In-Dev", last_message=""), moved)
assert ticket_keep_reason(session("29-In-Dev"), None)

orchestrator = session("AUTORUN-ORCHESTRATOR-IN-DEV · p#1", status="shell")
watched = session("29-In-Dev", pid=2)
assert orchestrator_keep_reason(orchestrator, [orchestrator], []) is None
assert orchestrator_keep_reason(orchestrator, [orchestrator, watched], [])
assert orchestrator_keep_reason(orchestrator, [orchestrator, {**watched, "project": "/other"}], []) is None
assert orchestrator_keep_reason(orchestrator, [orchestrator], [31])
lead = session("AUTORUN-LEAD-ORCHESTRATOR · p#1", pid=3)
assert orchestrator_keep_reason(lead, [lead, orchestrator], [])
assert orchestrator_keep_reason(lead, [lead], []) is None

tabs = ["29-In-Dev-Bug · df6515e5", "29-In-Dev-Bug · aaaaaaaa", "129-In-Dev"]
assert matching_titles(session("29-In-Dev"), tabs) == tabs[:1]

with tempfile.TemporaryDirectory() as temporary_directory:
    repository = os.path.realpath(temporary_directory)
    subprocess.run(["git", "init", "-q", repository], check=True)
    assert main_checkout(f"{repository}/.worktrees/t322") == repository
print("ok")
