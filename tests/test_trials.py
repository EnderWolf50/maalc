"""Mounting Trials after a boss (#381, spec 03 section 12): the trials.yaml table, telling a card's trial, its score,
and PickGift on a boss page."""

import re
import sys
from pathlib import Path

import numpy as np
import pytest
import yaml
from PIL import Image

import actions
import event_actions
import gifts
import rewards as r
import test_actions
from agent_patch import patch_all

clock, context = test_actions.clock, test_actions.context  # its fixtures
ROOT = Path(__file__).resolve().parent.parent
TABLE = yaml.safe_load((ROOT / "assets/resource/base/data/trials.yaml").read_text(encoding="utf-8"))
MODEL = TABLE["model"]


def pool(n):
    return r.trials_of(TABLE, n)


def test_the_table_holds_every_pool_of_a_15_floor_run():
    assert TABLE["client"] == "1.119.0"
    assert TABLE["pools"] == {1: 6, 2: 7, 3: 8, 4: 9, 5: 8, 6: 8, 7: 8, 8: 8, 9: 8, 10: 7, 11: 7, 12: 7, 13: 7, 14: 7}
    assert len(TABLE["trials"]) == 105
    assert [sum(t["pool"] == n for t in TABLE["trials"].values()) for n in TABLE["pools"]] == list(TABLE["pools"].values())
    assert MODEL == {"early_pools": 4, "level": 0.36, "coin_budget": 0, "coin_in": 1.5, "coin_over": 3.0}
    assert "Project Moon" in (ROOT / "assets/resource/base/data/trials.yaml").read_text(encoding="utf-8")


@pytest.mark.parametrize("name, effects, score", [
    ("Growth II", {"hp": 10}, 0.05),
    ("Take Less Damage", {"taken": 5}, 4.0),  # pools 1-4: Damage Taken, Damage Dealt and Coin Power are never taken
    ("Brutality", {"coin": 1}, 4.0),
    ("Final Power Boost", {"final": 1, "hp": 5}, 1.075),
    ("Body Up II", {"offense": 2, "defense": 3, "hp": 12.5}, 0.8025),  # the static Max HP, not the description's 10%
    ("Brutality II", {"coin": 1, "dealt": 5}, 2.0),  # pools 5+: a Coin unit 1.5 in the budget, 1% damage 0.1
    ("Growth XIII", {"coin": 1, "offense": 3, "defense": 3, "hp": 80, "dealt": 10, "boss_hp": 30}, 4.13),
])
def test_scores_follow_the_model(name, effects, score):
    assert TABLE["trials"][name]["effects"] == effects
    assert TABLE["trials"][name]["score"] == pytest.approx(score)


def test_an_enemy_level_up_weighs_an_offense_and_a_defense_level():
    # The user, 2026-10-31: a level up is Offense Level +1 and Defense Level +1, 0.34 + 0.02 pt
    late = TABLE["weights"]["late"]
    assert MODEL["level"] == pytest.approx(late["offense"] + late["defense"])


def test_every_score_is_its_effects_weighed_by_the_file_s_own_weights():
    # Without the game data (CI): the scores and the weights in the file agree, whatever the tool's run
    for name, t in TABLE["trials"].items():
        weights = TABLE["weights"]["early" if t["pool"] <= MODEL["early_pools"] else "late"]
        assert t["score"] == pytest.approx(sum(weights[k] * v for k, v in t["effects"].items()), abs=1e-4), name


@pytest.mark.parametrize("text, effects", [
    ("Defense Level +1, Max HP +7.5%", {"defense": 1, "hp": 7.5}),
    ("Defense Level +1. Max HP +7.5%", {"defense": 1, "hp": 7.5}),  # OCR reads the comma as a dot
    ("Offense Level+3 Defense Level +2, Max HP +10%", {"offense": 3, "defense": 2, "hp": 10}),
    ("Plus Coin Power +1, Minus Coin Power -1", {"coin": 1}),
    ("Defense Skill Final Power +1", {"defskill": 1}),
    ("Final Power +1, Max HP +5%", {"final": 1, "hp": 5}),
    ("Damage Taken -5%", {"taken": 5}),
    ("Clash Power +1, Offense Level +8, Defense Level +3, Max HP +40%, Damage Dealt +10%, Boss Max HP +30%",
     {"clash": 1, "offense": 8, "defense": 3, "hp": 40, "dealt": 10, "boss_hp": 30}),
    ("Defense Skill Final Power", {}),  # its "+1" on the next line not read: nothing to go by
    ("", {}),
])
def test_parse_effects_reads_an_effect_line(text, effects):
    assert r.parse_effects(text) == effects


