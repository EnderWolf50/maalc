"""The game's text for this run (#1014, ADR 0018): `text(key)` is the string the screen shows for a key, in the run's language.

The runner puts the language in the bot's environment (MAALC_GAME_LANGUAGE: `en` or `zh_cn`, runner/layers.py; the emulator is
always `en`); a bot no runner started has none and is English. The data is game_text.json, key -> {en, zh_cn} (and `"re": true` for a key whose strings are regexes: read with `regex`, not `text`),
written by tools/pc_zh_text.py. The English of a key is what the Agent matched before the keys existed, so English runs compare as they did.

What a caller compares the screen with is `text(key)` through ocrtext (`has`, `compact`), which compares CJK text as Simplified
and takes the OCR's measured misreads for what the screen has. A pattern is built from a key by `pattern(key)`.
"""

import json
import os
import re
from functools import lru_cache
from pathlib import Path

LANGUAGE_ENV = "MAALC_GAME_LANGUAGE"
LANGUAGES = ("en", "zh_cn")
DATA = Path(__file__).with_name("game_text.json")


@lru_cache(maxsize=1)
def _keys():
    return json.loads(DATA.read_text(encoding="utf-8"))["keys"]


def language():
    """`en` or `zh_cn`: this run's game language. A value the runner never sends is an error, not English."""
    value = os.environ.get(LANGUAGE_ENV, "en")
    if value not in LANGUAGES:
        raise ValueError(f"{LANGUAGE_ENV}={value!r}: not one of {', '.join(LANGUAGES)}")
    return value


def _entry(key):
    try:
        return _keys()[key]
    except KeyError:
        raise KeyError(f"no game text {key!r}") from None


def text(key):
    """The string of key in this run's language. A regex key (`"re": true` in the data) is read with `regex`: its string is a pattern, not what the screen shows."""
    entry = _entry(key)
    if entry.get("re"):
        raise ValueError(f"game text {key!r} is a regex: read it with regex()")
    return entry[language()]


def regex(key):
    """The pattern of a regex key in this run's language (a string of the data flagged `"re": true`)."""
    entry = _entry(key)
    if not entry.get("re"):
        raise ValueError(f"game text {key!r} is not a regex: read it with text()")
    return entry[language()]


def fill(key, *values):
    """The string of key with each `{n}` the game fills in replaced by values[n] ("Skill {0}" -> "Skill 2")."""
    out = text(key)
    for n, value in enumerate(values):
        out = out.replace("{%d}" % n, str(value))
    return out


def pattern(key, number=r"(\d{1,2})(?!\d)"):
    """The regex of key's text for a read that went through ocrtext.normalize: its words literal, any run of spaces a gap
    (`\\s*`), each `{0}` a number (`number`, one group) with a gap after it. The text is folded as ocrtext folds a read."""
    from ocrtext import normalize

    out = []
    for part in re.split(r"(\{\d\}|\s+)", normalize(text(key))):
        if re.fullmatch(r"\{\d\}", part):
            out.append(number + r"\s*")
        else:
            out.append(r"\s*" if part.isspace() else re.escape(part))
    return re.sub(r"(\\s\*)+", r"\\s*", "".join(out)).removesuffix(r"\s*")
