"""The resource bundles a run loads (#944, ADR 0017, ADR 0018): resource/base, and after it on a PC run the PC resource layer,
resource/pc, and on a PC run in Simplified Chinese the PC zh-CN layer, resource/pc_zh_cn (#1012). MaaFramework merges a
later bundle's node over the earlier one's of the same name, field by field.

The bot reloads base after a hot update (agent/resource_update.py) and has to load the layers again with it; runner/ does
not import agent/, so the runner hands it the names of the bundles it loaded in its environment, under LAYERS_ENV, and the
language of the game it runs against under LANGUAGE_ENV; the bot takes that one value for the whole run."""
from __future__ import annotations

from pathlib import Path

# by the start's device.kind (runner/protocol.py KINDS) and the game's language (device.pc_language, PC_LANGUAGES)
LAYERS = {("emulator", "en"): ("base",), ("pc", "en"): ("base", "pc"), ("pc", "zh_cn"): ("base", "pc", "pc_zh_cn")}
LAYERS_ENV = "MAALC_RESOURCE_LAYERS"  # agent/resource_update.py's LAYERS_ENV: the names, comma-separated
LANGUAGE_ENV = "MAALC_GAME_LANGUAGE"  # the game language of the run, `en` or `zh_cn`


def game_language(kind: str, pc_language: str | None = None) -> str:
    """The language of the game a run on `kind` plays: the emulator's client is English, the PC's is what the start says."""
    return (pc_language or "en") if kind == "pc" else "en"


def bundles(root: Path, kind: str, pc_language: str | None = None) -> list[Path]:
    """The bundles to load for a run on `kind` with the PC client in `pc_language` (English when None), in their order."""
    return [Path(root) / "resource" / name for name in LAYERS[kind, game_language(kind, pc_language)]]


def agent_env(bundles: list[Path], language: str = "en") -> dict[str, str]:
    """What the bot's environment gets for a run that loaded `bundles` against a game in `language`, over whatever the
    runner's own environment holds."""
    return {LAYERS_ENV: ",".join(b.name for b in bundles), LANGUAGE_ENV: language}
