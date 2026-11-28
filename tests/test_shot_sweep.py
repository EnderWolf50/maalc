import json
import re

import pytest

import shot_sweep

# maa-tools' failure details as it writes them (MaaFramework 5.14.3 through maa-tools 1.1.3, #942): an OCR hit, a
# TemplateMatch miss with one result under its threshold.
HIT = {"imagePathRaw": "02-main.png", "node": "EnkephalinBar", "hit": True,
       "detail": {"name": "EnkephalinBar", "algorithm": "OCR", "hit": True, "box": [363, 662, 52, 20],
                  "detail": {"all": [{"box": [363, 662, 52, 20], "score": 0.97, "text": "66/139"}],
                             "best": {"box": [363, 662, 52, 20], "score": 0.97, "text": "66/139"},
                             "filtered": [{"box": [363, 662, 52, 20], "score": 0.97, "text": "66/139"}]}}}
MISS = {"imagePathRaw": "01-title.png", "node": "NavTitle", "hit": False,
        "detail": {"name": "NavTitle", "algorithm": "TemplateMatch", "hit": False, "box": [0, 0, 0, 0],
                   "detail": {"all": [{"box": [27, 632, 124, 36], "score": 0.15},
                                      {"box": [30, 600, 124, 36], "score": 0.41}], "best": None, "filtered": []}}}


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


def test_a_count_measures_a_result_that_has_no_score():
    assert shot_sweep.score({"count": 12}) == 12
    assert shot_sweep.score({"score": 0.5, "count": 3}) == 0.5


def test_no_box_fits_the_expected_one_so_every_result_fails_and_keeps_its_detail():
    # maa-tools checkRect: a hit passes only when its box lies inside the expected one.
    x, y, w, h = shot_sweep.NEVER
    assert x + w < 0 and y + h < 0


def test_the_sweep_runs_maa_tools_over_the_folder_with_the_sweeps_own_config(tmp_path, monkeypatch):
    (tmp_path / "b.png").write_bytes(b"")
    (tmp_path / "a.png").write_bytes(b"")
    (tmp_path / "notes.txt").write_text("")
    monkeypatch.setenv("SHARD", "1")
    seen = {}

    def run(cmd, cwd, env, **_):
        config = cmd[-1]
        seen.update(cmd=cmd[:4], cwd=cwd, shard=env.get("SHARD"), text=open(config, encoding="utf-8").read())
        details = re.search(r"errorDetailsPath: (\".*?\")", seen["text"])[1]
        open(json.loads(details), "w", encoding="utf-8").write(json.dumps([MISS, HIT]))

    found = shot_sweep.sweep(tmp_path, ["NavTitle"], run=run)
    assert seen["cmd"] == ["pnpm", "exec", "maa-tools", "test"] and seen["cwd"] == shot_sweep.REPO
    assert seen["shard"] is None  # a shard would keep only part of the nodes
    assert '["a.png", "b.png"]' in seen["text"] and json.dumps(tmp_path.resolve().as_posix()) in seen["text"]
    assert (shot_sweep.REPO / "maatools.config.mts").as_uri() in seen["text"] and '["NavTitle"]' in seen["text"]
    assert [r["image"] for r in found] == ["01-title.png", "02-main.png"]


def test_a_folder_without_shots_or_a_run_without_details_stops(tmp_path):
    with pytest.raises(SystemExit, match="no \\*.png"):
        shot_sweep.sweep(tmp_path)
    (tmp_path / "a.png").write_bytes(b"")
    with pytest.raises(SystemExit, match="no details"):
        shot_sweep.sweep(tmp_path, run=lambda *a, **k: None)
