"""A new Android client without the emulator (#1021): the APKs from an XAPK mirror, the bundles from the game's CDN.

tools/game_data.py `pull --cdn` and `status --cdn` use it. Where each piece comes from:
- The APKs: APKPure's XAPK of the newest client (XAPK, its file name carries the version). The mirror serves byte
  ranges, so `XapkReader` reads one APK, or one file in it, without the whole 1.5 GB.
- The Addressables remote load path: `assets/aa/settings.json` of the asset pack `UnityDataAssetPack.apk`, the
  `m_InternalId` of `catalog_S1.hash`: a folder `a<build date>_<id>` on downloadaos.limbuscompanycdn.org per client.
  (The Steam client's `download.limbuscompanycdn.org` answers 403 to every request but the game's.)
- The bundles: `catalog_S1.bin` beside it, read by `catalog_bundles`; each bundle the catalog names sits at
  `<remote load path>/<file name>`. The Android CDN answers 403 to Python's own User-Agent, so every request sends
  Unity's.
- Localize (en, jp, kr) is in none of these: the game downloads it from its server after it starts. `pull --cdn` copies
  it from a client that has started once, `--localize <its Localize folder>` (the Steam client's
  `LimbusCompany_Data/Assets/Resources_moved/Localize` holds the same JSON files as the emulator's).
"""

import io
import re
import shutil
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import unquote

XAPK = "https://d.apkpure.net/b/XAPK/com.ProjectMoon.LimbusCompany?version=latest"
AGENT = "UnityPlayer/6000.3.12f1 (UnityWebRequest/1.0, libcurl/8.10.1-DEV)"
BASE_APK, ASSET_PACK = "com.ProjectMoon.LimbusCompany.apk", "UnityDataAssetPack.apk"  # in the XAPK
# XAPK member -> its name under raw/apk/ (the names `adb shell pm path` gives). The ABI split (native code only; the XAPK
# carries armeabi_v7a, the emulator arm64_v8a) is left out: no tool reads it.
APKS = {BASE_APK: "base.apk", ASSET_PACK: "split_UnityDataAssetPack.apk"}
SETTINGS = "assets/aa/settings.json"
METADATA = "assets/bin/Data/Managed/Metadata/global-metadata.dat"
CATALOG_BIN = "catalog_S1.bin"
CATALOG = (CATALOG_BIN, "catalog_S1.hash")  # the remote catalog and its hash, beside the bundles
# One bundle in catalog_S1.bin: its file name `<name>_<content hash>.bundle`, then (within 256 bytes; the internal id's
# parts may come between) the content hash's 16 bytes, then the name of its Unity cache folder as length-prefixed parts,
# last part first, that `_` joins: `a1d6...465_monoscripts` is written `monoscripts` then `a1d6...465`, and most are one
# 32-hex part. UnityCache/Shared/<cache folder>/<content hash>/__data is where the device keeps it. (1.119.0's catalog
# names every cache folder of the device's but one, gone from the client.)
BUNDLE = re.compile(rb"([a-z0-9_]+_([0-9a-f]{32})\.bundle)")
PART = re.compile(rb"[a-z0-9_]+")


def cache_folder(catalog: bytes, start: int, content_hash: str) -> str | None:
    """The cache folder of the bundle whose file name ends at `start`, or None when its record is laid out otherwise."""
    at = catalog.find(bytes.fromhex(content_hash), start, start + 256)
    if at < 0:
        return None
    off, parts = at + 16, []
    while off + 4 <= len(catalog):
        n = int.from_bytes(catalog[off : off + 4], "little")
        part = catalog[off + 4 : off + 4 + n]
        if not 0 < n <= 64 or len(part) != n or not PART.fullmatch(part):
            break
        parts.append(part.decode())
        off += 4 + n
    return "_".join(reversed(parts)) or None


def catalog_bundles(catalog: bytes) -> dict[str, tuple[str, str]]:
    """The bundles a binary Addressables catalog names: file name -> (cache folder, content hash)."""
    out = {}
    for m in BUNDLE.finditer(catalog):
        if folder := cache_folder(catalog, m.end(), m.group(2).decode()):
            out[m.group(1).decode()] = (folder, m.group(2).decode())
    return out