def test_a_name_is_looked_for_in_the_pool_of_the_floor_just_cleared():
    assert r.read_trial("Resilient V", "", pool(3)) == ("Resilient V", "name")
    assert r.read_trial("Resilient V", "", pool(2)) == (None, None)  # not in pool 2
    assert r.read_trial("Resi1ient V", "", pool(3)) == ("Resilient V", "name")  # an OCR slip
    assert r.read_trial("Growth Il", "", pool(2)) == (None, None)  # a numeral misread is no name
    assert r.read_trial("Keen I", "", pool(3)) == (None, None)  # Keen II and III: the fuzzy match would pick one


def test_the_effect_line_wins_over_the_name():
    # #381, 2026-10-28 floor 2: Growth II scored as Growth I, the OCR (likely) dropping an I; the line tells them apart.
    assert r.read_trial("Growth I", "Max HP +10%", pool(2)) == ("Growth II", "effects")
    assert r.read_trial("Growth Il", "Max HP +10%", pool(2)) == ("Growth II", "effects")
    assert r.read_trial("", "Defense Level +4, Max HP +5%", pool(3)) == ("Resilient V", "effects")
    # Body Up II shows Max HP +10% (static 12.5%): the trial whose other values agree, not Body Up III's +10%
    assert r.read_trial("", "Offense Level +2 Defense Level +3, Max HP +10%", pool(4)) == ("Body Up II", "effects")
    # a line cut short names no trial: the name decides
    assert r.read_trial("Defense Skill Up", "Defense Skill Final Power", pool(1)) == ("Defense Skill Up", "name")
    assert r.read_trial("Resilient II", "Defense Level +1, Max HP", pool(2)) == ("Resilient II", "name")


def test_two_trials_the_line_fits_equally_leave_the_decision_to_the_name():
    # #640 (rewards.py): a tie in the effect line (the first two have the same effects) is no answer.
    twins = {"Alpha I": {"effects": {"hp": 5.0}}, "Beta I": {"effects": {"hp": 5.0}}}
    assert r.read_trial("Alpha I", "Max HP +5%", twins) == ("Alpha I", "name")
    assert r.read_trial("Beta I", "Max HP +5%", twins) == ("Beta I", "name")
    # one of them fitting better wins on the line alone
    same_keys = {"Alpha I": {"effects": {"hp": 5.0, "base": 1.0}}, "Beta I": {"effects": {"hp": 6.0, "base": 1.0}}}
    assert r.read_trial("Beta I", "Max HP +5%, Base Power +1", same_keys) == ("Alpha I", "effects")


def test_a_line_whose_numbers_fit_no_trial_names_none_by_the_line():
    # #640 (rewards.py): the keys of the line are a trial's, but not one number agrees: the name decides.
    trials = {"Alpha I": {"effects": {"hp": 5.0}}}
    assert r.read_trial("Alpha I", "Max HP +9%", trials) == ("Alpha I", "name")
    assert r.read_trial("Nothing", "Max HP +9%", trials) == (None, None)


def test_an_unread_card_scores_the_pool_s_worst():
    scores = r.scores(pool(4), MODEL)
    assert max(scores.values()) == scores["Headstrong II"] == pytest.approx(40)
    assert r.scores(pool(2), MODEL, overrides={"Growth II": 1.5})["Growth II"] == 1.5


