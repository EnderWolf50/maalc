import struct
import zlib
from pathlib import Path

import numpy as np
import pytest
import yaml
from PIL import Image

import shop as s

# Grid crops of live 1280x720 captures (written by recovery.png: one IDAT, filter 0), and where each sat on screen.
CROPS = Path(__file__).resolve().parent / "shop"
SCREENS = Path(__file__).resolve().parent / "screens"
CROP_AT = {
    "fuse_spiderweb": (620, 236),  # live 2026-10-18 (probe capture rec/m3/fuse-140): Spiderweb Entangled in Red first
    "fuse": (620, 236),  # tests/screens/ShopFuse.png
    "fuse_recipe": (620, 236),  # tests/screens/ShopFuseRecipe.png (#103): the owned row sits at y 427
    "fuse_tooltip": (620, 236),  # a tooltip (Hellterfly's Dream's) over the first row's right half and the row under it (#297)
    # #378: frames of the 2026-11-04 recording (F5), the list scrolled to its end: a third-row cell's tooltip down over Fuse,
    # and a last-column cell's, shifted left at the screen's edge
    "fuse_tooltip_low": (620, 200),
    "fuse_tooltip_edge": (620, 200),
    # #378: a frame of the 2026-11-04 recording (F3, 07:03:31), the list at its top: Twinkling Vestige (III) first, then A
    # Certain Philosophy (EX, 9799) dimmed under its red "Unselectable" tag, then the III run
    "fuse_ex": (620, 200),
    # #449: the GET! popup after F2's second fusion of the same recording (06:55:57): A Certain Philosophy, the green "EX" at
    # its icon's top left where a gift's yellow numeral goes, its name plate yellow
    "get_ex": (300, 160),
    # #451: GET! popups of the 2026-11-06 recording (#449's acceptance), each its first frame, still sliding in from the lower
    # right: Talisman Bundle (I, 9 px right, 5 px low and 2 rows short of its place), and the gifts three fusions made, Old
    # Wooden Doll (II), Finifugality (III) and Thrill (IV), 1 to 2 px right
    **{name: (300, 160) for name in ("get_i", "get_ii", "get_iii", "get_iv")},
    # The fuse page's slots and first two columns (#77): live 2026-10-18 (probe capture rec/m3/fuse-152), Spiderweb tapped
    # in; captures/97 (2 in, a tooltip over the grid), Super Shop captures/172 (cells 5 and 6 in) and 169 (empty).
    "fuse_one_in": (180, 165),
    "fuse_two_in": (180, 165),
    "fuse_super_two_in": (180, 165),
    "fuse_super_open": (180, 165),
    # The Forecasts row of live 2026-10-23 captures (1080p scaled to 720p, #285): a shop's I + II + I (II Guaranteed, 90%)
    # and a Super Shop's II + II + III (IV Guaranteed, 90%).
    "forecast_shop_ii": (180, 165),
    "forecast_super_iv": (180, 165),
    "sell": (620, 200),  # live 2026-10-16 (probe capture s29/025_sell): the sell page of ShopFuse.png's gifts
    "offers": (560, 210),  # tests/screens/Shop.png
    "offers_super": (560, 210),  # tests/screens/SuperShop.png
    "offers_super_scrolled": (560, 210),  # the same shop scrolled 150 px (live 2026-10-15, probe capture 163): its last two offers show
    "offers_red": (560, 210),  # live (probe capture s28/013): Fragment of Hellfire, a red gem, 400 orange
    "offers_short": (560, 210),  # live 2026-10-18 (probe capture live-all/f/shopd_2590.6): 106 Cost, 3 offers tagged Not Enough Cost
    # Map nodes (test_map_shop.py): 200 px around the node, live 2026-10-18 probe capture live2/f (map_f2_c, map_f1_c, map_f1_a)
    "map_shop_cyan": (230, 45),
    "map_shop_orange": (230, 45),
    "map_event_orange": (226, 44),
    # The shop's "+" variant on hard floors (#287): the 120 px window around the node, live captures of 2026-10-22; the notshop
    # ones are the slots that scored highest on its templates among 1187 others
    **{name: (270, 85) for name in ("map_shop_plus0", "map_shop_plus1", "map_shop_plus2", "map_shop_plus3", "map_shop_plus4",
                                    "map_shop_plus5", "map_shop_torn", "map_notshop0", "map_notshop1", "map_notshop2",
                                    "map_notshop3")},
}
OWNED, OFFER = 1.1, 0.8  # a gift icon's size on the fuse / sell pages and on the offers, over its GiftSearch template's


def screen_with(name):
    """A black 1280x720 BGR screen with the crop tests/shop/<name>.png back in its place."""
    data = (CROPS / f"{name}.png").read_bytes()
    w, h = struct.unpack(">II", data[16:24])
    rows = np.frombuffer(zlib.decompress(data[8 + 25 + 8:-12 - 4]), np.uint8).reshape(h, 1 + w * 3)
    x, y = CROP_AT[name]
    image = np.zeros((720, 1280, 3), np.uint8)
    image[y:y + h, x:x + w] = rows[:, 1:].reshape(h, w, 3)[:, :, ::-1]
    return image


@pytest.mark.parametrize("name, scale, cells, tiers", [
    ("fuse_spiderweb", OWNED, [(678 + 96 * c, 294) for c in range(5)], [3, 2, 2, 1, 1]),
    ("fuse_recipe", OWNED, [(678 + 96 * c, 427) for c in range(5)], [1, 4, 4, 3, 3]),
    ("fuse_recipe", OWNED, [(678, 293)], [4]),  # the Fusion Available cell
    ("offers", OFFER, [(624, 265), (778, 265), (932, 265), (1086, 265), (624, 418)], [None, 1, 2, 2, 2]),  # a skill first
    ("offers_super", OFFER, [(624 + 154 * c, 418) for c in range(4)], [2, 1, 1, 1]),  # flames and a sun by the numerals
])
def test_tier_is_read_from_the_cells_numerals(name, scale, cells, tiers):
    image = screen_with(name)
    assert [s.tier(s.cell_crop(image, x, y, scale)) for x, y in cells] == tiers


def test_can_spend_keeps_the_reserve():
    assert s.can_spend(300, 200, 100)
    assert not s.can_spend(299, 200, 100)


@pytest.mark.parametrize("mode, cost, reserve, dead, plan", [
    ("none", 3000, 0, 3, None),
    ("full", 100, 0, 0, ("full", 1)),
    ("full", 199, 100, 0, None),  # heal all only at Cost >= 100 + reserve
    ("revive", 3000, 0, 0, None),  # nobody dead
    ("revive", 3000, 0, 2, ("revive", 2)),
    ("revive", 250, 0, 3, ("revive", 2)),  # as many as the Cost pays for
    ("revive", 250, 100, 3, ("revive", 1)),
    ("revive", 150, 100, 3, None),
])
def test_heal_plan(mode, cost, reserve, dead, plan):
    assert s.heal_plan(mode, cost, reserve, dead, 100) == plan


# Skill replacement (#455): the swap table as data/shop.yaml holds it, and the team's entries in the settings' shape.
SWAPS = yaml.safe_load((Path(__file__).resolve().parents[1] / "assets/resource/base/data/shop.yaml").read_text(encoding="utf-8"))["skill_replacement"]


def skill_entry(sinner, s1, s2, s3, s1_s3_first=True):
    """One entry of a team's skill_replacement.sinners (docs/spec/04-settings.md section 9)."""
    return {"sinner": sinner, "target": {"s1": s1, "s2": s2, "s3": s3}, "s1_s3_first": s1_s3_first}


@pytest.mark.parametrize("target, owned, first, wanted", [
    ((3, 2, 1), (3, 2, 1), True, []),  # the game's deck: nothing to do
    ((2, 2, 2), (3, 2, 1), True, ["s1_s3"]),
    ((1, 3, 2), (3, 2, 1), True, ["s1_s3", "s1_s2"]),  # two kinds count: s1_s3_first orders them
    ((1, 3, 2), (3, 2, 1), False, ["s1_s2", "s1_s3"]),
    ((1, 3, 2), (2, 2, 2), True, ["s1_s2"]),  # after one s1_s3: skill 3 is at its target
    ((3, 0, 3), (3, 1, 2), True, ["s2_s3"]),
    ((3, 0, 3), (3, 2, 1), False, ["s2_s3"]),  # one kind: the order does not matter
    ((1, 3, 2), (3, 2, 0), True, ["s1_s2"]),  # SKILL 3x0, 5 cards: skill 3 locked under Uptie 3, only s1_s2 (#264)
    ((2, 2, 2), (3, 2, 0), True, []),  # locked and skill 2 at its target: nothing the game lets it do
    ((2, 2, 2), (1, 3, 2), True, []),  # off the path (changed by hand): no swap lowers a skill back
])
def test_swaps_wanted(target, owned, first, wanted):
    assert s.swaps_wanted(dict(zip(("s1", "s2", "s3"), target)), owned, first, SWAPS) == wanted


def fixed_swaps(s1, s2, s3):
    """The swaps #264 says a target takes from 3/2/1: s1_s2 x(S2-2) and s1_s3 x(S3-1) when S2 > 2, else s2_s3 x(2-S2) and
    s1_s3 x(3-S1)."""
    counts = {"s1_s2": s2 - 2, "s1_s3": s3 - 1} if s2 > 2 else {"s2_s3": 2 - s2, "s1_s3": 3 - s1}
    return {k: n for k, n in counts.items() if n}


