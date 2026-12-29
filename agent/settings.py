"""Read <root>/config/settings.json and check it (docs/spec/04-settings.md section 2).

An older version is migrated in memory only, one older than OLDEST_VERSION refused. The one write the agent makes is the team
queue (team_queue.py).
"""

import copy
import json
import os
import tempfile
from collections import Counter
from functools import cache
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA = json.loads((Path(__file__).parent / "settings.schema.json").read_text(encoding="utf-8"))
CURRENT_VERSION = SCHEMA["properties"]["version"]["const"]
# v0.1.0's, the first release: the versions before it were the developers' own files, and their migrations went (#653)
OLDEST_VERSION = 20


def _queue_in_list_order(data):
    """21 -> 22 (#803): team_queue, the order of teams so far. A teams list broken by hand gives what ids it has: the schema
    check names what is wrong."""
    teams = data.get("teams")
    ids = [t["id"] for t in teams if isinstance(t, dict) and "id" in t] if isinstance(teams, list) else []
    return {**data, "team_queue": ids}


def defaults():
    """The sections version 23 added (#813) as a new file has them, from the schema's defaults: run, luxcavation (Thread's
    count 3, the day's bonuses), charge_enkephalin, emulator; tasks every task once, all ticked, in the user's order
    (#874); schedules none."""
    props, lux = SCHEMA["properties"], SCHEMA["$defs"]["luxcavation"]["properties"]

    def of(properties):
        return {k: p["default"] for k, p in properties.items()}

    return {
        "run": of(props["run"]["properties"]),
        "luxcavation": {"exp": of(lux), "thread": {**of(lux), "count": 3}},
        "charge_enkephalin": of(props["charge_enkephalin"]["properties"]),
        "tasks": copy.deepcopy(props["tasks"]["default"]),
        "emulator": of(props["emulator"]["properties"]),
        "schedules": [],
    }


def _with_missing(default, have):
    """have with every key of default it lacks, a dict inside a dict filled the same way; anything else is have's own,
    so the schema check names what a hand edit broke."""
    if not (isinstance(default, dict) and isinstance(have, dict)):
        return have
    return {**{k: _with_missing(v, have[k]) if k in have else v for k, v in default.items()},
            **{k: v for k, v in have.items() if k not in default}}


def _sections_back(data):
    """22 -> 23 (#813): the options are the settings file's again (the runner reads no client). Each section of defaults()
    the file lacks comes in at its defaults, and each key a section lacks; a version-20 file still has its own run,
    luxcavation and charge_enkephalin (20 -> 21 kept them), which only get keep_dismissed_screens when they lack it."""
    return {**data, **{k: _with_missing(v, data[k]) if k in data else v for k, v in defaults().items()}}


def _queue_as_put_in(data):
    """23 -> 24 (#954): the queue is the teams the user put in it, so the disabled teams leave it, the rest in their order,
    and no team has the switch. run.start_team goes and moves nothing: the agent migrates in memory at every read, so a
    moved team would be first each time. What a hand edit broke stays, for the schema check to name it."""
    data = dict(data)
    teams, queue, run = data.get("teams"), data.get("team_queue"), data.get("run")
    if isinstance(teams, list):
        off = [t["id"] for t in teams if isinstance(t, dict) and t.get("enabled") is False and "id" in t]
        data["teams"] = [{k: v for k, v in t.items() if k != "enabled"} if isinstance(t, dict) else t for t in teams]
        if isinstance(queue, list):
            data["team_queue"] = [i for i in queue if i not in off]
    if isinstance(run, dict):
        data["run"] = {k: v for k, v in run.items() if k != "start_team"}
    return data


def device_defaults():
    """The device section version 25 added (#939) at the schema's defaults: the emulator."""
    return {k: p["default"] for k, p in SCHEMA["properties"]["device"]["properties"].items()}


def _device_in(data):
    """24 -> 25 (#939): the device section at its defaults, the emulator; a hand-made one gets each key it lacks, and the
    emulator section stays as it was. What a hand edit broke stays, for the schema check to name it."""
    return {**data, "device": _with_missing(device_defaults(), data["device"]) if "device" in data else device_defaults()}