def test_coin_units_past_the_run_budget_cost_coin_over():
    brutality = {"Brutality III": TABLE["trials"]["Brutality III"]}  # pool 6: Coin 1, Dealt 5%
    assert r.scores(brutality, MODEL)["Brutality III"] == pytest.approx(3.5)  # budget 0 (the default): 3.0 a unit
    budget = MODEL | {"coin_budget": 2}
    assert r.scores(brutality, budget, coins=1)["Brutality III"] == pytest.approx(2.0)  # 1 of 2 left: in the budget
    assert r.scores(brutality, budget, coins=2)["Brutality III"] == pytest.approx(3.5)
    v = {"Brutality V": TABLE["trials"]["Brutality V"]}  # pool 8: Coin 2, Dealt 7.5%
    assert r.scores(v, budget, coins=1)["Brutality V"] == pytest.approx(3.75 + 1.5)  # one unit in, one over
    # pools 1-4 weigh Coin at 4 pt a unit whatever the budget
    assert r.scores({"Brutality": TABLE["trials"]["Brutality"]}, budget)["Brutality"] == pytest.approx(4)


def test_the_gift_score_rises_half_a_point_a_tier_for_main_and_other():
    assert [r.gift_score("main", t) for t in (1, 2, 4, None)] == [3, 3.5, 4.5, 3]  # unread: tier I
    assert r.gift_score("other", 3) == 3
    assert r.gift_score("owned", 4) == r.gift_score("avoid", 2) == 0


def test_the_gift_score_of_a_want_class_ignores_the_tier():
    # #416 / #419: pack-want 9, want 6, material 5.5; the tier adds half a point to main and other only
    assert [r.gift_score(c, t) for c in ("pack-want", "want", "material") for t in (None, 1, 5)] == [9] * 3 + [6] * 3 + [5.5] * 3
    assert [r.gift_score(c, 3) for c in ("main", "other", "owned", "avoid")] == [4, 3, 0, 0]


def card(kind, category=None, tier=None, cost=None):
    return r.Card(kind, tier, cost, kind, 1, None, category)


def test_a_pack_want_loses_only_when_its_trial_outweighs_the_gap():
    # #416 Boss page: 9 against a main II card (3.5, no trial) is a 5.5 gap; the trial counts 1 pt = 1 point
    rival = card("main", tier=2, cost=0.0)
    assert r.rank_gifts([card("other", "pack-want", 1, 5.4), rival]) == [0, 1]
    assert r.rank_gifts([card("other", "pack-want", 1, 5.6), rival]) == [1, 0]
    # a plain want (6) loses from 2.5
    assert r.rank_gifts([card("other", "want", 1, 2.4), rival]) == [0, 1]
    assert r.rank_gifts([card("other", "want", 1, 2.6), rival]) == [1, 0]


def test_the_want_classes_rank_pack_want_then_want_then_material_then_main_whatever_the_tier():
    cards = [card("main", tier=5), card("other", "material"), card("other", "want"), card("main", "pack-want"), card("other", tier=5)]
    assert r.rank_gifts(cards) == [3, 2, 1, 0, 4]


def test_an_owned_or_avoided_card_stays_below_the_want_classes_it_would_be():
    # category() puts owned and avoid before the want class; avoid is last whatever its score
    assert r.category("owned", "want") == "owned" and r.category("avoid", "pack-want") == "avoid"
    assert r.rank_gifts([card("avoid", "avoid"), card("owned", "owned"), card("other", "material")]) == [2, 1, 0]
    assert r.rank_gifts([card("avoid", "avoid", cost=0.0), card("other", cost=30.0)]) == [1, 0]


def test_a_want_card_line_shows_its_category_score_and_total():
    c = r.Card("other", 2, 4.72, "Rusted Muzzle", 9089, "Take Less Damage +2 score 4", "want")
    assert r.card_line(c) == "Rusted Muzzle/want gift 6 tier II trial Take Less Damage +2 score 4 total 1.28"
    assert r.card_line(r.Card("other", None, None, "Gift", 9764, None, "pack-want")) == "Gift/pack-want gift 9 total 9"