@pytest.mark.parametrize("first", [True, False])
def test_following_the_wanted_swaps_from_the_games_deck_reaches_every_target_with_its_fixed_swaps(first):
    # #455 graft 4: every target the settings allow (total 6, S1 <= 3, S3 >= 1: 18 of them), one swap a slot, each time the
    # first one wanted, reaches the target and uses exactly the swaps #264 fixes for it, in either order.
    targets = [(s1, 6 - s1 - s3, s3) for s1 in range(4) for s3 in range(1, 7) if 6 - s1 - s3 >= 0]
    assert len(targets) == 18
    for target in targets:
        goal, owned, used = dict(zip(("s1", "s2", "s3"), target)), (3, 2, 1), {}
        while wanted := s.swaps_wanted(goal, owned, first, SWAPS):
            owned = s.after_swap(owned, wanted[0], SWAPS)
            used[wanted[0]] = used.get(wanted[0], 0) + 1
        assert (owned, used) == (target, fixed_swaps(*target)), target


def test_after_swap_moves_one_card():
    assert s.after_swap((3, 2, 1), "s1_s3", SWAPS) == (2, 2, 2)
    assert s.after_swap([3, 2, 0], "s1_s2", SWAPS) == (2, 3, 0)


LIT = {"s1_s2": True, "s2_s3": True, "s1_s3": True}
PRICES = {"s1_s2": 45, "s2_s3": 75, "s1_s3": 120}


def test_skill_choice_falls_to_the_next_swap_when_the_first_is_too_dear():
    ryoshu = skill_entry("Ryōshū", 1, 3, 2)  # s1_s3 first, then s1_s2
    assert s.skill_choice(ryoshu, (3, 2, 1), LIT, PRICES, 220, 100, SWAPS) == ("s1_s3", 120)
    assert s.skill_choice(ryoshu, (3, 2, 1), LIT, PRICES, 160, 100, SWAPS) == ("s1_s2", 45)  # 160 - 120 breaks the 100 reserve
    assert s.skill_choice(ryoshu, (3, 2, 1), LIT, PRICES, 144, 100, SWAPS) is None  # 144 - 45 breaks it too
    assert s.skill_choice(skill_entry("Ryōshū", 1, 3, 2, False), (3, 2, 1), LIT, PRICES, 500, 0, SWAPS) == ("s1_s2", 45)


def test_skill_choice_buys_nothing_when_the_cost_is_unread_and_skips_a_price_that_is():
    ryoshu = skill_entry("Ryōshū", 1, 3, 2)
    assert s.skill_choice(ryoshu, (3, 2, 1), LIT, PRICES, None, 0, SWAPS) is None  # #455: nothing when the Cost does not read
    assert s.skill_choice(ryoshu, (3, 2, 1), LIT, {**PRICES, "s1_s3": None}, 500, 0, SWAPS) == ("s1_s2", 45)
    assert s.skill_choice(ryoshu, (3, 2, 1), LIT, {**PRICES, "s1_s3": None, "s1_s2": None}, 500, 0, SWAPS) is None


def test_skill_choice_takes_the_screens_price_and_only_a_lit_option():
    gregor = skill_entry("Gregor", 1, 3, 2)
    # Locked skill 3 (#453: 75 and 120 dim): only s1_s2 is wanted at all.
    assert s.skill_choice(gregor, (3, 2, 0), {"s1_s2": True, "s2_s3": False, "s1_s3": False}, PRICES, 350, 0, SWAPS) == ("s1_s2", 45)
    # A wanted option dim for another reason (unseen: a Cost too short) is passed over for the next.
    assert s.skill_choice(gregor, (3, 2, 1), {**LIT, "s1_s3": False}, PRICES, 350, 0, SWAPS) == ("s1_s2", 45)
    # The price on screen wins over the data file's (#455 以畫面為準).
    assert s.skill_choice(gregor, (3, 2, 1), LIT, {**PRICES, "s1_s3": 130}, 130, 0, SWAPS) == ("s1_s3", 130)
    assert s.skill_choice(gregor, (3, 2, 1), LIT, {**PRICES, "s1_s3": 130}, 125, 0, SWAPS) == ("s1_s2", 45)


def slot(name, x=624, purchased=False):
    return {"name": name, "price": None, "purchased": purchased, "short": False, "x": x, "y": 318}


GIFT = {"name": "Rags", "price": 155, "purchased": False, "short": False, "x": 778, "y": 318}


def plan_lines(listed_, slots, known=None, handled=()):
    return [(p["name"], e and e["sinner"], why) for p, e, why in s.skill_plan(listed_, slots, known or {}, list(handled), SWAPS)]


def test_skill_plan_skips_every_slot_the_team_does_not_ask_for():
    team = [skill_entry("Gregor", 1, 3, 2), skill_entry("Faust", 3, 2, 1)]  # Faust still at the game's deck: the GUI's "還沒變更"
    assert plan_lines(team, [slot("Replace Faust's Skill"), GIFT]) == [
        ("Replace Faust's Skill", None, "'Faust' targets the game's 3/2/1: skip")]
    assert plan_lines(team, [slot("Replace Rodion's Skill")]) == [("Replace Rodion's Skill", None, "'Rodion' is not listed: skip")]
    assert plan_lines(team, [slot("Replace Gregor's Skill", purchased=True)]) == [
        ("Replace Gregor's Skill", None, "replaced already (Purchased): skip")]
    assert plan_lines(team, [slot("Replace Grgor's Skill")]) == [("Replace Grgor's Skill", None, "the sinner's name is unread: skip")]
    assert plan_lines(team, [slot("ID Skill Search")]) == []  # #456's, not a replacement slot
    assert plan_lines(team, [slot("Replace Gregor's Skill")], handled=["Gregor"]) == [
        ("Replace Gregor's Skill", None, "'Gregor' handled this visit: skip")]


def test_skill_plan_opens_a_sinner_whose_counts_are_unknown_or_short_of_the_target():
    team = [skill_entry("Gregor", 1, 3, 2)]
    assert plan_lines(team, [slot("Replace Gregor's Skill")]) == [
        ("Replace Gregor's Skill", "Gregor", "'Gregor' counts not read this run, toward 1/3/2: open")]
    assert plan_lines(team, [slot("REPLACE GREGOR'S SKILL")], known={"Gregor": [2, 2, 2]}) == [
        ("REPLACE GREGOR'S SKILL", "Gregor", "'Gregor' 2/2/2 read this run, toward 1/3/2: open")]


def test_skill_plan_does_not_open_a_sinner_read_at_the_target_or_with_no_swap_left():
    team = [skill_entry("Gregor", 1, 3, 2), skill_entry("Ryōshū", 2, 2, 2)]
    assert plan_lines(team, [slot("Replace Gregor's Skill")], known={"Gregor": [1, 3, 2]}) == [
        ("Replace Gregor's Skill", None, "'Gregor' is at 1/3/2 (read this run): skip")]
    assert plan_lines(team, [slot("Replace RYOSHU's Skill")], known={"Ryōshū": [3, 2, 0]}) == [
        ("Replace RYOSHU's Skill", None, "'Ryōshū' at 3/2/0 can make no swap toward 2/2/2 (skill 3 locked): skip")]
    assert plan_lines(team, [slot("Replace Ryōshū's Skill")], known={"Ryōshū": [1, 3, 2]}) == [
        ("Replace Ryōshū's Skill", None, "'Ryōshū' at 1/3/2 can make no swap toward 2/2/2: skip")]


def test_skill_plan_opens_the_listed_first_sinner_first_whatever_the_grid_order():
    # #264: two slots on one page (a Super Shop) with Cost for one: the earlier entry of the list goes first.
    team = [skill_entry("Don Quixote", 2, 2, 2), skill_entry("Rodion", 3, 0, 3), skill_entry("Gregor", 1, 3, 2)]
    grid = [slot("ID Skill Search", 624), slot("Replace Gregor's Skill", 778), slot("Replace Faust's Skill", 932),
            slot("Replace Don Quixote's Skill", 1086)]
    assert [(n, e) for n, e, _ in plan_lines(team, grid)] == [
        ("Replace Don Quixote's Skill", "Don Quixote"), ("Replace Gregor's Skill", "Gregor"), ("Replace Faust's Skill", None)]


def test_a_replacement_slot_read_twice_is_one_slot():
    # SuperShop.png's top row (tests/test_shop_skill_screens reads it live): Gregor's "??" reads as a coin glyph and "7?", two
    # price lines under one name, so read_slots gives his slot twice; ID Skill Search is no replacement slot.
    grid = s.read_slots(ocr(("ID Skill Search", (575, 330, 95, 20)), ("??", (599, 306, 41, 23)),
                            ("Replace Gregor's Skill", (712, 331, 130, 18)), ("米", (754, 308, 19, 18)), ("7?", (768, 306, 25, 22)),
                            ("Replace Don Quixote's Skill", (866, 333, 130, 14)), ("未??", (905, 305, 43, 24))))
    assert [x["name"] for x in grid] == ["ID Skill Search", "Replace Gregor's Skill", "Replace Gregor's Skill", "Replace Don Quixote's Skill"]
    assert [(x["sinner"], x["x"]) for x in s.skill_slots(grid)] == [("Gregor", 763), ("Don Quixote", 926)]


