"""Assemble a runnable <root> in install/: interface.json, resource/, agent/, runner/ (the runner that
tools/live/bot.py run and the settings window start: `python runner/__main__.py`),
maafw/ (the MaaFramework DLLs the runner and the agent load, taken from the installed maafw wheel), and
the settings GUI maalc-gui.exe when it has been built, which runs the tasks (ADR 0015).

interface.json's child_exec, which a tool that starts the agent from it reads (MaaDebugger), is pinned to the
Python running this script (run it with `uv run`), because Windows resolves a bare `python` to the Microsoft Store
alias. Run tools/fetch_ocr.py first.

`--release` (Windows x64 only, used by .github/workflows/release.yml) makes
install/ self-contained instead: python.org's embeddable Python in python/ with
the locked runtime deps but without the maafw wheel's DLLs (agent/main.py points
it at maafw/), and child_exec `./python/python.exe`, relative to the interface.json folder.
"""

import argparse
import filecmp
import hashlib
import io
import shutil
import subprocess
import sys
import zipfile
from contextlib import contextmanager
from pathlib import Path
from time import sleep
from urllib.error import HTTPError
from urllib.request import urlopen

import maa

import build_resource_package

PYTHON = ("https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip",
          "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3")
# GitHub's release downloads answered 504, some after about 2 minutes, five times on 2026-11-08 (#571).
DOWNLOAD_TIMEOUT = 60
DOWNLOAD_WAITS = (10, 20, 40)

repo = Path(__file__).resolve().parent.parent
install = repo / "install"
wheel_bin = Path(maa.__file__).parent / "bin"


def retryable(error: OSError) -> bool:
    """A 5xx or a timeout may pass on the next try; a 4xx comes back the same."""
    if isinstance(error, HTTPError):
        return error.code >= 500
    return isinstance(error, TimeoutError) or isinstance(getattr(error, "reason", None), TimeoutError)


def fetch_zip(url: str, sha256: str) -> zipfile.ZipFile:
    tries = len(DOWNLOAD_WAITS) + 1
    for n, wait in enumerate((*DOWNLOAD_WAITS, None), start=1):
        try:
            with urlopen(url, timeout=DOWNLOAD_TIMEOUT) as response:
                data = response.read()
            break
        except OSError as error:
            if wait is None or not retryable(error):
                raise
            print(f"{url}: {error} on try {n} of {tries}; trying again in {wait} s", flush=True)
            sleep(wait)
    if hashlib.sha256(data).hexdigest() != sha256:
        sys.exit(f"SHA-256 mismatch: {url}")
    return zipfile.ZipFile(io.BytesIO(data))


@contextmanager
def exit_if_held(path: Path):
    """A file another process holds cannot be written or deleted: the bot and what runs its tasks load maafw/'s DLLs,
    the settings window runs maalc-gui.exe. Stop with one line that names it, not a traceback (#757). Windows says so as
    WinError 32 (shutil.copy2, unlink) or as errno 13 (open, unlink of a loaded DLL): PermissionError both."""
    try:
        yield
    except PermissionError as error:
        sys.exit(f"cannot change {path} ({error.strerror}): the settings window or the bot may hold it;"
                 " close it and run install.py again")


def copy_file(src: Path, dst: Path) -> None:
    """copy2, unless dst holds src's bytes already (size, then bytes: copy2 keeps the source's mtime). A rebuild
    that changes none of the DLLs a running bot holds then goes through (#757)."""
    with exit_if_held(dst):
        if not (dst.is_file() and filecmp.cmp(src, dst, shallow=False)):
            shutil.copy2(src, dst)


def write_file(dst: Path, data: bytes) -> None:
    """copy_file for bytes in memory."""
    with exit_if_held(dst):
        if not (dst.is_file() and dst.stat().st_size == len(data) and dst.read_bytes() == data):
            dst.write_bytes(data)