def test_rank_gifts_takes_level_ups_at_0_36_a_level():
    # card = gift - (trial + 0.36 x N), ties to the lighter trial, then the leftmost
    cards = [("main", 1, r.burden(4.0, 2, MODEL)), ("other", 1, r.burden(0.1, 1, MODEL)), ("owned", 1, r.burden(0.8, 1, MODEL))]
    assert r.rank_gifts(cards) == [1, 2, 0]
    assert r.burden(0.1, None, MODEL) == pytest.approx(0.82)  # N unread counts as 2
    assert r.rank_gifts([("main", 1, 1.0), ("other", 1, 0.0)]) == [1, 0]  # 2 = 2: the lighter first
    assert r.rank_gifts([("other", None, None), ("main", None, None), ("owned", None, None)]) == [1, 0, 2]


def test_an_avoided_gift_is_ranked_last():
    # #90 (the user, 2026-10-18): taken only when nothing else is left, rather than a random trial.
    assert r.rank_gifts([("avoid", 1, None), ("owned", 1, None), ("main", 1, None)]) == [2, 1, 0]
    assert r.rank_gifts([("avoid", 1, 0.0), ("other", 1, 40.0)]) == [1, 0]


# The three boss pages of the 2026-10-28 NORMAL run (#381): (kind, the tier the gift data gives, trial, Enemy Level Up N)
PAGES = {
    2: [("other", 3, "Resilient II", 2), ("other", 1, "Resilient III", 1), ("other", 1, "Growth II", 2)],  # Disk Fragment, Phlebotomy Pack, Blue Zippo Lighter
    3: [("other", 1, "Resilient V", 2), ("other", 2, "Final Power Boost", 1), ("owned", 2, "Keen III", 1)],  # Ashes to Ashes, Barbed Lasso, Nebulizer
    4: [("other", 1, "Body Up III", 1), ("main", 2, "Brutality", 2), ("owned", 1, "Body Up II", 1)],  # Burning Intellect, Huge Gift Sack, Pendant of Nostalgia
}


def ranked(page, floor, tiers=True):
    scores = r.scores(pool(floor), MODEL)
    return r.rank_gifts([(kind, tier if tiers else None, r.burden(scores[name], n, MODEL)) for kind, tier, name, n in page])


def pick(floor, tiers=True):
    return PAGES[floor][ranked(PAGES[floor], floor, tiers)[0]][2:]


def test_the_2026_10_28_pages_without_the_tier_bonus_pick_as_the_issue_says():
    # #381's update: Resilient III +1, Resilient V +2, Body Up III +1 (no longer Brutality +2), worked out from main 3 /
    # other 2 / owned 0 alone
    assert [pick(f, tiers=False) for f in PAGES] == [("Resilient III", 1), ("Resilient V", 2), ("Body Up III", 1)]


def test_the_2026_10_28_pages_with_their_gifts_tiers():
    # The same pages with each gift's tier: Disk Fragment is tier III (2 + 1 = 3 - (0.0575 + 0.72) = 2.22 over Phlebotomy
    # Pack's 1.58); Barbed Lasso's tier II (2.5 - (1.075 + 0.36) = 1.065) stays under Ashes to Ashes' 2 - (0.105 + 0.72) = 1.175.
    assert [pick(f) for f in PAGES] == [("Resilient II", 2), ("Resilient V", 2), ("Body Up III", 1)]


# The four boss pages of the 2026-10-30 HARD run (#381's live test, Select 0/2): (kind, tier, trial, N), screen order
HARD_PAGES = {
    1: [("other", 2, "Take Less Damage", 1), ("other", 1, "Defense Skill Up", 2),  # Melted Spring, Lithograph
        ("owned", 1, "Growth I", 2), ("other", 2, "Offense Level Up I", 2)],  # Ornamental Horseshoe, Barbed Lasso
    2: [("other", 1, "Body Up I", 1), ("other", 1, "Resilient II", 1),  # Burial Curse, Layered Bandages
        ("main", 1, "Offense Level Up II", 1), ("owned", 2, "Growth II", 1)],  # Devil's Share, Cigarette Holder
    3: [("other", 2, "Base Power Boost", 1), ("other", 1, "Keen II", 2),  # Milepost of Survival, Blue Zippo Lighter
        ("main", 3, "Keen III", 1), ("other", 3, "Resilient IV", 2)],  # Four-leaf Clover, Disk Fragment
    4: [("other", 1, "Growth IV", 1), ("other", 2, "Keen IV", 2),  # Headless Portrait, Town-protecting Harpoon
        ("main", 3, "Headstrong II", 2), ("avoid", 2, "Final Power Spurt", 1)],  # Endorphin Kit, White Gossypium
}