@pytest.mark.parametrize("name, sinner, is_replace", [
    ("Replace Meursault's Skil", "Meursault", True),  # the OCR read that dropped the slot (clipped tail), floors 1 and 5
    ("Replace Gregor's Skil", "Gregor", True),
    ("Replace Grgor's Skil", None, True),  # a replace slot, sinner unread: kept so the plan logs it
    ("Replace Ryōshū's Skill", "Ryōshū", True),
    ("ID Skill Search", None, False),  # #456's slot, whole and clipped the same way
    ("ID Skil Search", None, False),
    ("ID Skill Searc", None, False),
    ("ID Skil", None, False),
    ("Rusted Muzzle", None, False),
])
def test_a_replace_slot_survives_a_clipped_skill(name, sinner, is_replace):
    got = s.skill_slots([slot(name)])
    assert [x["sinner"] for x in got] == ([sinner] if is_replace else [])
    assert s.replace_slot(name) is is_replace


def test_a_clipped_replace_slot_still_gets_its_plan_line():
    team = [skill_entry("Gregor", 1, 3, 2)]
    assert plan_lines(team, [slot("Replace Gregor's Skil")]) == [
        ("Replace Gregor's Skil", "Gregor", "'Gregor' counts not read this run, toward 1/3/2: open")]
    assert plan_lines(team, [slot("Replace Grgor's Skil")]) == [("Replace Grgor's Skil", None, "the sinner's name is unread: skip")]
    assert plan_lines(team, [slot("ID Skil Search")]) == []


def test_a_clipped_skill_slot_is_never_on_sale():
    for name in ("Replace Gregor's Skil", "ID Skil Search", "ID Skill Search"):
        assert not s.on_sale({"name": name, "price": 120, "purchased": False, "short": False})


@pytest.mark.parametrize("name, is_skill", [
    ("Replace Gregor's Skill", True),
    ("Replace Meursault's Skil", True),
    ("Replace Ryõshū's Skil", True),
    ("Replace", True),
    ("ID Skill Search", True),
    ("ID Skil Search", True),
    ("ID Skil", True),
    ("Rusted Muzzle", False),
    ("", False),
])
def test_any_skill_slot_recognises_replace_and_id_search_offers_only(name, is_skill):
    assert s.any_skill_slot(name) is is_skill


def test_skill_plan_opens_one_slot_a_sinner():
    # Two slots for one sinner (never seen): keyed by sinner, the second waits for the next visit.
    team = [skill_entry("Gregor", 1, 3, 2)]
    assert plan_lines(team, [slot("Replace Gregor's Skill", 778), slot("Replace Gregor's Skill", 1086)]) == [
        ("Replace Gregor's Skill", "Gregor", "'Gregor' counts not read this run, toward 1/3/2: open"),
        ("Replace Gregor's Skill", None, "'Gregor' has another slot opened this visit: skip")]


def id_lines(listed_, known=None, tried=(), dead=()):
    return [(e and e["sinner"], why) for e, why in s.id_search_plan(listed_, known or {}, list(tried), list(dead), SWAPS)]


def test_id_search_tries_the_listed_sinners_in_the_lists_order():
    # #456: the first listed sinner with a feasible swap; the list order, not the bar's (Gregor is last on it).
    team = [skill_entry("Gregor", 1, 3, 2), skill_entry("Faust", 3, 2, 1), skill_entry("Don Quixote", 2, 2, 2)]
    assert id_lines(team) == [("Gregor", "'Gregor' counts not read this run, toward 1/3/2: try"),
                              (None, "'Faust' targets the game's 3/2/1: skip"),
                              ("Don Quixote", "'Don Quixote' counts not read this run, toward 2/2/2: try")]
    assert id_lines(team, known={"Gregor": [2, 3, 1]})[0] == ("Gregor", "'Gregor' 2/3/1 read this run, toward 1/3/2: try")


def test_id_search_skips_a_sinner_at_the_target_with_no_swap_left_dead_or_tried_this_visit():
    team = [skill_entry("Gregor", 1, 3, 2), skill_entry("Ryōshū", 2, 2, 2), skill_entry("Meursault", 2, 3, 1),
            skill_entry("Yi Sang", 2, 2, 2)]
    assert id_lines(team, known={"Gregor": [1, 3, 2], "Ryōshū": [3, 2, 0]}, tried=["Meursault"], dead=["Yi Sang"]) == [
        (None, "'Gregor' is at 1/3/2 (read this run): skip"),
        (None, "'Ryōshū' at 3/2/0 can make no swap toward 2/2/2 (skill 3 locked): skip"),
        (None, "'Meursault' tried this visit: skip"),
        (None, "'Yi Sang' is dead (grey on the shop's bar): skip")]


def test_id_search_has_nobody_to_try_with_no_sinner_listed():
    assert id_lines([]) == []


def test_id_search_passes_a_sinner_whose_own_replace_slot_is_still_to_come():
    # #264 先後: opened on Ryōshū, whose dialog may show no swap, ID Skill Search goes on down the list but leaves Meursault
    # to his own Replace slot on this page (half the price) and tries Yi Sang.
    team = [skill_entry("Ryōshū", 1, 3, 2), skill_entry("Meursault", 2, 3, 1), skill_entry("Yi Sang", 2, 3, 1)]
    assert [(e and e["sinner"], why) for e, why in s.id_search_plan(team, {}, [], [], SWAPS, waiting={"Meursault"})] == [
        ("Ryōshū", "'Ryōshū' counts not read this run, toward 1/3/2: try"),
        (None, "'Meursault' has a Replace slot on this page, used first: skip"),
        ("Yi Sang", "'Yi Sang' counts not read this run, toward 2/3/1: try")]


RYOSHU_TWICE, MEURSAULT_ONCE = skill_entry("Ryōshū", 1, 4, 1), skill_entry("Meursault", 2, 3, 1)  # two s1_s2 from 3/2/1; one


@pytest.mark.parametrize("waiting, walk", [
    # #264 先後's examples, list 1 Ryōshū, 2 Meursault: each sinner's own Replace slot, then ID Skill Search on them.
    ({"Ryōshū", "Meursault"}, [("replace", "Ryōshū"), ("search", "Ryōshū"), ("replace", "Meursault"), ("search", "Meursault")]),
    ({"Meursault"}, [("search", "Ryōshū"), ("replace", "Meursault"), ("search", "Meursault")]),
    (set(), [("search", "Ryōshū"), ("search", "Meursault")]),
])
def test_the_skill_walk_finishes_one_sinner_before_the_next(waiting, walk):
    team = [RYOSHU_TWICE, MEURSAULT_ONCE]
    assert [(kind, team[n]["sinner"]) for kind, n in s.skill_walk(team, waiting)] == walk


@pytest.mark.parametrize("entry, known, tried, turn", [
    (RYOSHU_TWICE, {}, [], True),  # never read this run: wants one
    (RYOSHU_TWICE, {"Ryōshū": (2, 3, 1)}, [], True),  # one swap made, one to go
    (RYOSHU_TWICE, {"Ryōshū": (1, 4, 1)}, [], False),  # at the target
    (RYOSHU_TWICE, {}, ["Ryōshū"], False),  # tried this visit
    (skill_entry("Ryōshū", 3, 2, 1), {}, [], False),  # the game's deck
    (skill_entry("Ryōshū", 2, 2, 2), {"Ryōshū": (3, 2, 0)}, [], False),  # skill 3 locked: no swap left
])
def test_id_search_takes_a_turn_on_a_sinner_still_wanting_a_swap(entry, known, tried, turn):
    assert s.search_turn(entry, known, tried, SWAPS) is turn


ID_COST = {"s1_s2": 90, "s2_s3": 150, "s1_s3": 240}
ID_STARLIGHT = {"s1_s2": 25, "s2_s3": 50, "s1_s3": 75}


@pytest.mark.parametrize("prices, mode", [
    (ID_COST, "cost"), (ID_STARLIGHT, "starlight"),
    ({**ID_STARLIGHT, "s1_s3": None}, "starlight"),  # a price unread: the others tell
    (PRICES, None),  # a Replace slot's dialog: neither
    ({"s1_s2": 25, "s2_s3": 150, "s1_s3": 75}, None),  # mixed: never a guess
    ({"s1_s2": None, "s2_s3": None, "s1_s3": None}, None),
    ({**ID_COST, "s1_s2": 9}, None),  # a lit price that is no mode's: the price the bot would pay is misread
])
def test_the_pay_mode_is_told_by_the_three_prices(prices, mode):
    # #456 capture: the switch turns 90/150/240 into 25/50/75; the Cost box then shows the owned starlight.
    assert s.pay_mode(LIT, prices, SWAPS) == mode


LIT_NO_SKILL_1 = {"s1_s2": False, "s2_s3": True, "s1_s3": False}  # #658: Ryōshū 0/2/4, the two swaps out of skill 1 dim


@pytest.mark.parametrize("prices, mode", [
    ({"s1_s2": 9, "s2_s3": 150, "s1_s3": 240}, "cost"),  # #658 live: the dim red 90 read as 9; 150 and 240 tell Cost
    ({"s1_s2": None, "s2_s3": 150, "s1_s3": 240}, "cost"),  # a dim price unread
    ({"s1_s2": 2, "s2_s3": 50, "s1_s3": 7}, "starlight"),  # both dim prices misread on starlight: the lit 50 tells
    ({"s1_s2": 9, "s2_s3": 50, "s1_s3": 240}, None),  # a dim 240 (Cost) beside a lit 50 (starlight): mixed, never a guess
    ({"s1_s2": 9, "s2_s3": None, "s1_s3": 24}, None),  # nothing read is any mode's
])
def test_a_dim_price_that_is_no_modes_is_left_out_of_the_pay_mode(prices, mode):
    assert s.pay_mode(LIT_NO_SKILL_1, prices, SWAPS) == mode


