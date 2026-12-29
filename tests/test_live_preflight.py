"""tools/live/preflight.py: the screen verdicts on the pipeline's own fixtures, the recording and run-plan checks on fake files."""
import json
from pathlib import Path

import pytest

from test_pipeline import config_cases, load_nodes

from live import preflight as pf


REPO = Path(__file__).resolve().parent.parent


def test_every_screen_node_is_a_pipeline_node():
    assert set(pf.SCREENS) <= set(load_nodes())


@pytest.mark.parametrize("image, verdict", [
    ("MainWindow.png", "ok"),
    ("MainWindowLater.png", "ok"),
    ("TitleDownload.png", "accept"),
    ("UserAgreement.png", "accept"),
    ("UpdateDialog.synthetic.png", "accept"),
    ("ResumeDialog.png", "stop"),
    ("EntryPaused.png", "stop"),
    ("TitleClientOutdated.png", "stop"),
    ("Drive.png", "stop"),
    ("TeamSelect.png", "stop"),
])
def test_the_verdict_on_a_live_capture_follows_the_nodes_the_config_expects_to_hit(image, verdict):
    hits = config_cases()[image]
    probe_order = [n for n in pf.SCREENS if n in hits]  # the probe tries SCREENS in order; the first hit names the screen
    assert pf.classify(pf.first_hit(probe_order))[0] == verdict


def test_a_screen_no_known_node_reads_is_a_stop_with_a_reason():
    verdict, reason = pf.classify(None)
    assert verdict == "stop" and "screenshot" in reason


def test_the_probe_tries_dialogs_before_the_main_screen_and_switches_every_action_off():
    o = pf.probe_override()
    assert o[pf.PROBE]["next"] == list(pf.SCREENS) and list(pf.SCREENS).index("UpdateDialog") < list(pf.SCREENS).index("HomeReached")
    assert all(o[n]["action"] == "DoNothing" and o[n]["next"] == [] for n in pf.SCREENS)


def test_screen_exits_nonzero_only_on_stop(tmp_path):
    said = []
    assert pf.screen(tmp_path, 1, None, say=said.append, see=lambda *a: "HomeReached") == 0
    assert pf.screen(tmp_path, 1, None, say=said.append, see=lambda *a: "UpdateDialog") == 0 and said[-1].startswith("accept")
    assert pf.screen(tmp_path, 1, None, say=said.append, see=lambda *a: "ResumeDialog") == 1 and said[-1].startswith("stop")


def screenrec_state(out, mkv, **kv):
    # screenrec's rec_<profile>.state.json names the .mkv it records into and its ffmpeg; `ended` once ffmpeg exits
    (out / "rec_p.state.json").write_text(json.dumps({"mkv": str(mkv), "ffmpeg_pid": 901, **kv}), encoding="utf-8")


@pytest.fixture(autouse=True)
def ffmpeg_901_runs(monkeypatch):
    monkeypatch.setattr(pf, "ffmpeg_running", lambda pid: pid == 901)


@pytest.fixture(autouse=True)
def no_user_run(monkeypatch):
    real = pf.user_run
    monkeypatch.setattr(pf, "user_run", lambda install, processes=None, **kw: real(install, processes or (lambda: []), **kw))


def test_a_recording_with_no_new_frames_is_a_note_not_a_failure(tmp_path):
    # a game frozen on one screen draws nothing, like a sleeping display: the recording stays on (2026-11-05)
    said = []
    assert pf.recording_check(tmp_path, 1, say=said.append, sleep=lambda s: None) == 1 and "no recording in progress" in said[-1]
    rec = tmp_path / "rec_p_20261105_153350.mkv"
    screenrec_state(tmp_path, rec)
    # no frame yet: ffmpeg has not written the .mkv
    assert pf.recording_check(tmp_path, 1, say=said.append, sleep=lambda s: None, clock=lambda f: "15:34:10") == 0
    assert said[-1].startswith("note:") and "has no frame yet" in said[-1] and "15:34:10" in said[-1]
    rec.write_bytes(b"x" * 10)
    assert pf.recording_check(tmp_path, 1, say=said.append, sleep=lambda s: rec.write_bytes(b"x" * 99)) == 0 and "grew" in said[-1]
    assert pf.recording_check(tmp_path, 1, say=said.append, sleep=lambda s: None) == 0
    assert said[-1].startswith("note:") and "did not grow" in said[-1] and "Keep recording" in said[-1]
    screenrec_state(tmp_path, rec, ended=True)
    assert pf.recording_check(tmp_path, 1, say=said.append, sleep=lambda s: None) == 1