@pytest.mark.parametrize("floor, taken", [(1, {3, 1}), (2, {1, 2}), (3, {2, 3}), (4, {0, 1})])
def test_the_2026_10_30_hard_pages_take_the_cards_they_took_live(floor, taken):
    # Live at weight 2 and 0.5 a level; the weight gone and 0.36 a level, floor 2 takes Devil's Share (3 - (0.68 + 0.36)
    # = 1.96) before Layered Bandages (1.58), the same two cards.
    assert set(ranked(HARD_PAGES[floor], floor)[:2]) == taken


def boss_page(context, monkeypatch, cards, floor=None, slots=1, says=None):
    """A boss gift page whose OCR reads cards [(gift text, owned, N, trial name, effect lines)] (the trial half's read,
    TRIAL_HALF), card i centred at 375 + 264 i, Select 0/1; a Sinking team. Its taps and log lines."""
    taps, logs = [], []
    patch_all(monkeypatch, "tap", lambda context, x, y, wait=1.0: taps.append((x, y)))
    patch_all(monkeypatch, "log", logs.append)
    centres = [375 + 264 * i for i in range(len(cards))]
    halves = {(x - 125, 438, 250, 105): [(f"+{n}", (x - 103, 444, 22, 22)), (name, (x - 4, 448, 90, 20))]
              + [(t, (x - 92, 486 + 20 * k, 177, 20)) for k, t in enumerate(lines)]
              for x, (_, _, n, name, lines) in zip(centres, cards)}

    def ocr(context, image, roi, only_rec=False):
        if roi == event_actions.GIFT_CARDS:
            return [r for x, (gift, owned, *_) in zip(centres, cards) for r in
                    [("Acquire E.G.O Gift", (x + 7, 152, 107, 22)), (gift, (x - 60, 181, 120, 20)),
                     ("Mounting Trials", (x + 10, 421, 98, 16))] + ([("Owned", (x - 80, 152, 55, 17))] if owned else [])
                    + ([(says, (x - 60, 300, 120, 20))] if says else [])]
        if tuple(roi) in halves:
            return halves[tuple(roi)]
        picked = any(y == 300 for _, y in taps)
        if roi == event_actions.GIFT_COUNT:
            return [(f"Select {min(slots, sum(y == 300 for _, y in taps))}/{slots}", (1080, 565, 100, 30))]
        if roi == event_actions.REFUSE_GIFT and not (event_actions.GIFT_SELECT in taps and picked):
            return [("Refuse Gift", (900, 570, 100, 25))]
        return []
    patch_all(monkeypatch, "ocr", ocr)
    actions.RUN.update(settings={"trial_risk_overrides": []}, team={**test_actions.NO_GOSSYPIUM, "keyword": "Sinking"})
    if floor:
        actions.RUN["floor"] = floor
    return taps, logs


FLOOR_3 = [("Ashes to Ashes", False, 2, "Resilient V", ["Defense Level +4, Max HP", "+5%"]),
           ("Barbed Lasso", False, 1, "Final Power Boost", ["Final Power +1, Max HP", "+5%"]),
           ("Nebulizer", True, 1, "Keen III", ["Offense Level +3, Max HP", "+5%"])]


@pytest.mark.parametrize("floor", [3, None])  # the floor unknown after a restart: every trial, the names are unique
def test_a_boss_page_takes_the_card_whose_trial_and_level_ups_weigh_least(context, monkeypatch, floor):
    # The named gifts of the 2026-10-28 floor-3 page retain their tiers on a black screen without numerals.
    taps, logs = boss_page(context, monkeypatch, FLOOR_3, floor)
    assert event_actions.PickGift().run(context, None)
    assert [t for t in taps if t[1] == 300] == [(375, 300)]
    assert logs[0] == ("gifts: Ashes to Ashes/other gift 2 tier I trial Resilient V +2 score 0.105 total 1.175, "
                       "Barbed Lasso/other gift 2.5 tier II trial Final Power Boost +1 score 1.075 total 1.065, "
                       "Nebulizer/owned gift 0 tier II trial Keen III +1 score 1.045 total -1.405: order [0, 1, 2]")
    assert "trial_coins" not in actions.RUN


