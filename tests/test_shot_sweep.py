import json
import re
import struct
from pathlib import Path

import pytest

import shot_sweep

# maa-tools' failure details as it writes them (MaaFramework 5.14.3 through maa-tools 1.1.3, #942): an OCR hit, a
# TemplateMatch miss with two results under its threshold.
HIT = {"imagePathRaw": "02-main.png", "node": "EnkephalinBar", "hit": True,
       "detail": {"name": "EnkephalinBar", "algorithm": "OCR", "hit": True, "box": [363, 662, 52, 20],
                  "detail": {"all": [{"box": [363, 662, 52, 20], "score": 0.97, "text": "66/139"}],
                             "best": {"box": [363, 662, 52, 20], "score": 0.97, "text": "66/139"},
                             "filtered": [{"box": [363, 662, 52, 20], "score": 0.97, "text": "66/139"}]}}}
MISS = {"imagePathRaw": "01-title.png", "node": "NavTitle", "hit": False,
        "detail": {"name": "NavTitle", "algorithm": "TemplateMatch", "hit": False, "box": [0, 0, 0, 0],
                   "detail": {"all": [{"box": [27, 632, 124, 36], "score": 0.15},
                                      {"box": [30, 600, 124, 36], "score": 0.41}], "best": None, "filtered": []}}}


def png(path: Path, width=1280, height=720):
    """A file whose PNG signature and IHDR say width x height; nothing reads past them before maa-tools."""
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", width, height))


def test_a_result_becomes_one_row_with_its_box_only_on_a_hit_and_the_closest_result_on_a_miss():
    miss, hit = shot_sweep.rows([HIT, MISS])  # by image, then node
    assert (miss["image"], miss["node"], miss["hit"], miss["box"], miss["best"]) == ("01-title.png", "NavTitle", False,
                                                                                   None, None)
    assert miss["top"] == {"box": [30, 600, 124, 36], "score": 0.41}
    assert (hit["box"], hit["algorithm"], hit["best"]["text"]) == ([363, 662, 52, 20], "OCR", "66/139")


def test_an_or_keeps_each_sub_recognition_it_ran_with_its_name_and_closest_result():
    sub = {"algorithm": "TemplateMatch", "box": None, "name": "NavDrive",
           "detail": {"all": [{"box": [1, 2, 3, 4], "score": 0.23}], "best": None, "filtered": []}}
    lit = {"algorithm": "OCR", "box": [5, 6, 7, 8], "name": "MailboxTitle",
           "detail": {"all": [{"box": [5, 6, 7, 8], "score": 0.99, "text": "Mailbox"}],
                      "best": {"box": [5, 6, 7, 8], "score": 0.99, "text": "Mailbox"}}}
    row, = shot_sweep.rows([{"imagePathRaw": "03-mail.png", "node": "GoToMirrorEntry", "hit": False,
                             "detail": {"algorithm": "Or", "hit": False, "box": [0, 0, 0, 0], "detail": [sub, lit]}}])
    assert (row["algorithm"], row["box"], "top" in row) == ("Or", None, False)
    assert [(s["name"], s["hit"], s["box"], s["top"]["score"]) for s in row["subs"]] == [
        ("NavDrive", False, None, 0.23), ("MailboxTitle", True, [5, 6, 7, 8], 0.99)]


def test_a_node_maafw_does_not_know_comes_back_without_an_algorithm():
    row, = shot_sweep.rows([{"imagePathRaw": "a.png", "node": "Nope", "hit": False}])
    assert (row["algorithm"], row["hit"], row["top"]) == (None, False, None)


def test_a_custom_recognition_is_not_measured_without_the_agent():
    row, = shot_sweep.rows([{"imagePathRaw": "a.png", "node": "Stuck", "hit": False,
                             "detail": {"algorithm": "Custom", "hit": False, "box": None, "detail": None}}])
    assert (row["algorithm"], row["hit"]) == ("Custom", None)


def test_a_count_measures_a_result_that_has_no_score():
    assert shot_sweep.score({"count": 12}) == 12
    assert shot_sweep.score({"score": 0.5, "count": 3}) == 0.5