def test_a_dead_recorder_is_no_recording_in_progress(tmp_path):
    # a killed runner leaves its state without `ended`; a dead ffmpeg is a broken recording, not a frozen game
    said = []
    rec = tmp_path / "rec_p_20261105_153350.mkv"
    rec.write_bytes(b"x" * 10)
    screenrec_state(tmp_path, rec, ffmpeg_pid=902)
    assert pf.recording_check(tmp_path, 1, say=said.append, sleep=lambda s: None, running=lambda pid: False) == 1
    assert "no recording in progress" in said[-1]


def test_an_older_recording_in_the_folder_is_not_the_one_checked(tmp_path):
    said = []
    (tmp_path / "rec_p_20261029_100000.mp4").write_bytes(b"x" * 500)
    screenrec_state(tmp_path, tmp_path / "rec_p_20261105_153350.mkv")
    assert pf.recording_check(tmp_path, 1, say=said.append, sleep=lambda s: None) == 0
    assert "rec_p_20261105_153350.mkv has no frame yet" in said[-1], said


class Clock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


def plan(tmp_path, text, within=60, resumed=False):
    log, said, clock = tmp_path / "run.log", [], Clock()
    log.write_text(text, encoding="utf-8")
    return pf.plan_line(log, within, say=said.append, clock=clock.now, sleep=clock.sleep, resumed=resumed), said, clock


def test_the_run_plan_line_passes(tmp_path):
    code, said, _ = plan(tmp_path, "10:00:01.000 [maalc] new run: normal, team 'A' (TEAMS #1), weekly bonuses left 3, time limit 20 min a floor\n")
    assert code == 0 and said[-1].startswith("ok:")


def test_a_leftover_run_without_a_plan_stops_at_once(tmp_path):
    code, said, clock = plan(tmp_path, "10:00:01.000 [maalc] no run plan in memory: assuming team 'A', difficulty unknown, no guard turns\n")
    assert code == 1 and clock.t == 0 and "leftover run" in said[-1]


OLD_RUN = ("10:00:00.000 [run] child pid 1\n"
           "10:00:02.000 [maalc] new run: normal, team 'A' (TEAMS #1), weekly bonuses left 3, time limit 20 min a floor\n")
PLAN = "[maalc] new run: hard, team 'A' (TEAMS #1), weekly bonuses left 3, time limit 20 min a floor\n"


def test_a_plan_line_of_an_earlier_bot_run_in_the_same_log_is_not_this_runs(tmp_path):
    code, said, clock = plan(tmp_path, OLD_RUN + "11:00:00.000 [run] child pid 2\n11:00:01.000 [maalc] stuck: something\n")
    assert code == 1 and clock.t >= 60 and "no line matching" in said[-1]
    code, said, _ = plan(tmp_path, OLD_RUN + "11:00:00.000 [run] child pid 2\n11:00:01.000 [maalc] no run plan in memory: x\n")
    assert code == 1 and "no run plan" in said[-1]


def test_an_earlier_runs_no_plan_line_does_not_stop_a_planned_run(tmp_path):
    old = "10:00:00.000 [run] child pid 1\n10:00:02.000 [maalc] no run plan in memory: x\n"
    assert plan(tmp_path, old + "11:00:00.000 [run] child pid 2\n11:00:01.000 " + PLAN)[0] == 0


def test_only_the_plan_line_counts_not_the_other_new_run_lines(tmp_path):
    code, _, clock = plan(tmp_path, "10:00:01.000 [maalc] new run: the Modules were not read on the way here\n10:00:02.000 [maalc] new run: Modules 12 >= 5\n")
    assert code == 1 and clock.t >= 60


RESUMED = "11:00:01.000 [maalc] no run plan in memory: team 'A' from the team queue, difficulty hard, no guard turns\n"


def test_a_bot_that_picks_a_run_up_again_passes_with_resumed(tmp_path):
    # tools/live/give_way.py: the second leg has no plan in memory, and its team comes from the team queue (#853)
    code, said, _ = plan(tmp_path, OLD_RUN + "11:00:00.000 [run] child pid 2\n" + RESUMED, resumed=True)
    assert code == 0 and said[-1].startswith("ok:")