def test_an_unmatched_boss_gift_uses_the_numeral_over_its_icon(context, monkeypatch):
    # Simulate an unreadable Barbed Lasso title on the floor-3 capture. The II on its icon still gives it 2.5 points.
    image = np.asarray(Image.open(ROOT / "tests/screens/BossGiftTrialsFloor3.png").convert("RGB"))[:, :, ::-1].copy()
    context.tasker.controller.post_screencap.return_value.wait.return_value.get.return_value = image
    cards = [FLOOR_3[0], ("Zzqx Glorp", *FLOOR_3[1][1:]), FLOOR_3[2]]
    taps, logs = boss_page(context, monkeypatch, cards, 3)
    assert event_actions.PickGift().run(context, None)
    assert [t for t in taps if t[1] == 300] == [(375, 300)]
    assert logs[0] == ("gifts: Ashes to Ashes/other gift 2 tier I trial Resilient V +2 score 0.105 total 1.175, "
                       "'Zzqx Glorp'/other gift 2.5 tier II trial Final Power Boost +1 score 1.075 total 1.065, "
                       "Nebulizer/owned gift 0 tier II trial Keen III +1 score 1.045 total -1.405: order [0, 1, 2]")


def test_a_fight_s_gift_page_does_not_weigh_tiers(context, monkeypatch):
    # #381 adds the tier on the boss page only: a fight's page stays main > other > owned. A main tier I card on the left,
    # an other tier IV on the right (3.5 over 3, were tiers counted).
    taps = test_actions.gift_page(context, monkeypatch, ["Ashes to Ashes", "Fragment of Hellfire"])  # "Inflict Bleed" on both
    actions.RUN["team"]["keyword"] = "Bleed"
    inner = actions.ocr
    patch_all(monkeypatch, "ocr", lambda context, image, roi, only_rec=False: [
        (t.replace("Bleed", "Burn") if b[0] > 400 else t, b) for t, b in inner(context, image, roi, only_rec)])
    event_actions.PickGift().run(context, None)
    assert [t for t in taps if t[1] == 300] == [(236, 300)]


def select_alone(monkeypatch):
    """The Select button reads "Select" alone, as on a page that takes one card (GiftChoiceNoCount.png, #494)."""
    inner = actions.ocr
    patch_all(monkeypatch, "ocr", lambda context, image, roi, only_rec=False:
              [("Select", (1102, 566, 73, 26))] if roi == event_actions.GIFT_COUNT else inner(context, image, roi, only_rec))


def test_a_page_without_trials_whose_select_reads_alone_takes_its_best_card_alone(context, monkeypatch):
    taps = test_actions.gift_page(context, monkeypatch, ["Ashes to Ashes", "Barbed Lasso", "Nebulizer"])
    select_alone(monkeypatch)
    event_actions.PickGift().run(context, None)
    assert [t for t in taps if t[1] == 300] == [(236, 300)]


def test_a_boss_page_whose_select_reads_alone_takes_every_card(context, monkeypatch):
    # #494: a page with trials always showed its count, so "Select" alone there is a count missed (#81), not one pick
    taps, _ = boss_page(context, monkeypatch, FLOOR_3, 3)
    select_alone(monkeypatch)
    event_actions.PickGift().run(context, None)
    assert [t for t in taps if t[1] == 300] == [(375, 300), (639, 300), (903, 300)]