def test_the_sweep_runs_maa_tools_over_the_folder_with_the_sweeps_own_config(tmp_path, monkeypatch):
    png(tmp_path / "b.png")
    png(tmp_path / "a.png")
    (tmp_path / "notes.txt").write_text("")
    monkeypatch.setenv("SHARD", "1")
    seen = {}

    def run(cmd, cwd, env, **_):
        seen.update(cmd=[Path(cmd[0]).stem.lower(), *cmd[1:4]], cwd=cwd, shard=env.get("SHARD"),
                    text=Path(cmd[-1]).read_text(encoding="utf-8"))
        details = json.loads(re.search(r"errorDetailsPath: (\".*?\")", seen["text"])[1])
        Path(details).write_text(json.dumps([MISS, HIT]), encoding="utf-8")

    found = shot_sweep.sweep(tmp_path, ["NavTitle"], run=run)
    assert seen["cmd"] == ["pnpm", "exec", "maa-tools", "test"] and seen["cwd"] == shot_sweep.REPO
    assert seen["shard"] is None  # a shard would keep only part of the nodes
    assert '["a.png", "b.png"]' in seen["text"] and json.dumps(tmp_path.resolve().as_posix()) in seen["text"]
    assert (shot_sweep.REPO / "maatools.config.mts").as_uri() in seen["text"] and '["NavTitle"]' in seen["text"]
    assert [r["image"] for r in found] == ["01-title.png", "02-main.png"]


def test_a_shot_that_is_not_720p_stops_the_sweep_before_maa_tools(tmp_path):
    png(tmp_path / "a.png")
    png(tmp_path / "big.png", 2560, 1440)
    (tmp_path / "junk.png").write_bytes(b"not a png")
    with pytest.raises(SystemExit, match=r"not 1280x720: big.png \(2560, 1440\), junk.png None"):
        shot_sweep.sweep(tmp_path, run=lambda *a, **k: pytest.fail("maa-tools ran"))


def test_a_folder_without_shots_or_a_run_without_details_stops(tmp_path):
    with pytest.raises(SystemExit, match="no \\*.png"):
        shot_sweep.sweep(tmp_path)
    png(tmp_path / "a.png")
    with pytest.raises(SystemExit, match="no details"):
        shot_sweep.sweep(tmp_path, run=lambda *a, **k: None)


def test_the_runners_layers_load_in_their_order_through_an_interface_of_the_sweeps_own(tmp_path):
    png(tmp_path / "a.png")
    seen = {}

    def run(cmd, **_):
        text = Path(cmd[-1]).read_text(encoding="utf-8")
        seen["interface"] = json.loads(re.search(r"interfacePath: (\".*?\")", text)[1])
        seen["resource"] = re.search(r"resource: (\".*?\")", text)[1]
        seen["bundle"] = json.loads(Path(seen["interface"]).read_text(encoding="utf-8"))
        details = json.loads(re.search(r"errorDetailsPath: (\".*?\")", text)[1])
        Path(details).write_text(json.dumps([HIT]), encoding="utf-8")

    shot_sweep.sweep(tmp_path, layers=("base", "pc"), run=run)
    resource, = seen["bundle"]["resource"]
    assert json.dumps(resource["name"]) == seen["resource"]
    folder = Path(seen["interface"]).parent  # MaaFramework joins each bundle path onto it
    assert [(folder / path).resolve() for path in resource["path"]] == [
        (shot_sweep.REPO / "assets" / "resource" / name).resolve() for name in ("base", "pc")]
    assert seen["bundle"]["controller"][0]["name"] == "MuMu"


def test_the_sweep_without_layers_keeps_the_configs_own_interface_and_base_resource(tmp_path):
    png(tmp_path / "a.png")
    seen = {}

    def run(cmd, **_):
        seen["text"] = Path(cmd[-1]).read_text(encoding="utf-8")
        details = json.loads(re.search(r"errorDetailsPath: (\".*?\")", seen["text"])[1])
        Path(details).write_text(json.dumps([HIT]), encoding="utf-8")

    shot_sweep.sweep(tmp_path, run=run)
    assert "interfacePath" not in seen["text"] and "resource:" not in seen["text"]


def test_a_layer_that_is_no_bundle_of_assets_resource_stops_the_sweep_before_maa_tools(tmp_path):
    png(tmp_path / "a.png")
    with pytest.raises(SystemExit, match="no bundle assets/resource/pcc"):
        shot_sweep.sweep(tmp_path, layers=("base", "pcc"), run=lambda *a, **k: pytest.fail("maa-tools ran"))
