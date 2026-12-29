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


# -- theme packs ---------------------------------------------------------------------------------------------------------

@functools.cache
def _pack_cn():
    """{English name: LLC's Simplified name} of the theme packs the data tool names (data/theme_pack_names.json)."""
    return {row["en"]: row["cn"] for row in _data("theme_pack_names.json")["packs"].values() if row.get("cn")}


def pack_shown(english):
    """The name the theme pack page shows for a pack: LLC's Simplified name in a Chinese run, the English name otherwise and
    for a pack LLC's text lacks."""
    return _pack_cn().get(english, english) if chinese() else english


def pack_english(shown):
    """The data file's name of the pack the page shows under `shown`; a name no pack has, as it is."""
    if not chinese():
        return shown
    return next((en for en, cn in _pack_cn().items() if cn == shown), shown)


RERUN_EN = " BokGak"  # the client's English: a re-run copy's name is its original's and this, and its card shows it as a line


def rerun():
    """The small line a re-run copy's card shows under its title, and what its name adds to its original's: ` BokGak` in the
    client's English, LLC's ` 复刻` in a Chinese run (what each of the seven copies' names adds to its original's)."""
    if not chinese():
        return RERUN_EN
    cn = _pack_cn()
    added = {cn[n][len(cn[n[:-len(RERUN_EN)]]):] for n in cn if n.endswith(RERUN_EN) and n[:-len(RERUN_EN)] in cn}
    return added.pop() if len(added) == 1 else RERUN_EN


def packs_shown(plan, packs, event_packs, title_art):
    """The plan's weights, the data file's packs (name -> floors), its event packs and its title art reads (read -> pack), each
    pack by the name the page shows (pack_shown): what rank_packs matches a card's title against. English: as they are."""
    if not chinese():
        return plan, packs, event_packs, title_art
    return ({**plan, "weights": {pack_shown(n): w for n, w in plan["weights"].items()}},
            {pack_shown(n): floors for n, floors in packs.items()},
            {pack_shown(n) for n in event_packs},
            {read: pack_shown(n) for read, n in title_art.items()})


# -- events --------------------------------------------------------------------------------------------------------------

EVENT_KEY = 30  # the last characters of a Chinese story a table event is keyed by (the English key is its last 60 letters and digits)


def event_table():
    """data/event_table.json's events (spec 03 section 10, #93) as the run's screen shows them: in English as they are; in a
    Chinese run each event keyed by the end of its LLC story and each option's text and hint LLC's Simplified
    (data/event_text.json), the option's kind, gifts and ids unchanged. An event LLC's text does not cover is left out."""
    return _events(game_text.language())


@functools.cache
def _events(language):
    events = _data("event_table.json")["events"]
    if language == "en":
        return events
    from ocrtext import compact

    text = _data("event_text.json")["events"]
    out = []
    for e in events:
        row = text.get(str(e["id"]), {})
        key = compact(row.get("story_cn", ""))[-EVENT_KEY:]
        shown = row.get("options", [])
        if not key or len(shown) != len(e["options"]) or not all(o.get("text_cn") for o in shown):
            continue
        out.append({**e, "key": key, "options": [{**o, "text": s["text_cn"], "hint": s["hint_cn"]}
                                                 for o, s in zip(e["options"], shown)]})
    return out


# -- trials --------------------------------------------------------------------------------------------------------------

def trial_shown(english, entry):
    """The name a trial card shows for the trial of data/trials.yaml named `english` (its `entry`): LLC's Simplified name in a
    Chinese run (data/trial_text.json by the trial's id), English otherwise."""
    if not chinese():
        return english
    return _data("trial_text.json")["trials"].get(entry["id"], {}).get("cn") or english


def trials_shown(pool):
    """{English name: the name the card shows} of a pool of trials (rewards.trials_of)."""
    return {n: trial_shown(n, t) for n, t in pool.items()}


def trials_by_shown(pool):
    """{the name the card shows: the trial} of a pool of trials: the table rewards.read_trial looks a card's name up in."""
    shown = trials_shown(pool)
    return {shown[n]: t for n, t in pool.items()}