def mirror(src: Path, dst: Path) -> None:
    """Make dst hold what src holds."""
    dst.mkdir(parents=True, exist_ok=True)
    for path in sorted(src.rglob("*")):  # a folder before what it holds
        name = path.relative_to(src)
        if "__pycache__" in name.parts:
            continue
        if path.is_dir():
            (dst / name).mkdir(exist_ok=True)
        else:
            copy_file(path, dst / name)
    for path in sorted(dst.rglob("*"), reverse=True):  # a folder after what it holds, so it is empty by then
        name = path.relative_to(dst)
        if (src / name).exists():
            continue
        with exit_if_held(path):
            if path.is_dir():
                path.rmdir()
            else:
                path.unlink()


def mirror_repo(repo: Path, root: Path, child_exec: str) -> None:
    """Copy agent/, runner/ (#812) and what assets/ holds (interface.json, resource/, locales/) into root. A file the
    repo deleted leaves those folders too; the rest of root (config/, state/, logs/, maafw/) is left alone.
    interface.json gets child_exec in place of the bare python."""
    root.mkdir(parents=True, exist_ok=True)
    for src in (*(repo / "assets").iterdir(), repo / "agent", repo / "runner"):
        if src.is_dir():
            mirror(src, root / src.name)
        elif src.name == "interface.json":
            pinned = f'"child_exec": "{child_exec}"'.encode()
            write_file(root / src.name, src.read_bytes().replace(b'"child_exec": "python"', pinned))
        else:
            copy_file(src, root / src.name)


def write_resource_manifest(root: Path, release: bool) -> None:
    """root/resource/base/manifest.json (ADR 0012, #766), after mirror_repo, which drops it. A release lists the
    published sources; a dev install lists none, so the agent never replaces a branch's files with the published ones."""
    sources = build_resource_package.rp.SOURCES if release else []
    manifest = build_resource_package.write_manifest(root / "resource" / "base", build_resource_package.today(), sources)
    print(f"Resource package {manifest['version']}: {len(manifest['files'])} files, {len(sources)} sources")


def bundle_python() -> None:
    python = install / "python"
    fetch_zip(*PYTHON).extractall(python)
    # The ._pth replaces sys.path and leaves out the script folder, so list
    # site-packages and agent/ (main.py imports its sibling modules).
    with (python / "python312._pth").open("a", encoding="utf-8") as pth:
        pth.write("Lib\\site-packages\n..\\agent\n")
    requirements = install / "requirements.txt"
    subprocess.run(["uv", "export", "--frozen", "--no-dev", "--no-emit-project",
                    "--output-file", str(requirements)], cwd=repo, check=True)
    site_packages = python / "Lib" / "site-packages"
    subprocess.run(["uv", "pip", "install", "--target", str(site_packages),
                    "--python-version", "3.12", "--python-platform", "x86_64-pc-windows-msvc",
                    "--requirements", str(requirements)], check=True)
    requirements.unlink()
    wheel_dlls = site_packages / "maa" / "bin"
    if wheel_dlls.exists():  # a rerun finds maafw installed already, its bin/ gone
        shutil.rmtree(wheel_dlls)


def parse_args(argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--release", action="store_true", help="self-contained install/ (Windows x64 only)")
    return ap.parse_args(argv)


if __name__ == "__main__":
    release = parse_args().release  # before anything changes: --help and a typo leave install/ alone
    mirror_repo(repo, install, "./python/python.exe" if release else Path(sys.executable).as_posix())
    write_resource_manifest(install, release)
    mirror(wheel_bin, install / "maafw")
    for name in ("LICENSE", "NOTICE.md"):
        copy_file(repo / name, install / name)
    # The settings GUI finds <root> from its own folder, so it sits next to agent/.
    # Build it first with `pnpm tauri build --no-bundle` in gui/.
    gui = repo / "gui" / "src-tauri" / "target" / "release" / "maalc-gui.exe"
    if gui.exists():
        copy_file(gui, install / gui.name)
    if release:
        bundle_python()
    print(f"Installed to {install}")