def test_a_card_read_by_its_effects_or_not_at_all_says_what_was_read(context, monkeypatch):
    cards = [("Disk Fragment", False, 2, "Resilient Il", ["Defense Level +1, Max HP", "+7.5%"]),
             ("Phlebotomy Pack", False, 1, "", [])]
    taps, logs = boss_page(context, monkeypatch, cards, 2)
    event_actions.PickGift().run(context, None)
    assert logs[0] == ("gifts: Disk Fragment/other gift 3 tier III trial Resilient II +2 score 0.0575 (by its effects, read 'Resilient Il' / "
                       "'Defense Level +1, Max HP +7.5%') total 2.2225, Phlebotomy Pack/other gift 2 tier I trial ? +1 score 12 "
                       "(unread: the pool worst, read '' / '') total -10.36: order [0, 1]")


def test_a_coin_power_trial_taken_counts_toward_the_run_s_budget(context, monkeypatch):
    actions.RUN["trial_coins"] = 1
    taps, logs = boss_page(context, monkeypatch, [("Huge Gift Sack", False, 2, "Brutality", ["Plus Coin Power +1, Minus", "Coin Power -1"])], 4)
    assert event_actions.PickGift().run(context, None)
    assert actions.RUN["trial_coins"] == 2 and logs[-1] == "trials: 2 Coin Power units this run"


def test_the_overrides_tab_s_note_gives_the_table_s_numbers():
    # The settings GUI explains a score with the level's pt and a few trials' scores (the user, 2026-10-31): both languages
    notes = re.findall(r'"trial\.note": "([^"]*)"', (ROOT / "gui/src/i18n.ts").read_text(encoding="utf-8"))
    assert len(notes) == 2
    for note in notes:
        assert f"{MODEL['level']:g}" in note
        assert "權重" not in note and "weight" not in note  # no trial risk weight any more
        for name in ("Growth II", "Final Power Boost", "Headstrong II"):
            score = re.escape(f"{TABLE['trials'][name]['score']:g}")
            assert re.search(rf"{name}\D{{0,20}}{score}\b", note), (name, note)


def test_the_table_is_what_the_game_data_gives_when_it_is_unpacked():
    from local_dir import local_dir  # noqa: PLC0415
    if not local_dir("unpack").joinpath("static").is_dir():
        pytest.skip("no unpacked game data")
    sys.path.insert(0, str(ROOT / "tools"))
    import trial_table  # noqa: PLC0415
    assert trial_table.main(["--check"]) == 0


def test_an_unmatched_title_is_logged_as_read_and_a_fight_s_page_logs_name_category_and_score(context, monkeypatch):
    logs = []
    patch_all(monkeypatch, "log", logs.append)
    test_actions.gift_page(context, monkeypatch, ["Ashes to Ashes", "Zzqx Glorp"])
    event_actions.PickGift().run(context, None)
    assert logs[0] == "gifts: Ashes to Ashes/main gift 3 total 3, 'Zzqx Glorp'/main gift 3 total 3: order [0, 1]"


def test_a_wanted_card_is_logged_with_its_category_and_score_and_picked_first(context, monkeypatch):
    # #418 / #419: the wanted card scores 6 (9 in a pack's own pool) against the main 3 on its left
    logs = []
    patch_all(monkeypatch, "log", logs.append)
    taps = test_actions.gift_page(context, monkeypatch, ["Zzqx Glorp", "Ashes to Ashes"])
    actions.RUN["team"] = {**test_actions.NO_GOSSYPIUM, "list": test_actions.wants(9003)}
    event_actions.PickGift().run(context, None)
    assert logs[0] == "gifts: 'Zzqx Glorp'/main gift 3 total 3, Ashes to Ashes/want gift 6 total 6: order [1, 0]"
    assert [t for t in taps if t[1] == 300] == [(536, 300)]


HARD_PAGE_1 = [("Melted Spring", False, 1, "Defense Level Up", []), ("Talisman Bundle", False, 1, "Defense Skill Up", []),
               ("Rusted Muzzle", False, 2, "Take Less Damage", []), ("Hellterfly's Dream", False, 2, "Growth I", [])]


def hard_page(context, monkeypatch, cards, wanted):
    """The 2026-10-30 HARD boss page (its four gifts and trials, Select 0/2) whose team list wants `wanted`."""
    taps, logs = boss_page(context, monkeypatch, cards, 1, slots=2, says="Inflict Sinking")
    actions.RUN["team"]["list"] = test_actions.wants(*wanted)
    actions.RUN["team"]["keyword"] = "Sinking"
    return taps, logs


