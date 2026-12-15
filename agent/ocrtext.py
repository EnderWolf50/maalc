"""OCR text normalisation: one way to compare what the game shows with what the code expects (#138).

OCR reads full-width forms, odd case, accents and stray or missing spaces; compare normalised text on both sides.
"""

import json
import re
import unicodedata
from pathlib import Path

import game_text

LOOKALIKE = str.maketrans("OoDQIl|SsBZz", "000011155822")
FRACTION = re.compile(r"(\d+)\s*/\s*(\d+)")  # "n / m": a count, a cap or a before and after


def _fold_table():
    """What each CJK character folds to (cjk_fold.json, written by tools/pc_zh_text.py): a Traditional one to its Simplified one,
    then the OCR's measured misreads to the character the screen has. A character folds once, to where both steps send it."""
    fold = json.loads(Path(__file__).with_name("cjk_fold.json").read_text(encoding="utf-8"))
    misreads = fold["misreads"]
    table = {ord(k): misreads.get(v, v) for k, v in fold["simplify"].items()}
    table.update({ord(k): v for k, v in misreads.items() if ord(k) not in table})
    return table


FOLD = _fold_table()


def fold(s):
    """CJK text as Simplified, the OCR's measured misreads as what the screen has: LLC's text on the PC is Simplified, and a read
    may come out Traditional or with a character the OCR got wrong. Nothing else changes."""
    return s.translate(FOLD)


def normalize(s):
    """NFKC, case folded, CJK folded to Simplified (fold), accents dropped (Ryōshū -> ryoshu), runs of spaces as one."""
    s = unicodedata.normalize("NFKD", fold(unicodedata.normalize("NFKC", s or "").casefold()))
    return " ".join("".join(c for c in s if not unicodedata.combining(c)).split())


def compact(s):
    """normalize(s) without anything but letters and digits: OCR drops and adds spaces and dots."""
    return "".join(c for c in normalize(s) if c.isalnum())


def has(text, *phrases):
    """Whether any of phrases shows in text, both compacted ("Leave the shop" in "LEAVE THESHOP?")."""
    t = compact(text)
    return any(compact(p) in t for p in phrases)


def has_key(read, *keys):
    """Whether any of the game texts of keys (game_text.json) shows in read: has() with the words of this run's game language."""
    return has(read, *(game_text.text(k) for k in keys))


def floor_number(text, english_label=None):
    """The floor a title or result line names ("SELECT FLOOR 12 THEME PACK" -> 12, "选择12层主题卡包" -> 12); None when it shows no number.

    Two digits: the mirror runs to 15 floors (#383). `english_label` is for an English read only: the regex before the number, case
    folded, a caller's tolerance for the OCR's misreads of "Floor" (r"fl[a-z]*"). Another language ignores it and reads game
    text's floor.number.
    """
    if game_text.language() == "en":
        rx = (english_label or game_text.text("floor.word")) + r"\s*(\d{1,2})(?!\d)"
    else:
        rx = game_text.pattern("floor.number")
    m = re.search(rx, normalize(text))
    return int(m[1]) if m else None


def fraction(text):
    """(n, m) of the first "n / m" in text, or None."""
    found = FRACTION.search(text)
    return (int(found[1]), int(found[2])) if found else None


def fractions(text):
    """Every "n / m" in text, left to right, as (n, m)."""
    return [(int(n), int(m)) for n, m in FRACTION.findall(text)]


def only_fraction(texts, cap):
    """n of the one "n / cap" in the strings texts; None when there is none, more than one or another cap."""
    found = fractions(" ".join(texts))
    return found[0][0] if len(found) == 1 and found[0][1] == cap else None


def digits(text):
    """The number a read of a digits-only ROI stands for, look-alike letters as digits (33O2 -> 3302); None without a digit (#82).

    Only for a ROI that holds nothing but a number: a word's O, l or S would turn into digits.
    """
    if not any(c.isdigit() for c in text):
        return None
    return int("".join(c for c in unicodedata.normalize("NFKC", text).translate(LOOKALIKE) if c.isdigit()))
