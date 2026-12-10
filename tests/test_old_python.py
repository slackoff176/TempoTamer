"""The code must run on Python 3.9-3.11 too, not only on the newest Python.

Python 3.12 relaxed f-strings: an expression inside f"..." may now contain "..." strings and
backslashes. Older Pythons reject that with a SyntaxError, so a file that passes every test on
3.12+ can fail to even start on the owner's 3.11. This test finds such f-strings on any version.
"""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = sorted((ROOT / "suno2daw").glob("*.py")) + sorted((ROOT / "tools").glob("*.py"))


def _outer_quote(seg: str) -> str:
    i = 0
    while seg[i].lower() in "frbu":
        i += 1
    return seg[i:i + 3] if seg[i:i + 3] in ('"""', "'''") else seg[i]


def test_fstrings_work_on_old_python():
    bad = []
    for f in FILES:
        src = f.read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(src)):
            if not isinstance(node, ast.JoinedStr):
                continue
            seg = ast.get_source_segment(src, node)
            if not seg or seg[0] not in "fFrRbBuU\"'":
                continue          # implicit concatenation pieces: checked through their parts
            quote = _outer_quote(seg)
            for part in node.values:
                if not isinstance(part, ast.FormattedValue):
                    continue
                expr = ast.get_source_segment(src, part.value) or ""
                if quote in expr or (len(quote) == 1 and quote * 3 in expr) or "\\" in expr:
                    bad.append(f"{f.name}:{node.lineno}: {expr[:60]}")
    assert not bad, "f-string expressions that only Python 3.12+ accepts:\n" + "\n".join(bad)
