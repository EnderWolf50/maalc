"""tools/live/maafw_loaded.py names the MaaFramework.dll a process has loaded by its bytes (#497)."""

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from install import wheel_bin

from live import maafw_loaded

pytestmark = [pytest.mark.skipif(sys.platform != "win32", reason="loads a Windows DLL"),
              pytest.mark.skipif(importlib.util.find_spec("psutil") is None, reason="psutil is the probe group's")]

LOAD = ("import ctypes, os, sys, time; os.add_dll_directory(sys.argv[1]); "
        "ctypes.WinDLL(os.path.join(sys.argv[1], 'MaaFramework.dll')); print('loaded', flush=True); time.sleep(60)")


def run_on_child_loading(folder: Path, capsys) -> tuple[int, str]:
    child = subprocess.Popen([sys.executable, "-c", LOAD, str(folder)], stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == "loaded"
        code = maafw_loaded.main([str(child.pid)])
    finally:
        child.kill()
        child.wait()
    return code, capsys.readouterr().out


def test_the_wheels_dll_is_named_and_passes(capsys):
    code, out = run_on_child_loading(wheel_bin, capsys)
    assert f"{wheel_bin / 'MaaFramework.dll'}  wheel" in out
    assert code == 0


def test_a_dll_that_differs_from_the_wheel_is_named_and_fails(tmp_path, capsys):
    folder = tmp_path / "maafw"
    shutil.copytree(wheel_bin, folder)
    with (folder / "MaaFramework.dll").open("ab") as dll:
        dll.write(b"trailing bytes that keep the DLL loadable but change its hash")
    code, out = run_on_child_loading(folder, capsys)
    assert f"{folder / 'MaaFramework.dll'}  other" in out
    assert code == 1


def test_a_process_that_is_gone_fails():
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()
    pid = child.pid
    del child  # its handle closed, the pid names no process
    assert maafw_loaded.main([str(pid)]) == 1