def test_id_search_pays_starlight_without_the_reserve_and_never_beyond_what_is_owned():
    ryoshu = skill_entry("Ryōshū", 1, 3, 2)
    # Starlight: the Cost reserve does not apply; 74 starlight pays no 75 but a 25.
    assert s.id_search_choice(ryoshu, (3, 2, 1), LIT, ID_STARLIGHT, 75, "starlight", 500, SWAPS) == ("s1_s3", 75)
    assert s.id_search_choice(ryoshu, (3, 2, 1), LIT, ID_STARLIGHT, 74, "starlight", 500, SWAPS) == ("s1_s2", 25)
    assert s.id_search_choice(ryoshu, (3, 2, 1), LIT, ID_STARLIGHT, 24, "starlight", 0, SWAPS) is None


def test_id_search_pays_cost_keeping_the_reserve():
    ryoshu = skill_entry("Ryōshū", 1, 3, 2)
    assert s.id_search_choice(ryoshu, (3, 2, 1), LIT, ID_COST, 340, "cost", 100, SWAPS) == ("s1_s3", 240)
    assert s.id_search_choice(ryoshu, (3, 2, 1), LIT, ID_COST, 339, "cost", 100, SWAPS) == ("s1_s2", 90)
    assert s.id_search_choice(ryoshu, (3, 2, 1), LIT, ID_COST, 189, "cost", 100, SWAPS) is None


def test_the_id_skill_search_slot_is_found_whole_or_clipped_and_tells_whether_it_was_used():
    grid = [slot("Replace Gregor's Skill", 778), slot("ID Skil Search", 624, purchased=True), GIFT]
    assert s.id_search_slot(grid)["x"] == 624 and s.id_search_slot(grid)["purchased"]
    assert s.id_search_slot([slot("Replace Gregor's Skill"), GIFT]) is None


def test_any_change_is_false_for_the_default_and_for_entries_left_at_the_games_deck():
    assert not s.any_change([])
    assert not s.any_change([skill_entry("Faust", 3, 2, 1)])
    assert s.any_change([skill_entry("Faust", 3, 2, 1), skill_entry("Gregor", 2, 2, 2)])


@pytest.mark.parametrize("text, sinner", [
    ("Replace Ryōshū's Skill", "Ryōshū"), ("REPLACE RYOSHU'S SKILL", "Ryōshū"), ("ReplaceRyōshū'sSkill", "Ryōshū"),
    ("Replace Don Quixote's Skill", "Don Quixote"), ("Replace Yi Sang's Skill", "Yi Sang"), ("Replace Hong Lu's Skill", "Hong Lu"),
    ("Replace Grgor's Skill", None),  # a misread letter names nobody: skipped, never guessed
    ("Gregor Rodion", None),  # two names: none
    ("", None),
])
def test_sinner_named_tolerates_case_accents_and_spaces(text, sinner):
    assert s.sinner_named(text) == sinner


@pytest.mark.parametrize("text, owned", [
    ("SKILL 1x3 SKILL 2x2 SKILL 3x1", (3, 2, 1)),
    ("SKILL1x3SKILL2x2SKILL3x0", (3, 2, 0)),  # 5 cards: skill 3 locked
    ("Skills Owned SKILL 1×2 SKILL 2×2 SKILL 3×2", (2, 2, 2)),
    ("SKILL 1x3 SKILL 2x2", None),  # a count unread: cancel, never a guess (#264)
    ("SKILL 1x3 SKILL 2x2 SKILL 3x3", None),  # 8 cards: not a deck
    ("SKILL 1x2 SKILL 2x2 SKILL 3x0", None),  # 4 cards
    ("", None),
])
def test_skills_owned_reads_the_three_counts_of_a_deck_of_five_or_six(text, owned):
    assert s.skills_owned(text) == owned


def counts(keyword, normal):
    return {"keyword": keyword, "normal": normal}


@pytest.mark.parametrize("cost, reserve, used, limits, choice", [
    (210, 0, counts(0, 0), counts(2, 2), "keyword"),  # 90 + 120
    (209, 0, counts(0, 0), counts(2, 2), "normal"),  # short of a keyword refresh: 15 + 120 still fits
    (134, 0, counts(0, 0), counts(2, 2), None),
    (310, 100, counts(0, 0), counts(2, 2), "keyword"),  # the reserve counts on top
    (309, 100, counts(0, 0), counts(2, 2), "normal"),
    (3000, 0, counts(2, 0), counts(2, 1), "normal"),  # the keyword refreshes used up: the normal ones are next
    (3000, 0, counts(0, 0), counts(0, 1), "normal"),
    (3000, 0, counts(2, 1), counts(2, 1), None),  # each kind counts its own
    (3000, 0, counts(1, 0), counts(1, 0), None),
    (209, 0, counts(0, 0), counts(2, 0), None),  # short of a keyword refresh, and no normal one allowed
    (3000, 0, counts(0, 0), counts(0, 0), None),  # the default: no refresh (the user, 2026-10-30)
])
def test_refresh_choice(cost, reserve, used, limits, choice):
    assert s.refresh_choice(cost, reserve, used, limits, 15, 90, 120) == choice


def test_refresh_choice_unread_fee_is_skipped():
    assert s.refresh_choice(3000, 0, counts(0, 0), counts(2, 2), 15, None, 120) == "normal"
    assert s.refresh_choice(3000, 0, counts(0, 0), counts(2, 2), None, None, 120) is None


def test_to_sell_the_dearest_spare_first():
    gifts = [(0, 50), (2, 100), (5, 90), (7, 60)]
    assert s.to_sell(gifts, 200, 120, 0) == [2]
    # Nothing spare: no sale helps.
    assert s.to_sell([], 200, 120, 0) is None
    # Two spare, both needed; sold from the back so earlier cells stay put.
    assert s.to_sell([(1, 50), (4, 60)], 200, 100, 0) == [4, 1]
    # Already affordable: nothing to sell.
    assert s.to_sell([(1, 50)], 200, 300, 0) == []
    # The reserve counts too.
    assert s.to_sell([(1, 50)], 200, 200, 60) is None


def test_to_sell_takes_an_avoided_gift_first():
    # #90: White Gossypium (cell 7, 60) goes before the dearer leftover.
    gifts = [(0, 50), (2, 100), (5, 90), (7, 60)]
    assert s.to_sell(gifts, 150, 100, 0, first={7}) == [7]


def ocr(*lines):
    return [(t, box) for t, box in lines]


def test_read_slots_from_live_ocr():
    # 1.117.0 floor 5 shop: a skill slot priced "??", four gifts, junk tier numerals on the icons.
    results = ocr(
        ("Replace Ryōshū's Skill", (558, 334, 131, 14)), ("Reverberation", (576, 486, 94, 17)),
        ("216", (595, 457, 49, 25)), ("来??", (598, 305, 42, 24)), ("155", (749, 306, 48, 23)),
        ("Rags", (757, 330, 39, 21)), ("1", (794, 280, 9, 10)), ("Plume of Proof", (882, 333, 97, 17)),
        ("米", (905, 310, 14, 15)), ("203", (920, 306, 31, 22)), ("Temporal Bridle", (1035, 334, 100, 14)),
        ("212", (1056, 305, 48, 24)),
    )
    slots = s.read_slots(results)
    assert [(x["name"], x["price"]) for x in slots] == [
        ("Replace Ryōshū's Skill", None), ("Rags", 155), ("Plume of Proof", 203), ("Temporal Bridle", 212), ("Reverberation", 216),
    ]
    assert [s.buyable(x) for x in slots] == [False, True, True, True, True]


# #216: the OCR lines of two live shops (2026-10-22, NORMAL, replayed from the recordings) whose first slot is a skill
# replacement. A stray glyph from a gift icon's corner (the keyword badge: "3", "5", "8") reads as a tall line without
# letters, so it passed for a price and the real price just under it became its name ('196' 3, '214' 3).
STONE_TOMB_SHOP = ocr(
    ("Replace Ryōshū's Skill", (557, 330, 131, 19)), ("Pendant of Nostalgia", (557, 484, 132, 19)),
    ("Purchased", (581, 372, 85, 18)), (" 145", (595, 459, 48, 23)), ("米??", (599, 305, 42, 24)),
    ("8", (635, 426, 20, 23)), ("Melted Paraffin", (727, 334, 99, 15)), ("150", (750, 307, 46, 20)),
    ("Stone Tomb", (890, 332, 82, 18)), ("196", (903, 307, 47, 20)), ("3", (945, 275, 15, 18)),
    ("Bloody Gadget", (1035, 331, 99, 18)), ("163", (1057, 307, 46, 20)),
)
OLD_DOLL_SHOP = ocr(
    ("Replace Gregor's Skill", (558, 331, 131, 18)), ("Deathseeker", (580, 485, 85, 18)), ("271", (597, 459, 46, 23)),
    ("??", (599, 306, 42, 23)), ("Portable Battery Socket", (711, 332, 131, 16)), ("190", (750, 307, 46, 20)),
    ("Old Wooden Doll", (877, 332, 109, 18)), ("214", (903, 306, 48, 23)), ("3", (945, 275, 14, 18)),
    ("Rusted Muzzle", (1036, 332, 98, 18)), ("164", (1057, 307, 46, 20)), ("5", (1097, 277, 18, 18)),
)


