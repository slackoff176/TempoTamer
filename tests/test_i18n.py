"""Every Chinese string shown to users has an English translation with the same placeholders."""
import ast
import json
import re
from pathlib import Path

PKG = Path(__file__).resolve().parents[1] / "suno2daw"
EN = json.loads((PKG / "data" / "i18n_en.json").read_text(encoding="utf-8"))
CJK = re.compile("[一-鿿]")
NOT_TEXT = {r"\s*[\(（].*$"}  # a regex, not shown to users
PH = re.compile(r"(?<!\{)(\{\d+[^{}]*\})(?!\})")


def _tr_keys():
    for f in PKG.glob("*.py"):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "_tr" and n.args \
                    and isinstance(n.args[0], ast.Constant):
                yield f.name, n.args[0].value


def test_every_string_translated():
    missing = [(f, k[:50]) for f, k in _tr_keys() if k not in EN and k not in NOT_TEXT and CJK.search(k)]
    assert not missing, missing


def test_placeholders_match():
    bad = [k[:40] for k, v in EN.items() if sorted(set(PH.findall(k))) != sorted(set(PH.findall(v)))]
    assert not bad, bad
    assert not [v[:40] for v in EN.values() if CJK.search(v)]


def test_no_bare_chinese_left():
    """Chinese text outside _tr(...) would stay Chinese in the English interface."""
    left = []
    for f in PKG.glob("*.py"):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        parents = {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and CJK.search(n.value):
                p = parents.get(n)
                if isinstance(p, ast.Expr) or (isinstance(p, ast.Call) and getattr(p.func, "id", "") == "_tr"):
                    continue
                if f.name == "gui.py" and n.value in ("中文", "正在切换到中文…") or "正在切换到中文" in n.value:
                    continue
                left.append((f.name, n.lineno, n.value[:30]))
    assert not left, left