def test_a_resumed_bot_that_plans_a_new_run_or_only_assumes_its_team_stops(tmp_path):
    for line in ("11:00:01.000 " + PLAN,
                 RESUMED.replace("from the team queue", "assumed: the team queue does not tell the run's team")):
        code, said, clock = plan(tmp_path, OLD_RUN + "11:00:00.000 [run] child pid 2\n" + line, resumed=True)
        assert code == 1 and clock.t == 0 and "did not pick the run up" in said[-1]


def test_the_resumed_line_is_the_bots_own():
    source = (REPO / "agent/actions.py").read_text(encoding="utf-8")
    assert "no run plan in memory: team {team['name']!r} {how}, " in source and 'how = "from the team queue" if known else "assumed: ' in source


def test_screen_makes_the_folder_of_its_shot(tmp_path):
    shot = tmp_path / "new-topic" / "00-start.png"
    seen = []
    pf.screen(tmp_path, 1, shot, say=lambda *_: None, see=lambda root, port, s: seen.append(s.parent.is_dir()) or "HomeReached")
    assert seen == [True]


def test_no_plan_line_in_time_stops_after_the_wait(tmp_path):
    code, said, clock = plan(tmp_path, "10:00:01.000 [maalc] stuck: something\n", within=60)
    assert code == 1 and clock.t >= 60 and "no line matching" in said[-1]


# the PC window (#949)
def test_on_the_pc_window_a_game_update_is_a_stop_for_steam_and_the_rest_reads_as_on_the_emulator():
    # the PC resource layer stops the run at the update notice (#944, D11): Steam updates the client, not the bot
    assert pf.classify("UpdateDialog", "pc")[0] == "stop" and "Steam" in pf.classify("UpdateDialog", "pc")[1]
    verdict, reason = pf.classify("ClientOutdated", "pc")
    assert verdict == "stop" and "Steam" in reason and "Play Store" not in reason
    assert [pf.classify(n, "pc") for n in ("DownloadDialog", "UserAgreement", "ResumeDialog", "HomeReached", None)] == [
        pf.classify(n) for n in ("DownloadDialog", "UserAgreement", "ResumeDialog", "HomeReached", None)]


def test_a_pc_screen_check_without_the_emulator_lane_looks_at_no_window(monkeypatch, capsys):
    from live import queue

    monkeypatch.delenv(queue.TICKET_ENV, raising=False)
    monkeypatch.setattr(pf, "look", lambda *a, **kw: pytest.fail("a window was looked at"))
    assert pf.main(["screen", "--device", "pc"]) == 1
    assert "emulator lane" in capsys.readouterr().out


def test_a_pc_screen_check_reads_the_pc_window_with_the_pc_layer_and_names_the_screen_for_it(tmp_path, monkeypatch, capsys):
    from test_live_pc_shots import hold_lane

    hold_lane(tmp_path, monkeypatch)
    seen = []
    monkeypatch.setattr(pf, "look", lambda root, port, shot, kind="emulator": seen.append(kind) or "UpdateDialog")
    assert pf.main(["screen", "--device", "pc", "--install", str(tmp_path)]) == 1
    assert seen == ["pc"] and "Steam" in capsys.readouterr().out


def test_a_pc_screen_check_names_the_screen_with_the_chinese_layer_when_told_the_client_is_chinese(tmp_path, monkeypatch, capsys):
    # the client with the LLC localization shows the main screen in Chinese: only the pc_zh_cn layer reads it (#1015, ADR 0018)
    from test_live_pc_shots import hold_lane

    hold_lane(tmp_path, monkeypatch)
    seen = []
    monkeypatch.setattr(pf, "look", lambda root, port, shot, kind="emulator", pc_language="en":
                        seen.append((kind, pc_language)) or "HomeReached")
    assert pf.main(["screen", "--device", "pc", "--pc-language", "zh_cn", "--install", str(tmp_path)]) == 0
    assert seen == [("pc", "zh_cn")] and "main screen" in capsys.readouterr().out


def test_the_emulators_screen_check_has_no_pc_language(tmp_path, capsys):
    with pytest.raises(SystemExit):
        pf.main(["screen", "--pc-language", "zh_cn", "--install", str(tmp_path)])
    assert "give --device pc" in capsys.readouterr().err  # not argparse's unknown-option error


# a run the user started from the settings window (#1024): the runner of the main install, outside the emulator queue
def runner_log(install, name="run-20261229-004147.log", *lines):
    folder = install / "logs" / "runner"
    folder.mkdir(parents=True, exist_ok=True)
    log = folder / name
    log.write_text("".join(f"00:41:{i:02}.000 [run] {line}\n" for i, line in enumerate(lines)), encoding="utf-8")
    return log