def test_a_glyph_on_an_icon_is_not_a_price_and_the_real_price_is_not_its_name():
    slots = s.read_slots(OLD_DOLL_SHOP)
    assert [(x["name"], x["price"]) for x in slots] == [
        ("Replace Gregor's Skill", None), ("Portable Battery Socket", 190), ("Old Wooden Doll", 214), ("Rusted Muzzle", 164),
        ("Deathseeker", 271),
    ]
    assert [s.on_sale(x) for x in slots] == [False, True, True, True, True]


def test_a_glyph_over_the_price_of_a_bought_slot_is_not_a_slot_either():
    slots = s.read_slots(STONE_TOMB_SHOP)
    assert [(x["name"], x["price"]) for x in slots] == [
        ("Replace Ryōshū's Skill", None), ("Melted Paraffin", 150), ("Stone Tomb", 196), ("Bloody Gadget", 163),
        ("Pendant of Nostalgia", 145),
    ]
    assert [s.on_sale(x) for x in slots] == [False, True, True, True, False]  # the Replace slot, the bought one


def test_a_price_whose_name_is_not_read_is_still_a_slot():
    assert [(x["name"], x["price"]) for x in s.read_slots(ocr(("150", (750, 307, 46, 20))))] == [("", 150)]


def test_read_slots_purchased():
    results = ocr(("UPS System", (581, 483, 84, 20)), ("Purchased", (582, 373, 83, 18)), ("156", (595, 457, 49, 25)),
                  ("Thorny Path", (737, 332, 81, 17)), ("160", (749, 306, 48, 23)))
    slots = {x["name"]: x for x in s.read_slots(results)}
    assert slots["UPS System"]["purchased"] and not s.buyable(slots["UPS System"])
    assert not slots["Thorny Path"]["purchased"] and s.buyable(slots["Thorny Path"])


def test_read_slots_not_enough_cost():
    # Live 2026-10-18, 77 Cost: the dearer offers carry a red "Not Enough Cost" where a bought one says Purchased.
    results = ocr(("Tomorrow's Fortune", (713, 333, 128, 17)), ("Not-Enough-Cost", (733, 221, 90, 12)), ("140", (760, 307, 30, 22)),
                  ("Thorny Path", (1023, 332, 81, 17)), ("60", (1040, 306, 30, 23)))
    slots = {x["name"]: x for x in s.read_slots(results)}
    assert slots["Tomorrow's Fortune"]["short"] and not s.buyable(slots["Tomorrow's Fortune"])
    assert not slots["Thorny Path"]["short"] and s.buyable(slots["Thorny Path"])


def test_an_offer_dearer_than_the_cost_is_not_opened():
    slot = {"name": "Devil's Share", "price": 144, "purchased": False, "short": False}
    assert not s.buyable(slot, cost=77)
    assert s.buyable(slot, cost=144) and s.buyable(slot, cost=None)  # unread Cost: open it and see


def test_an_offer_too_dear_is_still_on_sale():
    # Its badge tells its keyword without opening it (#76): it can become the gift to sell for.
    dear = {"name": "Devil's Share", "price": 144, "purchased": False, "short": True}
    assert s.on_sale(dear) and not s.buyable(dear, cost=77)
    assert not s.on_sale({"name": "Replace Ryōshū's Skill", "price": None, "purchased": False, "short": False})
    assert not s.on_sale({"name": "UPS System", "price": 156, "purchased": True, "short": False})


def test_a_skill_offer_is_not_on_sale_however_ocr_reads_its_name():
    # #138: a stray price read next to it, the name in capitals or run together.
    for name in ("REPLACE RYOSHU'S SKILL", "ReplaceRyōshū's Skill", "Ｒｅｐｌａｃｅ Ryōshū's Skill"):
        assert not s.on_sale({"name": name, "price": 100, "purchased": False, "short": False}), name


def test_dialog_price_from_the_cost_preview():
    assert s.dialog_price(2864, "28642612") == 252  # live OCR runs the two numbers together
    assert s.dialog_price(540, "540 ▶ 384") == 156
    assert s.dialog_price(2618, "2218") is None  # not the Cost we read
    assert s.dialog_price(2618, "2618") is None
    assert s.dialog_price(None, "28642612") is None


POINTS = {1: 3, 2: 6, 3: 10, 4: 15, 5: 30}  # data/shop.yaml
SHOP, SUPER = [10, 16, 24], [9, 14, 21]


@pytest.mark.parametrize("points, shop, super_shop", [
    (9, 1, 1), (10, 1, 2), (11, 2, 2), (14, 2, 2), (15, 2, 3), (16, 2, 3), (17, 3, 3), (21, 3, 3), (22, 3, 4),
    (24, 3, 4), (25, 4, 4),
])
def test_fusion_tier_follows_the_points(points, shop, super_shop):
    assert (s.fusion_tier(points, SHOP), s.fusion_tier(points, SUPER)) == (shop, super_shop)


def test_pick_fusion_makes_the_highest_tier_first():
    # #77: III + III + II = 26 points, a tier IV; the three I left fuse into a tier I.
    materials = [("a", 1), ("b", 3), ("c", 1), ("d", 2), ("e", 3), ("f", 1)]
    assert s.pick_fusion(materials, 3, SHOP, POINTS) == [(["b", "d", "e"], 4), (["a", "c", "f"], 1)]


def test_pick_fusion_of_three_tier_one_gives_tier_one():
    assert s.pick_fusion([("a", 1), ("b", 1), ("c", 1)], 3, SHOP, POINTS) == [(["a", "b", "c"], 1)]
    assert s.pick_fusion([("a", 1), ("b", 1)], 3, SHOP, POINTS) == []  # fewer than 3: nothing


def test_pick_fusion_takes_the_fewest_points_for_the_tier():
    # IV takes 25 points: III + III + II (26) rather than III + III + III (30); the III left over waits.
    materials = [("a", 3), ("b", 3), ("c", 3), ("d", 2)]
    assert s.pick_fusion(materials, 3, SHOP, POINTS) == [(["a", "b", "d"], 4)]


def test_pick_fusion_on_a_super_shop_fills_its_5_slots_by_its_own_thresholds():
    # 5 tier I are 15 points: tier III at a Super Shop (15-21), where 3 of them make only a tier I.
    materials = [(k, 1) for k in "abcde"]
    assert s.pick_fusion(materials, 5, SUPER, POINTS) == [(list("abcde"), 3)]
    assert s.pick_fusion(materials, 3, SHOP, POINTS) == [(["a", "b", "c"], 1)]
    # II + II + I = 15: tier III at a Super Shop, II at a shop.
    assert s.pick_fusion([("a", 2), ("b", 2), ("c", 1)], 5, SUPER, POINTS) == [(["a", "b", "c"], 3)]


ASSETS = Path(__file__).resolve().parents[1] / "assets" / "resource" / "base" / "data"
# mirror-dungeon-common-data-md8.json (client 1.117.0, read 2026-10-22) egoGiftCombineTierTable: combineTwo and combineThree.
GAME_TWO = [(1, 1, 1), (1, 2, 1), (1, 3, 2), (2, 2, 2), (2, 3, 2), (3, 3, 3)]  # a, b, the tier it gives
GAME_THREE = [(1, 1, 1, 1), (1, 1, 2, 2), (1, 1, 3, 2), (1, 2, 2, 2), (1, 2, 3, 3), (1, 3, 3, 3), (2, 2, 2, 3), (2, 2, 3, 3),
              (2, 3, 3, 4), (3, 3, 3, 4)]


def test_the_data_file_holds_the_games_points_and_thresholds():
    # The guide in the game (mirrordungeon_egogift_combine_guide_result_total_*): 10-/11~16/17~24/25+ in a shop, and with
    # the _upgrade keys (the Super Shop, mirrordungeon_upgrade_shop_title) 9-/10~14/15~21/22+.
    d = yaml.safe_load((ASSETS / "shop.yaml").read_text(encoding="utf-8"))
    assert d["fusion_points"] == POINTS
    assert d["fusion_tiers"] == {"shop": SHOP, "super_shop": SUPER}


@pytest.mark.parametrize("tiers", [row[:-1] for row in GAME_TWO + GAME_THREE])
def test_the_points_of_a_shop_give_the_games_own_table_for_two_and_three_materials(tiers):
    # combineTwo / combineThree hold no result the shop's points table does not give.
    want = {row[:-1]: row[-1] for row in GAME_TWO + GAME_THREE}[tiers]
    assert s.fusion_tier(sum(POINTS[t] for t in tiers), SHOP) == want


@pytest.mark.parametrize("tiers, shop, super_shop", [
    ((1, 1, 3), 2, 3), ((1, 2, 2), 2, 3), ((1, 3, 3), 3, 4), ((2, 2, 3), 3, 4), ((2, 3), 2, 3), ((2, 2, 2), 3, 3),
    ((1, 1, 1), 1, 1), ((1, 3), 2, 2),
])
def test_a_super_shop_gives_a_higher_tier_for_some_of_the_same_materials(tiers, shop, super_shop):
    points = sum(POINTS[t] for t in tiers)
    assert (s.fusion_tier(points, SHOP), s.fusion_tier(points, SUPER)) == (shop, super_shop)


