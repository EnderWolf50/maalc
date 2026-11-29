"""Which MaaFramework DLLs the task process loaded, and whether MaaFramework.dll came from the wheel (#497, #183).

    uv run --group probe python tools/live/maafw_loaded.py PID...

Give the PID of what runs the tasks: the settings window (`maalc-gui.exe`, which starts the runner, ADR 0015), the
runner (`bot.py run` starts one too). For it and the processes under it, a line per loaded DLL whose name starts with
Maa: size and path. The agent, a child of the runner, shows MaaAgentServer.dll and no MaaFramework.dll: recognition
runs in the runner. A MaaFramework.dll line ends with `wheel` when its bytes match the installed maafw wheel's
DLL, or `other` when they differ.

Exit 0 when at least one MaaFramework.dll is loaded, every one matches the wheel and every process could be read;
1 otherwise.
"""

import argparse
import hashlib
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:  # run as a script, tools/install.py is not importable until tools/ is on the path
    sys.path.insert(0, str(TOOLS))

from install import wheel_bin  # noqa: E402


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main(argv=None) -> int:
    import psutil

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pids", type=int, nargs="+")
    args = ap.parse_args(argv)
    wheel_hash = sha256((wheel_bin / "MaaFramework.dll").read_bytes())
    frameworks, unread = [], 0
    for pid in args.pids:
        try:
            root = psutil.Process(pid)
            procs = [root, *root.children(recursive=True)]
        except psutil.Error as e:
            print(f"{pid}: {e!r}")
            unread += 1
            continue
        for proc in procs:
            try:
                paths = {Path(m.path) for m in proc.memory_maps(grouped=True)}
                name = proc.name()
            except psutil.Error as e:
                print(f"{proc.pid}: {e!r}")
                unread += 1
                continue
            dlls = sorted(p for p in paths if p.name.lower().startswith("maa") and p.suffix.lower() == ".dll")
            if dlls:
                print(f"{proc.pid} {name}")
            for dll in dlls:
                tag = ""
                if dll.name.lower() == "maaframework.dll":
                    frameworks.append("wheel" if sha256(dll.read_bytes()) == wheel_hash else "other")
                    tag = f"  {frameworks[-1]}"
                print(f"  {dll.stat().st_size:>10,}  {dll}{tag}")
    if not frameworks:
        print("no MaaFramework.dll loaded")
    return 0 if frameworks and not unread and all(f == "wheel" for f in frameworks) else 1


if __name__ == "__main__":
    sys.exit(main())