def _pc_language_in(data):
    """25 -> 26 (#1012): device.pc_language, English; the kind and the window size stay. A device section broken by hand
    stays, for the schema check to name it."""
    device = data.get("device")
    if not isinstance(device, dict):
        return data
    return {**data, "device": _with_missing({"pc_language": device_defaults()["pc_language"]}, device)}


# MIGRATIONS[n] turns a version-n dict into a version-(n + 1) dict, one for each n from OLDEST_VERSION up; keep in step with
# gui/src/model.ts. 20 -> 21 is the identity now: version 21 dropped run, luxcavation and charge_enkephalin while the
# client held their values (#782), and 22 -> 23 brings them back, so a version-20 file keeps its own (#813).
MIGRATIONS = {20: dict, 21: _queue_in_list_order, 22: _sections_back, 23: _queue_as_put_in, 24: _device_in, 25: _pc_language_in}
# NOTES[n]: the line a task's start logs (TaskStart) while the file on disk is at version n or older, until the GUI writes
# it back: what its migration changed about what the task reads. 24 and 25 have none: no task reads the device, and the PC game language (#1012) is English until set.
NOTES = {
    22: "settings older than version 23: the task options are read from its run, luxcavation and "
        "charge_enkephalin again (#813), each value it lacks at its default; values set in MXU or MFAAvalonia are not read; "
        f"open the settings GUI once: it writes the file as version {CURRENT_VERSION}",
    23: "settings older than version 24: the disabled teams are left out of the team queue, and run.start_team is not read "
        f"(#954); open the settings GUI once: it writes the file as version {CURRENT_VERSION}",
}


ROOT = Path(__file__).resolve().parent.parent  # resource/ sits under it in a release, under assets/ in the repo
GIFT_KEYWORDS = SCHEMA["$defs"]["gift_list"]["properties"]["order"]["items"]["enum"]  # the Gift Search page's tabs


def data_dir():
    return next(p for p in (ROOT / "resource", ROOT / "assets" / "resource") if p.is_dir()) / "base" / "data"


@cache
def _recipes():
    return json.loads((data_dir() / "gift_recipes.json").read_text(encoding="utf-8"))


@cache
def gift_tables():
    """data/gift_search.json's gifts (the Gift Search page's, page order) and data/gift_recipes.json's gifts and materials."""
    recipes = _recipes()
    return json.loads((data_dir() / "gift_search.json").read_text(encoding="utf-8"))["gifts"], recipes["gifts"], recipes["materials"]


def pack_gifts():
    """data/gift_recipes.json's `pack_gifts`: theme pack id (a string) -> the ids of the gifts only that pack's pool holds (#417)."""
    return _recipes()["pack_gifts"]


def extra_gifts():
    """data/gift_recipes.json's `extra_gifts`: the game's other gift ids 9000-9999, neither on the Gift Search page nor in a
    recipe (#332); a shop sells some of them (shop_gifts)."""
    return _recipes()["extra_gifts"]


def shop_pool():
    """data/gift_recipes.json's `shop` (#626): `sells`, the ids a shop may sell, and `not_on_normal`, those no NORMAL floor's
    shop shows (the file's note says where they come from)."""
    return _recipes()["shop"]


@cache
def shop_gifts():
    """The gifts a shop may sell, so a list may want and the shop buy them (#626): gift_search.json's in page order, then
    the materials' and extra_gifts' of gift_recipes.json in data order."""
    sells = set(shop_pool()["sells"])
    search, _, materials = gift_tables()
    return [g for g in search + materials + extra_gifts() if g["id"] in sells]


def vestiges():
    """data/gift_recipes.json's `vestiges`: the five gifts that are only fusion or sale material, tier I-V (ids 9991-9995, #161)."""
    return _recipes()["vestiges"]


@cache
def vestige_ids():
    return frozenset(v["id"] for v in vestiges())


def default_gorder():
    """Spec 04 section 13: every keyword's gifts a shop may sell (shop_gifts), the highest tier first, within a tier in
    shop_gifts' order."""
    by_tier = sorted(shop_gifts(), key=lambda g: -g["tier"])  # stable: shop_gifts' order within a tier
    return {k: [g["id"] for g in by_tier if g["keyword"] == k] for k in GIFT_KEYWORDS}