@pytest.mark.parametrize("condition, in_shop, in_super_shop", [
    ("any", [(list("abc"), 3)], [(list("abc"), 4)]),
    ("upgrade", [], [(list("abc"), 4)]),  # III + III + I: a III is no upgrade of a III; a Super Shop's IV is
    ("tier4", [], [(list("abc"), 4)]),
])
def test_the_fusion_condition_reads_the_tier_of_the_shop_it_is_in(condition, in_shop, in_super_shop):
    materials = [("a", 3), ("b", 3), ("c", 1)]
    assert s.pick_fusion(materials, 3, SHOP, POINTS, condition=condition) == in_shop
    assert s.pick_fusion(materials, 3, SUPER, POINTS, condition=condition) == in_super_shop


def test_the_upgrade_condition_in_a_super_shop_with_the_materials_of_a_shop_iii():
    # II + II + I is 15 points: a II in a shop (no upgrade of a II), a III in a Super Shop.
    materials = [("a", 2), ("b", 2), ("c", 1)]
    assert s.pick_fusion(materials, 3, SHOP, POINTS, condition="upgrade") == []
    assert s.pick_fusion(materials, 3, SUPER, POINTS, condition="upgrade") == [(list("abc"), 3)]


@pytest.mark.parametrize("name, is_super", [("SuperShop", True), ("Shop", False)])
def test_a_super_shop_is_told_by_its_red_title(name, is_super):
    image = np.asarray(Image.open(SCREENS / f"{name}.png").convert("RGB"))[:, :, ::-1]
    assert s.is_super(image) == is_super


def test_the_super_shop_title_sweep_over_tests_screens():
    # CODING_STANDARDS "Recognition": is_super only runs on a shop's main page, but over every 1280x720 screen of tests/screens
    # its one false positive is not a shop page: the update download, a red screen (the resource download and a battle
    # turn have a few red pixels, under the threshold). #456's Super Shop (live 2026-11-07) hits at rest, scrolled and after
    # the ID Skill Search swap; its select mode (ShopIdSkillSearchSelect) dims the title and does not.
    hits = []
    for path in sorted(SCREENS.glob("*.png")):
        image = np.asarray(Image.open(path).convert("RGB"))[:, :, ::-1]
        if image.shape[:2] == (720, 1280) and s.is_super(image):
            hits.append(path.stem)
    assert hits == ["DownloadingUpdate", "ShopIdSkillSearchDone", "SuperShop", "SuperShopIdSkillSearch", "SuperShopScrolled"]


def test_pick_fusion_any_makes_every_group_it_can():
    # #263: the default fuses a group that gives no higher tier than its materials: three I make a I.
    assert s.pick_fusion([("a", 1), ("b", 1), ("c", 1)], 3, SHOP, POINTS, condition="any") == [(["a", "b", "c"], 1)]


def test_pick_fusion_upgrade_wants_a_tier_over_the_highest_material():
    # #263: three I stay a I, IV + I + I (21 points) is a III: neither is worth the materials.
    assert s.pick_fusion([("a", 1), ("b", 1), ("c", 1)], 3, SHOP, POINTS, condition="upgrade") == []
    assert s.pick_fusion([("a", 4), ("b", 1), ("c", 1)], 3, SHOP, POINTS, condition="upgrade") == []
    # II + II + I = 15 is a II, no better than its II; II + II + II = 18 is a III.
    assert s.pick_fusion([("a", 2), ("b", 2), ("c", 1)], 3, SHOP, POINTS, condition="upgrade") == []
    assert s.pick_fusion([("a", 2), ("b", 2), ("c", 2)], 3, SHOP, POINTS, condition="upgrade") == [(list("abc"), 3)]


def test_pick_fusion_upgrade_skips_the_best_group_when_it_is_no_upgrade():
    # #263: IV + II + II is a IV (27 points), the most; but a IV material cannot be topped, so II + II + II (a III) is made.
    materials = [("a", 4), ("b", 2), ("c", 2), ("d", 2)]
    assert s.pick_fusion(materials, 3, SHOP, POINTS, condition="tier4") == [(["a", "b", "c"], 4)]
    assert s.pick_fusion(materials, 3, SHOP, POINTS, condition="upgrade") == [(["b", "c", "d"], 3)]


def test_pick_fusion_any_makes_an_upgrade_before_a_higher_tier_that_is_none():
    # user 2026-10-23: IV + II + II is a IV (the highest) but no upgrade; II + II + II is a III over its II: made first.
    materials = [("a", 4), ("b", 2), ("c", 2), ("d", 2)]
    assert s.pick_fusion(materials, 3, SHOP, POINTS) == [(["b", "c", "d"], 3)]

    # each shop's own thresholds say what upgrades: bce (II + II + I, 15 points) is a II in a shop, a III in a Super Shop.
    materials = [("a", 4), ("b", 2), ("c", 2), ("e", 1)]
    assert s.pick_fusion(materials, 3, SHOP, POINTS) == [(["a", "b", "c"], 4)]
    assert s.pick_fusion(materials, 3, SUPER, POINTS) == [(["b", "c", "e"], 3)]


def test_pick_fusion_tier4_makes_only_a_tier_iv():
    # #263: III + III + II (26 points) is a IV; the three I left would make a I and stay.
    materials = [("a", 1), ("b", 3), ("c", 1), ("d", 2), ("e", 3), ("f", 1)]
    assert s.pick_fusion(materials, 3, SHOP, POINTS, condition="tier4") == [(["b", "d", "e"], 4)]
    assert s.pick_fusion([(k, 3) for k in "abc"], 3, SHOP, POINTS, condition="tier4") == [(list("abc"), 4)]
    assert s.pick_fusion([(k, 1) for k in "abc"], 3, SHOP, POINTS, condition="tier4") == []
    # III + III + I is 23 points: a III in a shop, a IV in a Super Shop (22 and up).
    materials = [("a", 3), ("b", 3), ("c", 1)]
    assert s.pick_fusion(materials, 3, SHOP, POINTS, condition="tier4") == []
    assert s.pick_fusion(materials, 5, SUPER, POINTS, condition="tier4") == [(list("abc"), 4)]


def test_pick_fusion_tier4_can_use_more_slots_to_get_there():
    # #263: a Super Shop's 5 slots: 5 x III is 50 points; with 5 II (30 points) a IV needs only 22.
    assert s.pick_fusion([(k, 2) for k in "abcde"], 5, SUPER, POINTS, condition="tier4") == [(list("abcd"), 4)]
    assert s.pick_fusion([(k, 2) for k in "abcde"], 3, SHOP, POINTS, condition="tier4") == []


def test_pick_fusion_never_takes_a_tier_v_gift():
    # #161, the user: a fusion tops out at tier IV, so a tier V material is always a downgrade; not even to make a group.
    assert s.pick_fusion([("v", 5), ("a", 1), ("b", 1)], 3, SHOP, POINTS) == []
    assert s.pick_fusion([("v", 5), ("a", 3), ("b", 3), ("c", 2)], 5, SUPER, POINTS) == [(["a", "b", "c"], 4)]


def test_pick_fusion_puts_an_avoided_gift_in_first():
    # #90: White Gossypium ("w", a II) goes in rather than the other II for the same tier.
    materials = [("a", 2), ("b", 2), ("c", 2), ("w", 2)]
    assert s.pick_fusion(materials, 3, SHOP, POINTS) == [(["a", "b", "c"], 3)]
    assert s.pick_fusion(materials, 3, SHOP, POINTS, first={"w"}) == [(["a", "b", "w"], 3)]


@pytest.mark.parametrize("name, placed, picked", [
    ("ShopFuse", 0, []), ("ShopFuseRecipe", 3, [0]),
    ("ShopFuseLocked", 0, []),  # #304: "Select a Keyword." dims the list; nothing is placed or framed
    ("ShopFuseAvailable", 0, []),  # #304: keyword picked, the Fusion Available cell is not framed until its materials go in
    ("ShopFuseRecipeTwo", 2, [0]),  # #304: tapping the Fusion Available cell put its 2 materials in the slots and framed it
])
def test_the_fuse_read_back_on_the_whole_fuse_pages_of_tests_screens(name, placed, picked):
    # CODING_STANDARDS' sweep of fuse_slots, placed and picked: no false hit. ShopFuseRecipe really holds 3 materials
    # in its slots, and its Fusion Available cell (where FUSE_CELLS' cell 0 sits) is framed orange.
    image = np.asarray(Image.open(SCREENS / f"{name}.png").convert("RGB"))[:, :, ::-1]
    cells = [(678 + 96 * c, y) for y in (294, 385, 477) for c in range(5)]
    assert s.fuse_slots(image) == 3
    assert s.placed(image, 3) == placed
    assert [i for i, (x, y) in enumerate(cells) if s.picked(image, x, y, 493)] == picked


@pytest.mark.parametrize("name, slots, placed, picked", [
    ("fuse_one_in", 3, 1, [0]),  # Spiderweb, cell 0, in the right slot
    ("fuse_two_in", 3, 2, [0, 1]),
    ("fuse_super_two_in", 5, 2, [5, 6]),
    ("fuse_super_open", 5, 0, []),  # "Select a Keyword." over the grid
])
def test_the_fuse_page_reads_back_its_slots_and_the_picked_cells(name, slots, placed, picked):
    image = screen_with(name)
    cells = [(678 + 96 * c, y) for y in (294, 385) for c in range(2)]  # the first two columns on these crops
    index = [0, 1, 5, 6]
    assert s.fuse_slots(image) == slots
    assert s.placed(image, slots) == placed
    assert [i for i, (x, y) in zip(index, cells) if s.picked(image, x, y)] == picked


