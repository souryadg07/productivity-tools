"""Build TRACEABILITY.md: requirement (req.md) -> implementation ([ID] tags in code/skill)
-> verification (pytest @req markers + JUnit results, or manual evidence) -> status.

    python tools/trace.py            # writes TRACEABILITY.md, exits 1 if any requirement is a GAP or FAILED
"""
import ast
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ID = r"(?:FR-[A-Z]\d+|NFR-\d+|AC-\d+|MCP-\d+|SEC-\d+)"

# IDs the build assigned to req.md items that have no ID of their own.
EXTRA = {
    "MCP-1": "4.5 tool list_windows: lists visible window titles",
    "MCP-2": "4.5 tool start_capture(name, window, interval, model): create session, launch capture.py hidden, return immediately",
    "MCP-3": "4.5 tool capture_status: state, frame count, transcript lines, last line, log tail",
    "MCP-4": "4.5 tool stop_capture(wait_seconds=90): write STOP, wait for DONE, else ask to poll",
    "SEC-8": "Section 8 capture.py flags and defaults",
}
IMPL_FILES = ["capture.py", "mcp_server.py", "winfind.py", "SKILL.md"]


def requirements():
    reqs = {}
    for line in (ROOT / "req.md").read_text(encoding="utf-8").splitlines():
        m = re.match(rf"- ({ID})(?: \(optional\))?: (.*)", line.strip())
        if m:
            reqs[m.group(1)] = m.group(2)
    reqs.update(EXTRA)
    return reqs


def expand(tag_text):
    """'[FR-S1]..[FR-S7]' -> FR-S1..FR-S7; plain tags returned as-is."""
    out = []
    for a, b in re.findall(rf"\[({ID})\]\.\.\[({ID})\]", tag_text):
        pa, na = re.match(r"(.*?)(\d+)$", a).groups()
        nb = int(re.match(r".*?(\d+)$", b).group(1))
        out += [f"{pa}{i}" for i in range(int(na), nb + 1)]
    out += re.findall(rf"\[({ID})\]", tag_text)
    return out


def implementations():
    impl = {}
    for f in IMPL_FILES:
        for n, line in enumerate((ROOT / f).read_text(encoding="utf-8").splitlines(), 1):
            for rid in expand(line):
                impl.setdefault(rid, []).append(f"{f}:{n}")
    return impl


