"""The names the mirror's lookups compare the screen with, by game language (#1017, ADR 0018): gifts, theme packs, trials, events.

English is what the Agent matched before (the data files' English names); the PC client in Simplified Chinese shows LLC's text,
which the data files carry as `cn` (gift_text.json, theme_pack_names.json, trial_text.json, event_text.json).
"""

import json
from pathlib import Path

import pytest
import yaml

import actions
import game_text
import gift_cells
import names

DATA = Path(__file__).resolve().parent.parent / "assets/resource/base/data"
ZH = "zh_cn"


@pytest.fixture
def language(monkeypatch):
    """Run in a game language: its name, the gift tables rebuilt for it, and back to English after."""
    def use(value):
        monkeypatch.setenv(game_text.LANGUAGE_ENV, value)
        actions.reload_gifts()
    yield use
    monkeypatch.delenv(game_text.LANGUAGE_ENV, raising=False)
    actions.reload_gifts()


def test_a_gift_is_shown_under_its_english_name_in_an_english_run_and_llc_s_simplified_name_in_a_chinese_one(language):
    assert names.gift_shown(9001, "Hellterfly's Dream") == "Hellterfly's Dream"
    language(ZH)
    assert names.gift_shown(9001, "Hellterfly's Dream") == "地狱蝶之梦"


def test_every_gift_a_cell_may_show_has_a_simplified_name_of_its_own(language):
    language(ZH)
    shown = [names.gift_shown(e["id"], e["en"]) for e in gift_cells.load()]
    assert len(shown) == len(set(shown)) == 475
    assert all(any("一" <= c <= "鿿" for c in s) for s in shown)  # no gift fell back to English


def test_the_name_plate_tables_are_keyed_by_the_run_s_language(language):
    assert actions.GIFT_IDS["Hellterfly's Dream"] == 9001 and "地狱蝶之梦" not in actions.GIFT_IDS
    language(ZH)
    assert actions.GIFT_IDS["地狱蝶之梦"] == 9001 and "Hellterfly's Dream" not in actions.GIFT_IDS
    assert actions.GIFT_NAMES[9001] == "Hellterfly's Dream"  # the log keeps its English


@pytest.mark.parametrize("plate", ["地狱蝶之梦", "地獄蝶之夢", "地狱蝶之夢"])
def test_a_chinese_plate_names_its_gift_whichever_glyphs_the_ocr_read(language, plate):
    language(ZH)
    assert gift_cells.name_id(plate, actions.GIFT_IDS) == 9001


def test_a_gift_of_the_teams_list_is_shown_as_the_page_names_it(language):
    assert names.gift_shown_by_name("Hellterfly's Dream") == "Hellterfly's Dream"
    language(ZH)
    assert names.gift_shown_by_name("Hellterfly's Dream") == "地狱蝶之梦"
    assert names.gift_shown_by_name("A Gift No Table Has") == "A Gift No Table Has"


# -- theme packs ---------------------------------------------------------------------------------------------------------

PACKS = yaml.safe_load((DATA / "theme_packs.yaml").read_text(encoding="utf-8"))
PACK_NAMES = json.loads((DATA / "theme_pack_names.json").read_text(encoding="utf-8"))["packs"]


def test_a_theme_pack_is_shown_under_the_name_of_the_run_s_language(language):
    assert names.pack_shown("The Forgotten") == "The Forgotten"
    language(ZH)
    assert names.pack_shown("The Forgotten") == "被遗忘者们"
    assert names.pack_english("被遗忘者们") == "The Forgotten" and names.pack_english("Not A Pack") == "Not A Pack"


def test_every_theme_pack_of_the_data_file_has_a_name_of_its_own_in_each_language(language):
    for lang in ("en", ZH):
        language(lang)
        shown = [names.pack_shown(n) for n in PACKS["packs"]]
        assert len(set(shown)) == len(PACKS["packs"]), lang
    assert all(names.pack_shown(n) == PACK_NAMES[str(PACKS["pack_ids"][n])]["cn"] for n in PACKS["packs"])


def test_a_pack_llc_does_not_name_is_shown_in_english(language, monkeypatch):
    language(ZH)
    monkeypatch.setattr(names, "_pack_cn", lambda: {"Spring Cultivation": "春日培育"})  # the data tool wrote no name for the other
    assert names.pack_shown("Spring Cultivation") == "春日培育"
    assert names.pack_shown("Brand New Pack") == "Brand New Pack"


def test_the_line_a_re_run_card_shows_is_the_suffix_of_its_name_in_each_language(language):
    assert names.rerun() == " BokGak"
    language(ZH)
    assert names.rerun() == " 复刻"
    copies = [n for n in PACKS["packs"] if n.endswith(" BokGak")]
    assert len(copies) == 6
    for copy in copies:
        assert names.pack_shown(copy) == names.pack_shown(copy[:-len(" BokGak")]) + names.rerun(), copy