def test_a_boss_page_without_wants_is_scored_as_before(context, monkeypatch):
    taps, logs = hard_page(context, monkeypatch, HARD_PAGE_1, [])
    assert event_actions.PickGift().run(context, None)
    assert logs[0].endswith("order [0, 3, 1, 2]")  # 3.1, 1.755, 1.54, -2.72
    assert [t[0] for t in taps if t[1] == 300] == [375, 1167]


def test_a_wanted_gift_on_a_boss_page_scores_6_minus_its_trial(context, monkeypatch):
    # Rusted Muzzle (not in a pack's own pool) wanted: Take Less Damage +2 costs 4 + 0.72, so 1.28, last of the four
    taps, logs = hard_page(context, monkeypatch, HARD_PAGE_1, [9089])
    assert event_actions.PickGift().run(context, None)
    assert "Rusted Muzzle/want gift 6 tier I trial Take Less Damage +2 score 4 total 1.28" in logs[0]
    assert logs[0].endswith("order [0, 3, 1, 2]")


def test_a_pack_want_on_a_boss_page_beats_a_main_card_through_a_heavy_trial(context, monkeypatch):
    # Regular Operational Gear (9778, in a pack's own pool, a material of the default list's fusion): 9 - 4.72 = 4.28 over
    # Melted Spring's 3.1 (main II), though its trial is the page's worst
    cards = [*HARD_PAGE_1[:2], ("Regular Operational Gear", *HARD_PAGE_1[2][1:]), HARD_PAGE_1[3]]
    taps, logs = hard_page(context, monkeypatch, cards, [])
    actions.RUN["team"]["list"] = gifts.default_list()
    assert event_actions.PickGift().run(context, None)
    assert "Regular Operational Gear/pack-want gift 9 tier III trial Take Less Damage +2 score 4 total 4.28" in logs[0]
    assert logs[0].endswith("order [2, 0, 3, 1]")
    assert [t[0] for t in taps if t[1] == 300] == [903, 375]


# -- the trials by game language (#1017) --------------------------------------------------------------------------------

DATA = Path(__file__).resolve().parent.parent / "assets/resource/base/data"


def test_every_trial_s_chinese_line_reads_as_its_effects_and_its_name_as_itself_among_its_pool(monkeypatch):
    # LLC's Simplified text of each of the 105 trials: its effect line parses to the trial's effects, and its name is its own
    import json

    import names
    table = yaml.safe_load((DATA / "trials.yaml").read_text(encoding="utf-8"))
    text = json.loads((DATA / "trial_text.json").read_text(encoding="utf-8"))["trials"]
    english = {t["id"]: r.parse_effects(text[t["id"]]["desc_en"]) for t in table["trials"].values()}  # the static data's own values differ for a few (Body Up II: 10%, not 12.5%)
    monkeypatch.setenv("MAALC_GAME_LANGUAGE", "zh_cn")
    for pool in {t["pool"] for t in table["trials"].values()}:
        trials = r.trials_of(table, pool)
        shown = names.trials_shown(trials)
        by_shown = {shown[n]: t for n, t in trials.items()}
        assert len(by_shown) == len(trials), pool
        for n, t in trials.items():
            assert shown[n] != n, n  # LLC's name, not the English fallback
            line = text[t["id"]]["desc_cn"]
            assert r.parse_effects(line) == english[t["id"]] != {}, (n, line)
            assert set(r.parse_effects(line)) == set(t["effects"]), (n, line)
            assert r.read_trial(shown[n], "", by_shown) == (shown[n], "name"), n


def test_a_chinese_name_with_another_numeral_is_not_the_trial(monkeypatch):
    monkeypatch.setenv("MAALC_GAME_LANGUAGE", "zh_cn")
    trials = {"攻击等级强化I": {"effects": {"offense": 1}}, "攻击等级强化II": {"effects": {"offense": 2}}}
    assert r.read_trial("攻击等级强化I", "", trials) == ("攻击等级强化I", "name")
    assert r.read_trial("攻击等级强化III", "", trials) == (None, None)