def tests():
    """test id 'file::func' -> list of requirement IDs from @req(...) / pytest.mark.req(...)."""
    out = {}
    for f in sorted((ROOT / "tests").glob("test_*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test"):
                ids = []
                for d in node.decorator_list:
                    if isinstance(d, ast.Call) and getattr(d.func, "id", getattr(d.func, "attr", "")) == "req":
                        ids += [a.value for a in d.args if isinstance(a, ast.Constant)]
                out[f"tests/{f.name}::{node.name}"] = (ids, node.lineno)
    return out


def results():
    res = {}
    for x in sorted((ROOT / "evidence").glob("junit*.xml")):
        for tc in ET.parse(x).getroot().iter("testcase"):
            mod = tc.get("classname", "").split(".")[-1]
            key = f"tests/{mod}.py::{tc.get('name').split('[')[0]}"   # parametrized: aggregate cases
            if tc.find("failure") is not None or tc.find("error") is not None:
                state = "FAIL"
            elif tc.find("skipped") is not None:
                state = "SKIP"
            else:
                state = "PASS"
            rank = {"FAIL": 2, "SKIP": 1, "PASS": 0}
            if key not in res or rank[state] > rank[res[key]]:
                res[key] = state
    return res


def manual():
    p = ROOT / "evidence" / "manual.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def main():
    reqs, impl, tst, res, man = requirements(), implementations(), tests(), results(), manual()
    by_req = {}
    for tid, (ids, line) in tst.items():
        for rid in ids:
            by_req.setdefault(rid, []).append((tid, line))
    unknown = sorted((set(impl) | set(by_req)) - set(reqs))

    rows, counts = [], {}
    for rid, text in reqs.items():
        locs = impl.get(rid, [])
        vt = by_req.get(rid, [])
        states = [res.get(t, "NOT RUN") for t, _ in vt]
        m = man.get(rid)
        if rid.startswith("AC-") and not locs:
            locs_note = "system-level (whole capture + notes flow)"
        else:
            locs_note = ""
        if not locs and not locs_note and not (m and m.get("implemented_by")):
            status = "GAP (no implementation tag)"
        elif any(s == "FAIL" for s in states):
            status = "FAILED"
        elif vt and all(s == "PASS" for s in states) and not (m and m.get("status") == "PENDING"):
            status = "VERIFIED"
        elif m and m.get("status") == "VERIFIED":
            status = "VERIFIED (manual)" if not vt else "VERIFIED"
        elif m and m.get("status") == "PENDING":
            status = "PARTIAL (manual step pending)" if vt or locs else "PENDING"
        elif vt:
            status = "NOT RUN"
        else:
            status = "GAP (no verification)"
        counts[status.split(" ")[0]] = counts.get(status.split(" ")[0], 0) + 1
        impl_cell = "<br>".join(f"[{l}]({l.split(':')[0]}#L{l.split(':')[1]})" for l in locs[:6])
        if len(locs) > 6:
            impl_cell += f"<br>+{len(locs) - 6} more"
        impl_cell = impl_cell or locs_note
        if m and m.get("implemented_by"):
            impl_cell = (impl_cell + "<br>" if impl_cell else "") + m["implemented_by"]
        mark = {"PASS": "✅", "FAIL": "❌", "SKIP": "⏭", "NOT RUN": "⬜"}
        ver_cell = "<br>".join(f"{mark[res.get(t, 'NOT RUN')]} [{t.split('::')[1]}]({t.split('::')[0]}#L{ln})"
                               for t, ln in vt)
        if m:
            ver_cell = (ver_cell + "<br>" if ver_cell else "") + f"📝 {m['evidence']}"
        rows.append(f"| **{rid}** | {text.replace('|', '/')} | {impl_cell or '—'} | {ver_cell or '—'} | {status} |")

    total = len(reqs)
    lines = [
        "# Traceability matrix - Lecture Capture MCP",
        "",
        "Generated by `python tools/trace.py`; do not edit by hand. Sources:",
        "- requirements: `req.md` (IDs in section 4-5 and 13; MCP-1..4 and SEC-8 assigned by the build, see below)",
        "- implementation: `[ID]` tags in " + ", ".join(f"`{f}`" for f in IMPL_FILES),
        "- verification: `@req(...)` markers in `tests/test_*.py` + results in `evidence/junit*.xml`; "
        "manual evidence in `evidence/manual.json`",
        "",
        f"**{total} requirements:** " + ", ".join(f"{v} {k}" for k, v in sorted(counts.items())),
        "",
        "Legend: ✅ test passed · ❌ failed · ⬜ not run · 📝 manual/demo evidence",
        "",
        "| ID | Requirement (req.md) | Implemented in | Verified by | Status |",
        "|---|---|---|---|---|",
        *rows,
        "",
        "## IDs assigned by the build",
        "",
        *[f"- **{k}**: {v}" for k, v in EXTRA.items()],
        "",
        "## Tests without a requirement" if any(not ids for ids, _ in tst.values()) else "",
        *[f"- {t}" for t, (ids, _) in tst.items() if not ids],
    ]
    if unknown:
        lines += ["", "## Tags that match no requirement (fix these)", *[f"- {u}" for u in unknown]]
    (ROOT / "TRACEABILITY.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"TRACEABILITY.md: {total} requirements: {counts}")
    bad = [r for r in rows if "| GAP" in r or "| FAILED" in r or "| NOT RUN" in r]
    if unknown:
        print("Unknown tags:", unknown)
    if bad or unknown:
        print(f"{len(bad)} requirement(s) are GAP/FAILED/NOT RUN")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
