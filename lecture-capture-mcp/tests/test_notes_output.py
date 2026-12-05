"""Checks the notes produced by the lecture-notes skill for every session that has notes.md (AC-5, AC-6).
Skipped when no session has notes yet."""
import re
from pathlib import Path

import pytest

import capture as C

req = pytest.mark.req
SESSIONS = C.SESSIONS
NOTES = sorted(SESSIONS.glob("*/notes.md")) if SESSIONS.is_dir() else []
SECTIONS = ["## Mind map", "## Summary", "## Key concepts", "## Syntax and code", "## Gotchas",
            "## Recall sheet", "## Added context", "## Self-test"]


def section(s, head):
    i = s.find(head)
    j = s.find("\n## ", i + len(head))
    return s[i:j if j >= 0 else len(s)]


@pytest.mark.skipif(not NOTES, reason="no session with notes.md yet")
@pytest.mark.parametrize("notes", NOTES, ids=[n.parent.name for n in NOTES])
@req("AC-5", "FR-N3", "FR-N5", "FR-N6", "FR-N2")
def test_AC5_notes_have_required_structure(notes):
    s = notes.read_text(encoding="utf-8")
    pos = [s.find(h) for h in SECTIONS]
    assert all(p >= 0 for p in pos) and pos == sorted(pos), "sections missing or out of order"
    assert len(re.findall(r"~\d\d:\d\d:\d\d", s)) >= 3, "timestamps"                      # FR-N3
    links = re.findall(r"!\[[^\]]*\]\((frames/[^)]+\.png)\)", s)
    assert links and all((notes.parent / l).exists() for l in links), "frame links"      # FR-N6
    selftest = s[s.find("## Self-test"):]
    assert len(re.findall(r"^\d+\. ", selftest, re.M)) == 5, "5 self-test questions"
    assert selftest.count("<summary>Answer</summary>") == 5
    for block in re.findall(r"```systemverilog\n(.*?)```", s, re.S):                     # FR-N5
        # every code block is either copied from a frame (stated in the line before) or marked reconstructed
        assert block.startswith("// reconstructed from audio - verify against video") or \
            s[:s.find(block)].rstrip().splitlines()[-2].lower().find("slide") >= 0, block[:60]
    ac = s[s.find("## Added context"):s.find("## Self-test")]
    assert "Not from the lecture" in ac                                                   # kept separate


@pytest.mark.skipif(not NOTES, reason="no session with notes.md yet")
@pytest.mark.parametrize("notes", NOTES, ids=[n.parent.name for n in NOTES])
@req("FR-N10")
def test_FR_N10_notes_are_built_for_recall(notes):
    s = notes.read_text(encoding="utf-8")
    mm = section(s, "## Mind map")
    assert re.search(r"```text\n.*?(\|--|'--|\+-|├─|└─|┌─).*?```", mm, re.S), "mind map is a tree in a text block"
    concepts = re.split(r"\n### ", section(s, "## Key concepts"))[1:]
    assert concepts, "no key concepts"
    for c in concepts:
        name = c.splitlines()[0]
        assert "**In one line:**" in c, f"{name}: one-line summary"
        assert "```text\n" in c, f"{name}: ASCII diagram"
        assert "**How it works:**" in c, f"{name}: plain explanation"
        assert "**Remember:**" in c, f"{name}: memory hook"
        for block in re.findall(r"```text\n(.*?)```", c, re.S):
            assert max(len(l) for l in block.splitlines()) <= 78, f"{name}: diagram wider than ~70 chars"
    rows = [l for l in section(s, "## Recall sheet").splitlines()
            if l.startswith("|") and not l.startswith("|---") and "| Cue |" not in l]
    assert 5 <= len(rows) <= 10, f"recall sheet has {len(rows)} rows"


@pytest.mark.skipif(not NOTES, reason="no session with notes.md yet")
@req("AC-6", "FR-N8")
def test_AC6_index_lists_every_noted_lecture_with_working_link():
    idx = SESSIONS / "index.md"
    s = idx.read_text(encoding="utf-8")
    assert "| Date | Lecture | Notes | Keywords |" in s
    rows = [l for l in s.splitlines() if re.match(r"\| \d{4}-\d\d-\d\d \|", l)]
    linked = {}
    for r in rows:
        m = re.search(r"\[notes\]\(([^)]+)\)", r)
        assert m and (SESSIONS / m.group(1)).exists(), r
        kws = [k.strip() for k in r.rstrip("|").split("|")[-1].split(",") if k.strip()]
        assert 3 <= len(kws) <= 5, r
        linked[m.group(1)] = r
    for n in NOTES:
        assert f"{n.parent.name}/notes.md" in linked, f"{n.parent.name} missing from index"
