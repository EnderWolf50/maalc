"""The names the mirror's lookups compare the screen with, by game language (#1017, ADR 0018): gifts, theme packs, trials, events.

English is what the Agent matched before (the data files' English names); the PC client in Simplified Chinese shows LLC's text,
which the data files carry as `cn` (gift_text.json, theme_pack_names.json, trial_text.json, event_text.json).
"""

from pathlib import Path

import pytest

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
