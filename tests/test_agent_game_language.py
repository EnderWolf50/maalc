"""The Agent's screen text by game language on real stills and the real OCR (#1014, ADR 0018).

The same helpers read the English emulator stills and a Simplified Chinese PC still: the language is MAALC_GAME_LANGUAGE,
read at each call (agent/game_text.py), so one child process runs both. The English cases are the stills the emulator
tests already use; the zh case is tests/screens/pc-zh-mirror-entry.png, the mirror entry page of the PC client.
Run in a child process: pytest holds MaaFramework in AgentServer mode.
"""

import os

import pytest
from daily_child import probe_child, run_child, screen

WHOLE = [0, 0, 1280, 720]
KEYS = ("run.starlight", "difficulty.hard", "floor.word", "switch.on", "switch.off")

# (language, still): which keys the page shows.
CASES = {
    ("en", "EntryParallelOn.png"): {"run.starlight": True, "difficulty.hard": True, "floor.word": True, "switch.on": True,
                                    "switch.off": False},
    ("zh_cn", "pc-zh-mirror-entry.png"): {"run.starlight": True, "difficulty.hard": True, "floor.word": True,
                                          "switch.on": True, "switch.off": False},
    # The Chinese page read as an English run: the words are not there (the Latin ON and INFINITY are).
    ("en", "pc-zh-mirror-entry.png"): {"run.starlight": False, "difficulty.hard": False, "floor.word": False,
                                       "switch.on": True, "switch.off": False},
}


def child():
    def body(context, actions, out):
        import ocrtext

        for (language, png), _ in CASES.items():
            os.environ["MAALC_GAME_LANGUAGE"] = language
            shown = actions.text(context, screen(png), WHOLE)
            out[f"{language} {png}"] = {key: ocrtext.has_key(shown, key) for key in KEYS}
        os.environ["MAALC_GAME_LANGUAGE"] = "zh_cn"
        shown = actions.text(context, screen("pc-zh-mirror-entry.png"), WHOLE)
        out["floor"] = ocrtext.floor_number(shown)

    probe_child(body)


@pytest.fixture(scope="module")
def read():
    return run_child(__file__)


@pytest.mark.parametrize("language, png", list(CASES))
def test_the_stills_show_the_texts_of_their_language(read, language, png):
    assert read[f"{language} {png}"] == CASES[(language, png)]


def test_the_floor_number_reads_the_chinese_floor_word_after_the_number(read):
    assert read["floor"] == 1


if __name__ == "__main__":
    child()
