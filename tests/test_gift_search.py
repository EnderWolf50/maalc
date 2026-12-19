import json
from pathlib import Path

import numpy as np

import gift_search as g

BASE = Path(__file__).resolve().parent.parent / "assets" / "resource" / "base"


def test_every_searchable_gift_has_its_icon_template():
    gifts = json.loads((BASE / "data" / "gift_search.json").read_text(encoding="utf-8"))["gifts"]
    # 1.118.1 added 9302 The Measure of Frost; 1.119.0 the six of pack 1129's own pool (9292, 9293, 9297-9300); 1.121.1
    # 9308-9313 (pack 1130's own pool, and 9313 of packs 1311 and 1408)
    assert len(gifts) == 333
    missing = [x["id"] for x in gifts if not (BASE / "image" / "GiftSearch" / f"{x['id']}.png").is_file()]
    assert not missing

YELLOW = (0, 195, 249)  # BGR of a tier bar (live 2026-10-16)


def grid(*marks, height=19):
    """A dark 1280x720 screen with tier bars: (column, bar top y, tier) per gift."""
    image = np.full((720, 1280, 3), (40, 30, 160), np.uint8)
    for col, top, tier in marks:
        x = g.CELL_X[col] - 30
        for k in range(tier):
            image[top:top + height, x + 6 * k:x + 6 * k + 3] = YELLOW
    return image


def test_gift_cells_from_tier_bars_in_reading_order():
    image = grid((1, 281, 3), (0, 281, 3), (0, 481, 2), (7, 560, 1))
    assert g.gift_cells(image) == [(g.CELL_X[0], 312, 3), (g.CELL_X[1], 312, 3), (g.CELL_X[0], 512, 2), (g.CELL_X[7], 591, 1)]


def test_gift_cells_skip_section_headers_and_cut_cells():
    # A section header's numeral is shorter (14 px); a cell scrolled half under the grid's edge has no full bars.
    image = grid((0, 245, 3), height=14)
    image[600:620, g.CELL_X[2] - 30:g.CELL_X[2] - 27] = YELLOW  # bars running into the grid's bottom edge
    assert g.gift_cells(image) == []


def bleed_tab():
    """The Bleed tab as the observation table lists it: 14 tier III, 17 tier II, 5 tier I gifts."""
    return [{"en": f"III {i}", "tier": 3} for i in range(14)] + [{"en": f"II {i}", "tier": 2} for i in range(17)] \
        + [{"en": f"I {i}", "tier": 1} for i in range(5)]


def near(got, want):
    return abs(got[0] - want[0]) <= 4 and abs(got[1] - want[1]) <= 4


def test_expected_cell_on_the_unscrolled_tab():
    # Live 2026-10-16, Bleed with nothing scrolled: III rows at y 313 and 391, II header at 452, II rows from 512.
    tab = bleed_tab()
    assert near(g.expected_cell(tab, "III 0"), (130, 313))
    assert near(g.expected_cell(tab, "III 9"), (213, 391))
    assert near(g.expected_cell(tab, "II 0"), (130, 512))
    assert near(g.expected_cell(tab, "II 15"), (714, 591))
    # Below the fold: after a 212 px scroll the II row 3 sat at 458 and the I row at 578.
    assert near(g.expected_cell(tab, "II 16"), (130, 458 + 212))
    assert near(g.expected_cell(tab, "I 4"), (464, 578 + 212))
    assert g.expected_cell(tab, "no such gift") is None


BAND = (150, 60, 50)  # BGR of a section header's blue band (live 2026-10-16: B - R about 50 across the grid)


def headers_screen(*bands):
    """A grid screen with section headers: (band top y, tier, band height) each, numerals 5 px below the band's top."""
    image = grid()
    for top, tier, height in bands:
        image[max(top, 240):top + height, 85:775] = BAND
        x = g.CELL_X[0] - 30
        for k in range(tier):
            image[max(top + 5, 240):top + 19, x + 6 * k:x + 6 * k + 3] = YELLOW
    return image


def test_section_headers_from_their_blue_bands():
    # Live 2026-10-16, Bleed scrolled 150 px: the II band at y 289-313, the I band at 568-592.
    image = headers_screen((289, 2, 25), (568, 1, 25))
    assert g.section_headers(image) == [(301, 2), (580, 1)]


def test_section_headers_skip_a_band_cut_by_the_grid_top():
    # Live: Keywordless scrolled 450 px shows only the bottom 11 rows of the II band, at the grid's top edge.
    assert g.section_headers(headers_screen((227, 2, 25))) == []
    assert g.section_headers(grid((0, 281, 3))) == []  # cells only