@pytest.mark.parametrize("name, tier", [
    ("fuse_two_in", 1), ("fuse_super_two_in", 1),  # captures/97 and 172: "I Guaranteed, Bleed 60%"
    ("forecast_shop_ii", 2), ("forecast_super_iv", 4),
    ("fuse_super_open", None), ("fuse_one_in", None),  # the row shows nothing before a second material is in
])
def test_the_forecasts_row_tier_is_read_from_the_fuse_page(name, tier):
    assert s.forecast_tier(screen_with(name)) == tier


@pytest.mark.parametrize("name, tier", [("ShopFuse", None), ("ShopFuseRecipe", 4)])  # a fixed recipe: IV, 100%
def test_the_forecasts_row_tier_on_the_whole_fuse_pages_of_tests_screens(name, tier):
    assert s.forecast_tier(np.asarray(Image.open(SCREENS / f"{name}.png").convert("RGB"))[:, :, ::-1]) == tier


def test_the_forecasts_row_tier_reads_a_tier_iii_and_never_a_tier_v():
    # No live capture shows a III or a V: a third bar painted next to the II's, and the IV's I bar taken away.
    ii = screen_with("forecast_shop_ii")
    iii = ii.copy()
    iii[459:477, 321:324] = ii[459:477, 316:319]
    assert s.forecast_tier(iii) == 3
    v = screen_with("forecast_super_iv")
    v[459:477, 308:311] = 0  # the IV's I bar (x 308-310 at this size)
    assert s.forecast_tier(v) is None  # a V is no tier a fusion gives


@pytest.mark.parametrize("name, shown", [
    ("fuse_tooltip", True), ("fuse_tooltip_low", True), ("fuse_tooltip_edge", True),
    ("fuse", False), ("fuse_spiderweb", False), ("fuse_recipe", False), ("fuse_one_in", False), ("fuse_super_open", False),
    ("forecast_shop_ii", False), ("forecast_super_iv", False), ("sell", False),
])
def test_a_tooltip_over_the_fuse_page_is_told_by_its_red_head(name, shown):
    # #378: close_tooltip taps only when one shows. fuse_two_in and fuse_super_two_in hold a tooltip too, but their crops
    # end 43 px into it.
    assert s.tooltip(screen_with(name)) == shown


def test_the_tooltip_sweep_over_tests_screens_hits_no_fuse_page():
    # CODING_STANDARDS' sweep: close_tooltip looks at the fuse page only. No fuse page of tests/screens reads a tooltip;
    # 22 other screens do (red banners and buttons over the area): there a hit would only tap as every read did before #378.
    # #456's Ryōshū dialog and its second layer are three of them, #658's a fourth: Rend Space's red skill banner sits there.
    hits = [p.stem for p in sorted(SCREENS.glob("*.png")) if s.tooltip(np.asarray(Image.open(p).convert("RGB"))[:, :, ::-1])]
    assert not [h for h in hits if h.startswith("ShopFus")]
    # The PC client on the LLC zh-CN mod (#1011, #1015): five of its stills read one too (the red banners and buttons again;
    # the Luxcavation formation page has the SELECTED banners of its English page, LuxTeamSelect).
    assert [h for h in hits if h.startswith("pc-zh-")] == ["pc-zh-identities", "pc-zh-lux-team-select", "pc-zh-mirror-entry",
                                                           "pc-zh-notices-event", "pc-zh-title"]
    hits = [h for h in hits if not h.startswith("pc-zh-")]
    assert hits == ["BattleTurnFocused", "EntryNewRun", "EntryParallelOn", "EntryPaused", "Formation", "LuxConsecExp10Open",
                    "LuxConsecExp2Open", "LuxConsecExp9Open", "LuxEventCommence", "LuxEventContinue", "LuxEventPassed",
                    "LuxEventText", "LuxTeamSelect", "LuxTeamSelectChain", "ShopIdSkillSearchAll", "ShopIdSkillSearchConfirm",
                    "ShopIdSkillSearchConnecting", "ShopIdSkillSearchDimmed", "StarlightConfirm", "StarlightConfirmConnecting",
                    "StarlightPage", "WipeDialog"]


def test_an_unselectable_cell_is_told_by_its_tag_though_it_is_flat():
    # #378: the EX gift a failed fusion gives shows dim, as flat as an empty cell (live: read as no gift, the list's places
    # broken), its red "Unselectable" tag over its top edge. Of tests/shop's fuse page crops only that cell has it.
    import shop_actions  # noqa: PLC0415  (test_gift_cells' MaaFramework child imports this file before its Resource)
    ex = screen_with("fuse_ex")
    assert [c for c, (x, y) in enumerate(shop_actions.FUSE_CELLS) if s.filled(ex, x, y)] == [0, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13]
    assert [c for c, (x, y) in enumerate(shop_actions.FUSE_CELLS) if s.unselectable(ex, x, y)] == [1]
    for name in [n for n in CROP_AT if n.startswith("fuse") and n != "fuse_ex"]:
        image = screen_with(name)
        assert not [c for c, (x, y) in enumerate(shop_actions.FUSE_CELLS) if s.unselectable(image, x, y)], name


def test_the_unselectable_sweep_over_tests_screens_hits_no_fuse_page():
    # CODING_STANDARDS' sweep: the tag is looked for on the fuse page only (shop_actions.held). No fuse page of tests/screens has
    # one at a cell of its grid; two map screens read one at cell 9's place.
    import shop_actions  # noqa: PLC0415  (as above)
    hits = []
    for png in sorted(SCREENS.glob("*.png")):
        img = Image.open(png)
        if img.size == (1280, 720):
            image = np.asarray(img.convert("RGB"))[:, :, ::-1]
            hits += [f"{png.stem} {c}" for c, (x, y) in enumerate(shop_actions.FUSE_CELLS) if s.unselectable(image, x, y)]
    # pc-zh-drive (#1011): the Drive page's red marker sits at cell 1's place; the fuse page is not on it.
    assert hits == ["MapBossDarkAfterShop 9", "MapFloor4Panned 9", "pc-zh-drive 1"]


def test_an_ex_gift_shows_its_green_ex_where_the_numerals_go():
    # #449: an EX gift's cell has a green "EX" for its tier numerals: dimmed on the fuse page (fuse_ex, cell 1, A Certain
    # Philosophy), bright on a sell page (unseen live). Of tests/shop's fuse and sell crops only that cell shows it.
    import shop_actions  # noqa: PLC0415  (as above)
    for name, page in [(n, "fuse") for n in CROP_AT if n.startswith("fuse")] + [("sell", "sell")]:
        image = screen_with(name)
        cells = shop_actions.FUSE_CELLS if page == "fuse" else shop_actions.SELL_CELLS
        shown = [c for c, (x, y) in enumerate(cells) if shop_actions.held(image, x, y, page) and s.ex_mark(s.cell_crop(image, x, y, OWNED))]
        assert shown == ([1] if name == "fuse_ex" else []), name


def test_the_ex_mark_sweep_over_tests_screens_hits_no_shop_page_but_gregors_replacement_dialog():
    # CODING_STANDARDS' sweep: read_cells looks for the "EX" only on a shop page's cell holding a gift whose numeral it did
    # not read. No fuse or sell page of tests/screens has one; 15 other screens do (green art, map nodes, banners at a cell's
    # place; BattleEgoCard, BattleEgoCardsTwo: the green E.G.O card's frame, #468; ThemePackWedge: the green "Walpurgis Night"
    # title art of a theme pack card, #773), and so does Gregor's skill replacement
    # dialog (#453), the one with two options dimmed.
    import shop_actions  # noqa: PLC0415  (as above)
    hits = set()
    for png in sorted(SCREENS.glob("*.png")):
        img = Image.open(png)
        if img.size != (1280, 720):
            continue
        image = np.asarray(img.convert("RGB"))[:, :, ::-1]
        for page, cells in (("fuse", shop_actions.FUSE_CELLS), ("sell", shop_actions.SELL_CELLS)):
            for x, y in cells:
                cell = s.cell_crop(image, x, y, OWNED)
                if shop_actions.held(image, x, y, page) and s.tier(cell) is None and s.ex_mark(cell):
                    hits.add(png.stem)
    # #453: only Gregor's dialog (two options dimmed) has a green skill icon where a fuse or sell cell is; Don Quixote's
    # (ShopReplaceSkillAll, PickedMiddle, PickedRight) has none there. #456's ID Skill Search dialog of Gregor is the same
    # dialog (Cost or Starlight); Ryōshū's (ShopIdSkillSearchAll) has none there.
    gregor_dialog = ["ShopIdSkillSearchDialog", "ShopIdSkillSearchPicked", "ShopIdSkillSearchStarlight",
                     "ShopReplaceSkillDimmed", "ShopReplaceSkillPickedLeft"]
    assert sorted(hits) == ["BattleEgoCard", "BattleEgoCardsTwo", "BattlePause", "BattleTurnEven", "EnkephalinAssembled", "GiftSearchSelected", "HelpPagerSinners",
                            "Mailbox", "MainWindow", "MainWindowFadeIn", "MainWindowLater", "MainWindowLowEnkephalin.synthetic",
                            "MapHardRest.synthetic", *gregor_dialog, "ThemePackWedge", "Victory"]


