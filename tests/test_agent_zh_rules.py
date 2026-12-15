"""The Agent's pure reading rules in Simplified Chinese (#1014): the same rules as in English, on the texts of the zh client.

The Chinese strings are LLC's (agent/game_text.json); no capture of these pages exists yet, so each case is the text the
rule's page would read as, which the English tests' cases show for English.
"""

import pytest

import game_text
import rewards
import settlement


@pytest.fixture(autouse=True)
def chinese(monkeypatch):
    monkeypatch.setenv(game_text.LANGUAGE_ENV, "zh_cn")


@pytest.mark.parametrize("caption, rank", [("极低", 0), ("低", 1), ("一般", 2), ("高", 3), ("极高", 4), ("成功概率 极高", 4), ("无", None)])
def test_the_odds_of_a_check_read_by_their_chinese_level(caption, rank):
    assert rewards.odds_rank(caption) == rank


def test_the_best_odds_pick_the_checker(monkeypatch):
    assert rewards.pick_checker([("低", 100), ("极高", 300), ("高", 200)]) == 1


def test_a_reward_card_is_typed_by_its_chinese_words():
    assert rewards.card_type("星芒 300") == "Starlight"
    assert rewards.card_type("随机饰品") == "Random E.G.O Gift"
    assert rewards.card_type("经费 概率 饰品") == "Cost & Keyword Gift Chance"
    assert rewards.card_type("经费 300") == "Cost"
    assert rewards.card_type("无") is None


def test_the_exploration_result_reads_a_chinese_floor_and_its_progress():
    assert settlement.read_result("第5层 [困难] 6/6") == settlement.Result(5, "hard", 6, 6)
    assert settlement.read_result("第5层 7/7") == settlement.Result(5, None, 7, 7)
    assert settlement.read_result("没有结果") is None


def test_the_first_floor_tile_is_hard_when_it_reads_floor_one_and_hard():
    assert settlement.first_floor_hard("[困难] 第1层") is True
    assert settlement.first_floor_hard("[困难] 第11层") is False
    assert settlement.first_floor_hard("[普通] 第1层") is False