def cdn_changes(catalog: dict[str, tuple[str, str]], local: dict[str, str]) -> tuple[dict[str, tuple[str, str]], list[str]]:
    """What a pull downloads and what it drops: the catalog's bundles whose cache folder `local` lacks or holds in another
    version (file name -> (cache folder, content hash)), and the cache folders the catalog no longer names."""
    named = {folder for folder, _ in catalog.values()}
    changed = {f: (folder, ver) for f, (folder, ver) in catalog.items() if local.get(folder) != ver}
    return changed, sorted(set(local) - named)


def remote_path(settings: dict) -> str:
    """The Addressables remote load path in settings.json: the folder of the remote catalog's hash, with a slash."""
    for location in settings["m_CatalogLocations"]:
        url = location["m_InternalId"]
        if url.startswith("http") and url.endswith("/catalog_S1.hash"):
            return url.removesuffix("catalog_S1.hash")
    raise SystemExit("settings.json names no remote catalog: the client changed how it finds its content")


def xapk_version(file_name: str) -> str:
    """`Limbus+Company_1.121.1_APKPure.xapk` -> 1.121.1."""
    m = re.search(r"_(\d+\.\d+\.\d+)_APKPure\.xapk", unquote(file_name))
    if not m:
        raise SystemExit(f"no client version in the XAPK's file name {file_name!r}")
    return m.group(1)


# ---- the network


def request(url: str, **headers) -> urllib.request.Request:
    return urllib.request.Request(url, headers={"User-Agent": AGENT, **headers})


def download(url: str, dest: Path) -> None:
    """url -> dest, streamed; a body shorter than its Content-Length raises (a closed connection ends the read without an
    error, and fetch would take the short file for whole)."""
    with urllib.request.urlopen(request(url), timeout=60) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
        want, got = r.headers.get("Content-Length"), f.tell()
    if want is not None and got != int(want):
        raise OSError(f"{url}: {got} of {want} bytes")


def ranged(r, url: str):
    """Stop unless the server answered a Range request with a range (206): one that ignores Range sends the whole file."""
    if r.status != 206:
        raise SystemExit(f"{url} answered a Range request with {r.status}: the mirror no longer serves ranges")


class _Ranges(io.RawIOBase):
    """A remote file, or a stretch of one, read by HTTP byte ranges."""

    def __init__(self, url: str, start: int, size: int):
        self.url, self.start, self.size, self.pos = url, start, size, 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        self.pos = offset if whence == 0 else self.pos + offset if whence == 1 else self.size + offset
        return self.pos

    def readinto(self, b):
        n = min(len(b), self.size - self.pos)
        if n <= 0:
            return 0
        a = self.start + self.pos
        with urllib.request.urlopen(request(self.url, Range=f"bytes={a}-{a + n - 1}"), timeout=60) as r:
            ranged(r, self.url)
            data = r.read()
        if len(data) != n:  # a short body is a closed connection, not the end of the file
            raise OSError(f"{self.url}: {len(data)} of {n} bytes at {a}")
        b[:n] = data
        self.pos += len(data)
        return len(data)


def _reader(url: str, start: int, size: int):
    return io.BufferedReader(_Ranges(url, start, size), 1 << 20)


class XapkReader:
    """The newest XAPK on the mirror: its version, and its APKs (stored, not compressed) read by byte ranges."""

    def __init__(self, page: str = XAPK):
        with urllib.request.urlopen(request(page, Range="bytes=0-0"), timeout=60) as r:
            ranged(r, page)
            self.url = r.url
            self.size = int(r.headers["Content-Range"].rsplit("/", 1)[1])
            self.version = xapk_version(r.headers.get("Content-Disposition") or r.url)
        self.zip = zipfile.ZipFile(_reader(self.url, 0, self.size))

    def apk_span(self, member: str) -> tuple[int, int]:
        """Where the stored APK `member` starts in the XAPK, and its size."""
        info = self.zip.getinfo(member)
        if info.compress_type != zipfile.ZIP_STORED:
            raise SystemExit(f"{member} is compressed in the XAPK: read it whole")
        head = _reader(self.url, info.header_offset, 30).read(30)
        name_len, extra_len = int.from_bytes(head[26:28], "little"), int.from_bytes(head[28:30], "little")
        return info.header_offset + 30 + name_len + extra_len, info.file_size

    def save_apk(self, member: str, dest: Path) -> None:
        start, size = self.apk_span(member)
        with _reader(self.url, start, size) as src, open(dest, "wb") as f:
            shutil.copyfileobj(src, f, 8 << 20)
        if dest.stat().st_size != size:
            raise OSError(f"{member}: {dest.stat().st_size} of {size} bytes")