def keyword_gifts():
    """Every gift a list names by its keyword (spec 04 section 13): the Gift Search page's, the fusion gifts, the recipe
    materials and the other gifts (extra_gifts: a shop, a keyword fusion or an event gives one, and the shop tells it apart,
    #332); not the vestiges."""
    search, fusions, materials = gift_tables()
    return search + fusions + materials + extra_gifts()


def known_gift_ids():
    return {g["id"] for g in keyword_gifts()} | vestige_ids()


def clean_gift_list(gift_list):
    """(the list as the shop logic (agent/gifts.py) and the GUI use it, number of ids dropped from want and keep), spec 04 section 13: ids no data
    file has are dropped; a gorder keyword lacks gifts: they go last in data-file order, ids that keyword does not have are
    dropped (a missing keyword gets the default order). Else it stays: want may hold a gift that cannot be bought."""
    known = known_gift_ids()
    dropped = 0

    def known_only(ids):
        nonlocal dropped
        dropped += sum(i not in known for i in ids)
        return [i for i in ids if i in known]

    gorder = {}
    for kw, default in default_gorder().items():
        given = [i for i in gift_list["gorder"].get(kw, []) if i in default]
        gorder[kw] = list(dict.fromkeys(given)) + [i for i in default if i not in given]
    return {**gift_list, "want": known_only(gift_list["want"]), "keep": known_only(gift_list["keep"]), "gorder": gorder}, dropped


NO_TEAM = "No team in the team queue: set up a team in the settings GUI and add it to the team queue first."


class SettingsError(Exception):
    WHAT = "settings"  # what the errors are of, for the first line

    def __init__(self, errors):
        self.errors = errors
        super().__init__(f"Invalid {self.WHAT}:\n" + "\n".join(f"- {e}" for e in errors))


def settings_path(root):
    return Path(root) / "config" / "settings.json"


def write_settings(root, data, expected):
    """Write data in the GUI's format (gui/src/App.tsx toText) when the file still reads `expected`, the text the caller
    read; False, and nothing written, when another writer changed it since. Via a temp file in the same folder and
    os.replace, so a crash never leaves half a file."""
    path = settings_path(root)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
            f.flush()
            os.fsync(f.fileno())
        if path.read_text(encoding="utf-8") != expected:
            os.unlink(tmp)
            return False
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise
    return True


def load_settings(root, need_team=False, notes=None):
    """Return the checked settings dict, or raise SettingsError listing every problem.

    need_team: MirrorDungeon's own check, a team in the team queue (#364); the dailies run without one.
    notes: a list that gets the NOTES line of each version the file was migrated from, also when it then fails a check.
    """
    path = settings_path(root)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SettingsError([f"{path} not found. {NO_TEAM}"]) from None
    except (OSError, ValueError) as e:
        raise SettingsError([f"{path} is not readable JSON: {e}"]) from None

    data = migrate(data, notes)
    errors = [
        f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message}"
        for e in sorted(Draft202012Validator(SCHEMA).iter_errors(data), key=lambda e: list(map(str, e.absolute_path)))
    ]
    if not errors:  # ids a new season dropped are ignored, as the GUI drops them on load
        data["gift_lists"] = [clean_gift_list(gift_list)[0] for gift_list in data["gift_lists"]]
    # Cross-checks assume the structure is valid.
    errors = errors or cross_check(data)
    if need_team and not errors and not data["team_queue"]:
        errors.append(NO_TEAM)
    if errors:
        raise SettingsError(errors)
    return data


def migrate(data, notes=None):
    """data at CURRENT_VERSION; notes (a list) gets the NOTES line of each version it went through."""
    version = data.get("version") if isinstance(data, dict) else None
    if not isinstance(version, int) or isinstance(version, bool):
        raise SettingsError([f"version must be an integer, got {version!r}"])
    if version > CURRENT_VERSION:
        raise SettingsError([f"settings version {version} is newer than this agent supports ({CURRENT_VERSION}); update maalc"])
    while version < CURRENT_VERSION:
        if version not in MIGRATIONS:  # the GUI says the same (gui/src/model.ts parseSettings)
            raise SettingsError([f"settings version {version} is too old: maalc reads version {OLDEST_VERSION} and later; "
                                 "start a new settings file in the settings GUI"])
        data = MIGRATIONS[version](data)
        if notes is not None and version in NOTES:
            notes.append(NOTES[version])
        version += 1
        data["version"] = version
    return data