def test_a_plan_and_the_packs_it_weighs_are_re_keyed_by_the_shown_names(language):
    plan = {"weights": {"The Forgotten": 3, "Not In The File": 1}, "threshold": 2}
    args = (plan, {"The Forgotten": {"N": [1]}}, {"Spring Cultivation"}, {"MADNESS": "Line 1"})
    assert names.packs_shown(*args) == args  # English: as it is
    language(ZH)
    shown_plan, packs, event_packs, art = names.packs_shown(*args)
    assert shown_plan == {"weights": {"被遗忘者们": 3, "Not In The File": 1}, "threshold": 2}  # a name with no pack stays as it is
    assert packs == {"被遗忘者们": {"N": [1]}}
    assert event_packs == {names.pack_shown("Spring Cultivation")}
    assert art == {"MADNESS": names.pack_shown("Line 1")}


# -- events --------------------------------------------------------------------------------------------------------------

def table(language_name):
    import names as n
    return n._events(language_name)


def test_an_english_run_reads_the_event_table_as_the_file_has_it():
    assert [e["id"] for e in names.event_table()] == [e["id"] for e in json.loads((DATA / "event_table.json").read_text(encoding="utf-8"))["events"]]


def test_a_chinese_run_keys_each_event_by_the_end_of_its_llc_story_and_shows_llc_s_option_text(language):
    language(ZH)
    english = {e["id"]: e for e in table("en")}
    shown = names.event_table()
    assert len(shown) == len(english) == 212  # LLC's text covers every event of the table
    one = next(e for e in shown if e["id"] == 108201)
    assert one["options"][0]["text"] and not one["options"][0]["text"].isascii()
    assert all(0 < len(e["key"]) <= 30 for e in shown)
    for e in shown:  # what the pick ranks by stays: the English entry's kind and gifts
        assert [(o["kind"], o.get("gifts"), o.get("gift_ids")) for o in e["options"]] == \
            [(o["kind"], o.get("gifts"), o.get("gift_ids")) for o in english[e["id"]]["options"]]


def test_every_option_ranks_the_same_by_its_chinese_hint_as_by_its_english_one(language):
    import rewards
    keywords = ("Burn", "Poise", "Keywordless")
    english = {(e["id"], i, k): (rewards._rank("", o, k), rewards._rank(o["hint"], None, k)[0])
               for e in table("en") for i, o in enumerate(e["options"]) for k in keywords}
    language(ZH)
    for e in names.event_table():
        for i, o in enumerate(e["options"]):
            for k in keywords:
                by_entry, by_text = english[e["id"], i, k]
                assert rewards._rank("", o, k) == by_entry, (e["id"], i, k)
                assert rewards._rank(o["hint"], None, k)[0] == by_text, (e["id"], i, k)  # an option no entry matches: its hint


def test_a_chinese_event_page_is_found_by_its_story_end_and_each_option_by_its_text(language):
    import rewards
    language(ZH)
    events = names.event_table()
    event = next(e for e in events if e["id"] == 108201)
    story = json.loads((DATA / "event_text.json").read_text(encoding="utf-8"))["events"]["108201"]["story_cn"]
    found = rewards.match_event(story[-40:].replace("\n", " "), events)
    assert found == event["options"]
    o = event["options"][1]
    assert rewards._entry(o["text"] + " " + o["hint"][:10], found) is o


def test_the_factory_s_chinese_question_takes_no(language):
    language(ZH)
    questions = yaml.safe_load((DATA / "events.yaml").read_text(encoding="utf-8"))
    assert questions["<您热爱自身所处的这座都市吗？>"] == questions["<您热爱自身所处的都市吗？>"] == "不是。"
    import rewards
    assert rewards.pick_choice(["是。", "不是。"], "Burn", questions["<您热爱自身所处的这座都市吗？>"]) == 1


def test_trials_by_shown_keys_each_trial_by_the_name_its_card_shows(language):
    # a boss gift page's pool: rewards.read_trial looks a card's name up in this table
    import rewards
    table = yaml.safe_load((DATA / "trials.yaml").read_text(encoding="utf-8"))
    pool = rewards.trials_of(table, 12)
    assert pool
    language("en")
    assert names.trials_by_shown(pool) == pool
    language(ZH)
    shown = names.trials_by_shown(pool)
    assert len(shown) == len(pool) and not set(shown) & set(pool)
    assert {t["id"] for t in shown.values()} == {t["id"] for t in pool.values()}