def test_the_get_popup_tells_an_ex_gift_by_its_green_mark():
    # #449: after a fusion short of its 99%, the GET! popup shows the EX gift it gave with a green "EX" at its icon's top
    # left; any other gift shows its yellow tier numeral there (GiftGet: II, after a Gift Search; GiftGetOverMap: III).
    assert s.ex_got(screen_with("get_ex"))
    for name in ("GiftGet", "GiftGetOverMap", "GiftSearchGet"):
        assert not s.ex_got(np.asarray(Image.open(SCREENS / f"{name}.png").convert("RGB"))[:, :, ::-1]), name


@pytest.mark.parametrize("name, ex, tier", [("get_i", False, 1), ("get_ii", False, 2), ("get_iii", False, 3),
                                            ("get_iv", False, 4), ("get_ex", True, None)])
def test_the_get_popup_tells_its_gifts_tier_by_the_yellow_numeral(name, ex, tier):
    # #451: a fusion's tier goes by the table and Forecasts' % is the keyword's, but when that tier's gifts are all taken the
    # game may give another tier: the GET! popup shows the gift made's own, its yellow numeral where an EX gift's "EX" goes.
    # Read on the popup's first frame, still sliding in; the EX shows no numeral and stays an EX.
    image = screen_with(name)
    assert (s.ex_got(image), s.got_tier(image)) == (ex, tier)


def test_the_get_popup_tier_sweep_over_tests_screens_reads_the_get_popups_and_three_others():
    # CODING_STANDARDS' sweep: got_tier reads gift_get's screenshot, its GET! title read, after a fusion only. Of the 1280x720
    # screens of tests/screens the three GET! popups read their gift's tier; three other screens have a yellow bar in the box.
    hits = {}
    for png in sorted(SCREENS.glob("*.png")):
        img = Image.open(png)
        if img.size == (1280, 720) and (t := s.got_tier(np.asarray(img.convert("RGB"))[:, :, ::-1])):
            hits[png.stem] = t
    # The PC client's zh-CN stills (#1011) add two yellow bars of their own: the settings dialog and the Sinners teams page.
    assert hits == {"GiftGet": 2, "GiftGetOverMap": 3, "GiftSearchGet": 3, "BattleTurnFocused": 1, "SinnersTab": 1,
                    "TeamSelect": 1, "pc-zh-settings-general": 1, "pc-zh-sinners-teams": 1}


def test_the_get_popup_sweep_over_tests_screens_hits_the_skill_replacement_confirm_and_one_map():
    # CODING_STANDARDS' sweep: gift_get's screenshot is looked at only after a fusion. Of the 1280x720 screens of tests/screens
    # the skill replacement's second layer (#453) reads an "EX" at the popup's icon corner: its green SKILL 1 icon sits there.
    # Floor 7's Line 2 map (#854) reads one too, its green field there; a map is no fusion's GET! popup, so it is never asked.
    hits = []
    for png in sorted(SCREENS.glob("*.png")):
        img = Image.open(png)
        if img.size == (1280, 720) and s.ex_got(np.asarray(img.convert("RGB"))[:, :, ::-1]):
            hits.append(png.stem)
    assert hits == ["MapInfinityFloor7Line2", "ShopReplaceSkillConfirm", "ShopReplaceSkillConnecting"]


def test_the_forecasts_row_sweep_over_tests_screens_finds_no_unlisted_hit():
    # CODING_STANDARDS' sweep: the reading is asked on the fuse page only, yet of the 1280x720 screens of tests/screens
    # one other reads a tier (a yellow numeral in the box on the gift-get page over the map).
    hits = {}
    for png in sorted(SCREENS.glob("*.png")):
        img = Image.open(png)
        if img.size == (1280, 720):
            hits[png.stem] = s.forecast_tier(np.asarray(img.convert("RGB"))[:, :, ::-1])
    # ShopFuseRecipeTwo (#304) is a fuse page with a recipe placed: its row reads III Guaranteed.
    assert {k: v for k, v in hits.items() if v} == {"GiftGetOverMap": 1, "ShopFuseRecipe": 4, "ShopFuseRecipeTwo": 3}


def test_pick_fusion_leaves_out_a_refused_group():
    # #285: the page turned down a III + III + II (a IV by the points); the next best is made, and none when every group
    # was turned down. The forecast depends on the tiers only: another III + III + II is left out, too.
    materials = [("a", 3), ("b", 3), ("c", 2), ("d", 1)]
    assert s.pick_fusion(materials, 3, SHOP, POINTS, condition="tier4") == [(list("abc"), 4)]
    assert s.pick_fusion(materials, 3, SHOP, POINTS, condition="tier4", refused=[(2, 3, 3)]) == []
    assert s.pick_fusion(materials, 3, SHOP, POINTS) == [(list("abc"), 4)]
    assert s.pick_fusion(materials, 3, SHOP, POINTS, refused=[(2, 3, 3)]) == [(list("acd"), 3)]  # fewest points of the III
    assert s.pick_fusion(materials + [("e", 2)], 3, SHOP, POINTS, condition="tier4", refused=[(2, 3, 3)]) == []


SELL_OCR = [  # Maa OCR of the sell page's grid (crop "sell"): coins read as 米/水/*, icon art as junk
    ('生', (656, 330, 29, 40)), ('米', (659, 293, 21, 21)), ('Rooy', (678, 342, 35, 48)), ('100', (680, 293, 26, 20)),
    ('100', (680, 400, 26, 21)), ('*', (755, 294, 19, 19)), ('水', (756, 402, 17, 18)), ('2', (760, 479, 12, 12)),
    ('50', (773, 292, 23, 22)), ('97', (775, 400, 19, 20)), ('米', (847, 296, 14, 15)), ('水', (848, 403, 18, 16)),
    ('Fa', (857, 349, 20, 17)), ('131', (867, 294, 20, 18)), ('91', (867, 401, 18, 19)), ('关', (936, 399, 22, 22)),
    ('*', (940, 295, 17, 18)), ('0', (949, 441, 27, 23)), ('99', (958, 294, 20, 19)), ('101', (958, 401, 21, 19)),
    ('光', (973, 378, 23, 23)), ('61N', (977, 487, 18, 8)), ('米', (1029, 401, 21, 19)), ('*', (1031, 295, 18, 18)),
    ('石', (1039, 452, 14, 13)), ('ZA', (1048, 463, 14, 13)), ('93', (1050, 294, 20, 19)), ('96', (1050, 401, 21, 19)),
    ('4', (1053, 255, 9, 12)),
]


def test_sell_prices_are_the_numbers_under_each_cell():
    cells = [(683 + 92 * c, y) for y in (258, 363, 473) for c in range(5)]
    assert s.cell_prices(SELL_OCR, cells) == {0: 100, 1: 50, 2: 131, 3: 99, 4: 93, 5: 100, 6: 97, 7: 91, 8: 101, 9: 96}


def test_buy_plan_takes_the_queue_order_not_the_tier_or_the_price_and_buys_from_the_back():
    # #298: (grid index, place in the buy queue, price) of the offers on show the list wants.
    offers = [(0, 3, 140), (1, 1, 200), (3, 0, 250), (4, 2, 180)]
    # Queue order 3, 1, 4, 0 though 0 is the cheapest; 140 no longer fits after them. Bought last cell first,
    # so the offers before it keep their places (a bought one moves to the end of the grid).
    assert s.buy_plan(offers, 700, 0, sold=False) == ([4, 3, 1], None)
    assert s.buy_plan(offers, 700, 100, sold=False) == ([3, 1, 0], None)  # the reserve: 180 no longer fits, the cheaper 140 does
    assert s.buy_plan(offers, 600, 100, sold=False) == ([3, 1], None)
    assert s.buy_plan([(2, 1, 150), (5, 1, 140)], 200, 0, sold=False) == ([5], None)  # one gift twice on show: the cheaper


def test_buy_plan_sells_first_when_the_first_in_the_queue_is_too_dear():
    offers = [(0, 4, 140), (2, 0, 250)]
    assert s.buy_plan(offers, 200, 0, sold=False) == ([], 250)  # nothing bought: the next round sells for it
    assert s.buy_plan(offers, 200, 0, sold=True) == ([0], None)  # sold already (or nothing to sell): what fits
    assert s.buy_plan([], 200, 0, sold=False) == ([], None)


def test_an_offer_tagged_not_enough_cost_is_told_by_its_red_not_by_its_ocr():
    # Live 2026-10-18: OCR missed the tag and read Elytra's red 160 as 16, so it was tapped (opened no purchase dialog).
    OFFER = [(624 + 154 * c, y) for y in (265, 418) for c in range(4)]
    short = screen_with("offers_short")
    assert [s.short_cell(short, x, y) for x, y in OFFER] == [False, True, True, True, False, False, False, False]
    for name in ("offers", "offers_super"):  # affordable offers, skills and a Purchased one show no red
        image = screen_with(name)
        assert not any(s.short_cell(image, x, y) for x, y in OFFER), name


def test_a_red_gift_on_an_affordable_offer_is_not_short():
    # The user: a red gift must not read as never affordable. offers_red: Fragment of Hellfire, a red gem (261 red
    # pixels in its frame), sells for an orange 400.
    image = screen_with("offers_red")
    assert not s.short_cell(image, 932, 265)
    # Worst case: red art over the whole card, up to the Not Enough Cost tag's place; the price stays orange.
    image[265 - 37:265 + 37, 932 - 37:932 + 37] = (0, 0, 200)
    assert not s.short_cell(image, 932, 265)