def test_cell_y_from_the_headers_on_screen():
    # Live 2026-10-16, Bleed scrolled 151 px: II header 301, I header 580; II rows at 362 and 441.
    tab, on_screen = bleed_tab(), [(301, 2), (580, 1)]
    assert abs(g.cell_y(tab, "II 0", on_screen) - 362) <= 2
    assert abs(g.cell_y(tab, "II 9", on_screen) - 441) <= 2
    assert abs(g.cell_y(tab, "I 0", on_screen) - 641) <= 2
    assert abs(g.cell_y(tab, "III 13", on_screen) - (391 - 151)) <= 2  # scrolled off the top
    assert abs(g.cell_y(tab, "III 13", [(580, 1)]) - (391 - 151)) <= 2  # from a lower section's header


def test_cell_y_trusts_the_gifts_own_header():
    # The account lacks a II gift and its section is a row short: the I header sits 79 px higher than the table says.
    assert abs(g.cell_y(bleed_tab(), "I 0", [(301, 2), (501, 1)]) - 562) <= 2


def test_cell_y_without_a_header_on_screen():
    assert g.cell_y(bleed_tab(), "II 0", []) is None


SMOKES = {"keyword": "Bleed", "tier": 3, "name": "Smokes and Wires"}
BASS = {"keyword": "Bleed", "tier": 2, "name": "Walking Bass"}
STAKE = {"keyword": "Bleed", "tier": 1, "name": "Grimy Iron Stake"}


def test_next_gift_follows_the_users_order():
    assert g.next_gift([SMOKES, BASS, STAKE], chosen=[], tried=[], count=(0, 3)) == SMOKES
    assert g.next_gift([SMOKES, BASS, STAKE], chosen=["Smokes and Wires"], tried=[SMOKES], count=(1, 3)) == BASS


def test_next_gift_skips_what_is_already_selected_or_was_not_found():
    # Selected before (an action run again on the same page): the panel lists it.
    assert g.next_gift([SMOKES, BASS], chosen=["Smokes and Wires"], tried=[], count=(1, 3)) == BASS
    # Not on the page or not affordable: tried once, never again.
    assert g.next_gift([SMOKES, BASS, STAKE], chosen=[], tried=[SMOKES, BASS], count=(0, 3)) == STAKE
    assert g.next_gift([SMOKES], chosen=[], tried=[SMOKES], count=(0, 3)) is None


def test_next_gift_stops_when_select_is_full():
    # Select 1/1: the rest of the list is left.
    assert g.next_gift([SMOKES, BASS], chosen=["Smokes and Wires"], tried=[SMOKES], count=(1, 1)) is None
    assert g.next_gift([SMOKES, BASS], chosen=[], tried=[], count=(3, 3)) is None


def test_next_gift_never_goes_past_three():
    # The game searches 3 at most (70/160/270 starlight); a misread m or an old file does not buy a 4th.
    assert g.next_gift([SMOKES, BASS, STAKE], chosen=[], tried=[], count=(3, 9)) is None
    assert g.next_gift([SMOKES, BASS, STAKE], chosen=[], tried=[], count=(2, 9)) == SMOKES


def test_select_count():
    assert g.select_count("Select 0/3") == (0, 3)
    assert g.select_count("Select 2 / 3") == (2, 3)
    assert g.select_count("Select") is None


def test_owned_starlight_before_and_after():
    # The Owned box reads "1315 -270 > 1045": owned, the selection's price, what is left.
    assert g.owned_starlight("1315-270", "1045") == (1315, 270, 1045)
    assert g.owned_starlight("1315-0", "1315") == (1315, 0, 1315)
    assert g.owned_starlight("1315-270", "1046") is None  # misread: the numbers must add up
    assert g.owned_starlight("", "1315") is None


def test_regenerating_the_search_table_gives_the_committed_file_when_it_is_unpacked():
    import pytest
    from local_dir import local_dir

    if not (unpack := local_dir("unpack")).joinpath("static").is_dir():
        pytest.skip("no unpacked game data")
    committed = (BASE / "data" / "gift_search.json").read_text(encoding="utf-8")
    release = json.loads(committed)["zh_release"]
    if not local_dir("llc").joinpath(f"{release}.zip").is_file():
        pytest.skip("no Chinese names release downloaded")
    pytest.importorskip("opencc", reason="opencc is in the unpack group: `uv sync --group unpack` to run this check")
    import gift_search_table  # noqa: PLC0415

    assert gift_search_table.build(unpack, release) == committed  # run `tools/gift_search_table.py` when this fails
