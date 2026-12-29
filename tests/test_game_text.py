"""The Agent's game text (#1014, ADR 0018): `text(key)` is the string the screen shows for a key, in the language of this run.

The language is the runner's MAALC_GAME_LANGUAGE (runner/layers.py): `en` or `zh_cn`; a bot no runner started has none and
is English. The data is agent/game_text.json, written by tools/pc_zh_text.py.
"""

import json

import pytest

import game_text


def test_a_bot_started_by_no_runner_reads_english(monkeypatch):
    monkeypatch.delenv(game_text.LANGUAGE_ENV, raising=False)
    assert game_text.language() == "en"
    assert game_text.text("MainUIText:mailbox") == "Mailbox"


def test_the_runner_s_language_picks_the_chinese_of_the_same_key(monkeypatch):
    monkeypatch.setenv(game_text.LANGUAGE_ENV, "zh_cn")
    assert game_text.language() == "zh_cn"
    assert game_text.text("MainUIText:mailbox") == "邮箱"


def test_the_language_is_read_from_the_environment_of_each_call(monkeypatch):
    # one run has one value (the runner sets it before the bot starts); a test changes it between calls
    monkeypatch.setenv(game_text.LANGUAGE_ENV, "zh_cn")
    chinese = game_text.text("MainUIText:mailbox")
    monkeypatch.setenv(game_text.LANGUAGE_ENV, "en")
    assert game_text.text("MainUIText:mailbox") != chinese


def test_a_language_the_runner_never_sends_is_an_error_not_english(monkeypatch):
    monkeypatch.setenv(game_text.LANGUAGE_ENV, "ja")
    with pytest.raises(ValueError, match="ja"):
        game_text.language()


def test_a_key_the_data_lacks_is_named_in_the_error():
    with pytest.raises(KeyError, match="no.such.key"):
        game_text.text("no.such.key")


def test_every_key_holds_both_languages():
    keys = json.loads(game_text.DATA.read_text(encoding="utf-8"))["keys"]
    assert keys and [k for k, v in keys.items() if not {"en", "zh_cn"} <= set(v) <= {"en", "zh_cn", "re"} or not v["en"] or not v["zh_cn"]] == []


def test_a_regex_key_is_flagged_in_the_data_and_read_only_as_a_regex(monkeypatch):
    import re

    keys = json.loads(game_text.DATA.read_text(encoding="utf-8"))["keys"]
    assert {k for k, v in keys.items() if v.get("re")} >= {"hint.check", "hint.battle", "shop.sell_ask", "shop.spend_cost", "shop.spend_starlight"}
    monkeypatch.setenv(game_text.LANGUAGE_ENV, "en")
    assert game_text.regex("hint.check") == r"\bcheck\b"
    with pytest.raises(ValueError, match="regex"):
        game_text.text("hint.check")  # a literal lookup of a regex would search for the pattern's own characters
    with pytest.raises(ValueError, match="not a regex"):
        game_text.regex("floor.word")
    monkeypatch.setenv(game_text.LANGUAGE_ENV, "zh_cn")
    assert re.search(game_text.regex("shop.spend_cost"), "消耗 30 经费")


def test_fill_puts_the_game_s_numbers_in_the_text(monkeypatch):
    monkeypatch.setenv(game_text.LANGUAGE_ENV, "en")
    assert game_text.fill("shop.skill_n", 2) == "Skill 2"


def test_a_pattern_is_the_keys_words_with_a_gap_and_a_number_in_each_language(monkeypatch):
    import re

    monkeypatch.setenv(game_text.LANGUAGE_ENV, "en")
    english = re.compile(game_text.pattern("floor.number"))
    assert english.search("floor 12")[1] == "12" and english.search("floor12")[1] == "12" and not english.search("floor 123")
    monkeypatch.setenv(game_text.LANGUAGE_ENV, "zh_cn")
    chinese = re.compile(game_text.pattern("floor.number"))
    assert chinese.search("第5层")[1] == "5" and chinese.search("5 层")[1] == "5" and not chinese.search("floor 5")
    assert game_text.pattern("floor.number", number=r"(?<!\d)1(?!\d)") != game_text.pattern("floor.number")