def cross_check(data):
    """The checks spec 04 section 2 says the schema cannot express, but the ones that cross a task's options with the
    teams (the target floor's, a Luxcavation task's team): the task's start checks those (task_options, #777), so a team
    deleted stops only the task that names it."""
    errors = []

    def dupes(path, values, what):
        errors.extend(f"{path}: {what} {v!r} appears {n} times" for v, n in Counter(values).items() if n > 1)

    plan_ids = {}
    for key in ("deployment_order_plans", "starlight_plans", "theme_pack_plans", "gift_lists"):
        plan_ids[key] = {p["id"] for p in data[key]}
        dupes(key, [p["id"] for p in data[key]], "id")
        dupes(key, [p["name"] for p in data[key]], "name")
    teams = data["teams"]
    dupes("teams", [t["id"] for t in teams], "id")
    # the team queue (#803, #954): ids of teams in any order, a team as often as the user put it in, or not at all
    queue, ids = data["team_queue"], {t["id"] for t in teams}
    errors.extend(f"team_queue: id {i!r} names no team" for i in dict.fromkeys(queue) if i not in ids)

    in_queue = [t for t in teams if t["id"] in queue]  # each once, in the list's order
    for slot, n in Counter(t["game_team"] for t in in_queue).items():
        if n > 1:
            names = ", ".join(repr(t["name"]) for t in in_queue if t["game_team"] == slot)
            errors.append(f"teams: teams in the queue {names} all use TEAMS #{slot}")

    for i, t in enumerate(teams):
        refs = [
            ("deployment_order", t["deployment_order"].get("plan"), "deployment_order_plans"),
            ("starlight", t["starlight"].get("plan"), "starlight_plans"),
            ("theme_pack_plan", None if t["theme_pack_plan"] == "default" else t["theme_pack_plan"], "theme_pack_plans"),
            ("gift_list", None if t["gift_list"] == "default" else t["gift_list"], "gift_lists"),
        ]
        for field, ref, key in refs:
            if ref is not None and ref not in plan_ids[key]:
                errors.append(f"teams/{i}/{field}: team {t['name']!r} uses missing plan {ref!r} (not in {key})")

    for i, t in enumerate(teams):
        sinners = t["skill_replacement"]["sinners"]
        dupes(f"teams/{i}/skill_replacement/sinners", [s["sinner"] for s in sinners], "sinner")
        for j, s in enumerate(sinners):
            # the deck starts at the game's 3/2/1 and every swap moves a card up, so S1 above 3 or S3 below 1 is never reached
            path, who, target = f"teams/{i}/skill_replacement/sinners/{j}/target", f"team {t['name']!r} sinner {s['sinner']!r}", s["target"]
            if sum(target.values()) != 6:
                errors.append(f"{path}: {who} targets {sum(target.values())} skills, not 6")
            if target["s1"] > 3:
                errors.append(f"{path}/s1: {who} targets {target['s1']} of skill 1, but swaps only lower it from the game's 3")
            if target["s3"] < 1:
                errors.append(f"{path}/s3: {who} targets {target['s3']} of skill 3, but swaps only raise it from the game's 1")

    for i, gift_list in enumerate(data["gift_lists"]):
        errors.extend(
            f"gift_lists/{i}: list {gift_list['name']!r} has gift {gid} in both want and keep"
            for gid in gift_list["want"] if gid in gift_list["keep"]
        )

    dupes("event_overrides", [o["question"] for o in data["event_overrides"]], "question")
    dupes("trial_risk_overrides", [o["trial"] for o in data["trial_risk_overrides"]], "trial")
    dupes("schedules", [s["id"] for s in data["schedules"]], "id")
    return errors
