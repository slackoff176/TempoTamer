"""Interface language (中文 / English).

The language is fixed for the whole run and chosen in this order:
  1. the TEMPOTAMER_LANG environment variable ("zh" or "en"),
  2. the choice saved from the interface (~/.tempotamer/settings.json),
  3. the system language: Chinese systems get Chinese, everything else English.

Source strings are the Chinese text; ``tr("中文 {0}", x)`` returns the English template from
data/i18n_en.json when the language is English, then fills in the arguments with str.format.
"""
from __future__ import annotations

import json
import locale
import os
import sys
from pathlib import Path

SETTINGS = Path.home() / ".tempotamer" / "settings.json"
_EN_FILE = Path(__file__).resolve().parent / "data" / "i18n_en.json"


def _system_lang() -> str:
    if sys.platform == "win32":
        try:
            import ctypes
            lid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            return "zh" if (lid & 0x3FF) == 0x04 else "en"
        except Exception:
            pass
    for name in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        v = os.environ.get(name, "")
        if v:
            return "zh" if v.lower().startswith("zh") else "en"
    try:
        loc = (locale.getlocale()[0] or "").lower()
    except Exception:
        loc = ""
    return "zh" if loc.startswith("zh") or "chinese" in loc else "en"


def saved_lang() -> str | None:
    try:
        v = json.loads(SETTINGS.read_text(encoding="utf-8")).get("lang")
        return v if v in ("zh", "en") else None
    except Exception:
        return None


def save_lang(lang: str) -> None:
    data = {}
    try:
        data = json.loads(SETTINGS.read_text(encoding="utf-8"))
    except Exception:
        pass
    data["lang"] = lang
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _pick() -> str:
    v = os.environ.get("TEMPOTAMER_LANG", "").lower()[:2]
    if v in ("zh", "en"):
        return v
    return saved_lang() or _system_lang()


LANG = _pick()
_EN: dict = {}
if LANG == "en":
    try:
        _EN = json.loads(_EN_FILE.read_text(encoding="utf-8"))
    except Exception:
        _EN = {}


def tr(text: str, *args) -> str:
    """Translate a Chinese source string (a str.format template when args are given)."""
    if LANG == "en":
        text = _EN.get(text, text)
    return text.format(*args) if args else text
