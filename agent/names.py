"""The names the mirror's lookups compare the screen with, by game language (#1017, ADR 0018).

Gifts, theme packs, trials and events are found by name: the data files name them in English, and the PC client in Simplified
Chinese (LLC's text) shows the Simplified original of each name, which the data files carry as `cn` (gift_text.json,
theme_pack_names.json, trial_text.json, event_text.json). Every function here answers in the run's game language
(game_text.language(), read per call) and answers with the English text in an English run, so the English runs compare as they did.
The data files' English stays the identifier: ids, the team's lists, the settings and the logs name things in English.

Names are compared through ocrtext (`compact` folds CJK to Simplified), so a Traditional or misread glyph still names the same thing.
"""

import functools
import json

import game_text
from settings import data_dir, gift_tables


def chinese():
    """Whether this run's screen is Simplified Chinese (the PC client with LLC): the names are LLC's."""
    return game_text.language() == "zh_cn"


@functools.cache
def _data(name):
    return json.loads((data_dir() / name).read_text(encoding="utf-8"))


# -- gifts ---------------------------------------------------------------------------------------------------------------

def gift_shown(gift_id, english):
    """The name the screen shows for gift `gift_id` (its English name `english`): LLC's Simplified name in a Chinese run, English
    otherwise and for a gift LLC's text lacks."""
    if not chinese():
        return english
    return _data("gift_text.json")["gifts"].get(str(gift_id), {}).get("cn") or english


@functools.cache
def _search_ids():
    return {g["en"]: g["id"] for g in gift_tables()[0]}


def gift_shown_by_name(english):
    """gift_shown of a gift the Gift Search table (and so a team's gift list) names in English; an unknown name as it is."""
    gift_id = _search_ids().get(english)
    return english if gift_id is None else gift_shown(gift_id, english)