def runner(install, pid, born):
    """A process as the lister gives it: its pid, creation time and the command line the window starts it with."""
    return pid, born, ["python.exe", str(install / "runner" / "__main__.py")]


started_at = pf.created


START = "start MirrorDungeon pid 20292 agent 13736 install X"


def test_a_live_settings_window_run_of_the_main_install_stops_the_screen_check(tmp_path):
    log = runner_log(tmp_path, "run-20261229-004147.log", "connected", START, "node Victory True")
    reason = pf.user_run(tmp_path, lambda: [runner(tmp_path, 20292, started_at(log) - 2)])
    assert reason and "settings window" in reason and "2026-12-29 00:41:47" in reason and "20292" in reason


def test_a_run_still_connecting_has_no_start_line_yet_and_still_stops(tmp_path):
    log = runner_log(tmp_path, "run-20261229-004147.log", "no device at 127.0.0.1:16384: starting MuMu instance 0")
    assert pf.user_run(tmp_path, lambda: [runner(tmp_path, 20292, started_at(log) - 2)])


def test_a_log_without_an_ending_whose_runner_is_gone_is_a_dead_run(tmp_path):
    runner_log(tmp_path, "run-20261216-030000.log", "connected", START)  # an unexpected shutdown left no `end`
    assert pf.user_run(tmp_path, lambda: []) is None


def test_a_reused_pid_is_not_the_run(tmp_path):
    log = runner_log(tmp_path, "run-20261216-030000.log", "connected", START)
    other = (20292, started_at(log) - 2, ["notepad.exe"])  # Windows gave the dead runner's pid to another program
    assert pf.user_run(tmp_path, lambda: [other]) is None


def test_the_venv_launcher_beside_the_logged_interpreter_does_not_stand_in_for_it(tmp_path):
    # the window starts the venv's python.exe, a launcher whose child is the interpreter that logs its own pid
    log = runner_log(tmp_path, "run-20261216-030000.log", "connected", START)
    assert pf.user_run(tmp_path, lambda: [runner(tmp_path, 555, started_at(log) - 3)]) is None


def test_an_ended_run_and_an_open_window_without_a_run_are_no_stop(tmp_path):
    runner_log(tmp_path, "run-20261229-004147.log", "connected", START, "end stopped")
    assert pf.user_run(tmp_path, lambda: []) is None
    assert pf.user_run(tmp_path / "fresh", lambda: []) is None  # no run log at all


def test_a_runner_that_opens_its_log_within_the_wait_is_a_run_and_a_device_scan_is_none(tmp_path, monkeypatch):
    born = {"run-20261229-004147.log": 100, "run-20261229-050000.log": 300}  # when each log was created
    monkeypatch.setattr(pf, "created", lambda log: born[log.name])
    runner_log(tmp_path, "run-20261229-004147.log", "connected", START, "end succeeded")
    fresh = lambda: [runner(tmp_path, 7, 200)]  # a runner started after the newest log: no log of its own yet
    slept = []
    assert pf.user_run(tmp_path, fresh, sleep=slept.append) is None and slept == [pf.LOG_WAIT]  # a device scan
    opens = lambda _: runner_log(tmp_path, "run-20261229-050000.log", "no device at 127.0.0.1:16384")
    assert "run-20261229-050000.log" in pf.user_run(tmp_path, fresh, sleep=opens)  # a start opens its log meanwhile


def test_a_runner_of_another_install_does_not_count(tmp_path):
    main, test = tmp_path / "install", tmp_path / "test-install"
    runner_log(test, "run-20261229-004147.log", "connected", START)
    assert pf.user_run(main, lambda: [runner(test, 20292, 0)]) is None


def test_the_screen_check_looks_at_the_main_install_whatever_install_it_is_given(tmp_path, monkeypatch, capsys):
    checked = []
    monkeypatch.setattr(pf, "user_run", lambda install, processes=None: checked.append(install) or "the settings window runs")
    monkeypatch.setattr(pf, "look", lambda *a, **kw: pytest.fail("the game was looked at"))
    assert pf.main(["screen", "--install", str(tmp_path)]) == 1
    assert pf.main(["screen", "--device", "pc", "--install", str(tmp_path)]) == 1
    assert checked == [pf.main_checkout() / "install"] * 2
    assert capsys.readouterr().out.splitlines()[-1] == "stop: the settings window runs"
