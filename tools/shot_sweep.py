"""Every node the screen sweep runs, over any folder of 1280x720 shots, with MaaFramework's own result for each (#942).

    uv run python tools/shot_sweep.py DIR --out FILE.json [--nodes A B ...] [--layers base pc]

The sweep is `maa-tools test` over `maatools.config.mts`: each image there runs every node the config names and must hit
exactly the ones listed for it. This tool runs the same CLI with the same config (MaaFramework version, controller,
resource, node list) over DIR's `*.png`, so a table built from it comes from the production recognition, not a copy of
it (CODING_STANDARDS.md "Claims"). maa-tools writes a result's detail only when the result fails its case; each image here
expects every node inside a box no result fits in, so every result, hit or miss, fails and comes back with its detail.

The node list is the config's first case group (every image runs it); the node marks of its map group read only the map
and are left out. `--nodes` runs the nodes it names instead, any node of the pipeline. maa-tools runs no agent, so a Custom
recognition is not measured: its `hit` is null. MaaFramework does not scale a still image the way it scales a screenshot,
so a shot that is not 1280x720 stops the tool.
`--layers base pc` loads the bundles of a PC run in the runner's order (runner/layers.py) through an interface of the
sweep's own, as the PC client's stills need (#1011); without it the config's `base` resource is the one measured.

FILE.json is one object a result, sorted by image then node: `image`, `node`, `hit`, `box` (the hit's, null on a miss),
`algorithm`, `best` (the best result's raw fields, null when there is none) and `top` (the best of all results, hit or not,
by score or count: what a miss came closest to, null when MaaFramework kept no result). An And or Or has `subs` instead of
`best` and `top`: the same fields for each sub-recognition MaaFramework ran, with its `name`. Thresholds are the
pipeline's, not in FILE.json.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
NEVER = [-10, -10, 0, 0]  # no box lies inside it (maa-tools checkRect): every result fails its case
SIZE = (1280, 720)
LAYERS_RESOURCE = "layers"  # the resource name layers_interface gives its bundles

CONFIG = """\
import base from {base}

const [screens] = base.test.cases
const named = {nodes}
const nodes = named.length ? named : [...new Set(screens.cases.flatMap((c) => c.hits))]

export default {{
  ...base,{interface}
  maaLogDir: {logs},
  test: {{
    ...base.test,
    errorDetailsPath: {details},
    cases: [{{
      configs: {{ ...screens.configs, name: 'shot sweep', imageRoot: {root}{resource} }},
      cases: {images}.map((image) => ({{ image, hits: nodes.map((node) => ({{ node, box: {never} }})) }})),
    }}],
  }},
}}
"""


def config_text(root: Path, images: list[str], details: Path, logs: Path, nodes: Sequence[str],
                interface: Path | None = None) -> str:
    """The maa-tools config that runs the sweep's nodes (or `nodes` of them) over `images` in `root`; with `interface`
    (see `layers_interface`), over the resource that file names instead of the config's `base`."""
    js = lambda v: json.dumps(v if not isinstance(v, Path) else v.as_posix())  # noqa: E731
    return CONFIG.format(base=js((REPO / "maatools.config.mts").as_uri()), nodes=js(list(nodes)), logs=js(logs),
                         details=js(details), root=js(root), images=js(images), never=js(NEVER),
                         interface=f"\n  interfacePath: {js(interface)}," if interface else "",
                         resource=f", resource: {js(LAYERS_RESOURCE)}" if interface else "")


def layers_interface(layers: Sequence[str], dest: Path) -> Path:
    """Writes a Project Interface into `dest` that names one resource whose bundles are `layers` of `assets/resource`,
    in this order (the runner's, runner/layers.py: a later bundle's node merges over an earlier one's), beside the MuMu
    controller of the real one; returns its path. MaaFramework joins a bundle path onto the interface's folder, so the
    paths are relative to it and `dest` has to be on the repo's drive."""
    out = dest / "interface.json"
    out.write_text(json.dumps({
        "interface_version": 2, "name": "maalc",
        "controller": [{"name": "MuMu", "type": "Adb", "adb": {}}],
        "resource": [{"name": LAYERS_RESOURCE, "path": [Path(os.path.relpath(REPO / "assets" / "resource" / name, dest)).as_posix()
                                                         for name in layers]}]}), encoding="utf-8")
    return out


def png_size(path: Path) -> tuple[int, int] | None:
    """A PNG's width and height from its IHDR chunk; None for a file that is not a PNG."""
    head = path.read_bytes()[:24]
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", head[16:24])


def score(result: dict) -> float:
    """A raw recognition result's measure: its score (TemplateMatch, OCR) or its count (ColorMatch, FeatureMatch)."""
    return result.get("score", result.get("count", 0))


def summary(detail: dict, hit: bool | None) -> dict:
    """One recognition's detail (a node's, or a sub-recognition's of an And or Or) cut to what a table reads."""
    raw = detail.get("detail")
    out = {"algorithm": detail.get("algorithm"), "hit": hit, "box": detail.get("box") if hit else None}
    if isinstance(raw, list):  # And, Or: one detail a sub-recognition, as far as MaaFramework ran them
        return out | {"subs": [{"name": s.get("name"), **summary(s, s.get("box") is not None)} for s in raw]}
    raw = raw or {}
    return out | {"best": raw.get("best"), "top": max(raw.get("all") or [], key=score, default=None)}


def rows(details: list[dict]) -> list[dict]:
    """maa-tools' failure details as one row a result; a node MaaFramework does not know has algorithm null."""
    out = []
    for d in details:
        detail = d.get("detail") or {}
        measured = detail.get("algorithm") != "Custom"  # no agent: MaaFramework ran nothing
        out.append({"image": d["imagePathRaw"], "node": d["node"], **summary(detail, d["hit"] if measured else None)})
    return sorted(out, key=lambda r: (r["image"], r["node"]))


def sweep(root: Path, nodes: Sequence[str] = (), layers: Sequence[str] = (), run=subprocess.run) -> list[dict]:
    """The sweep's nodes run over every `*.png` in `root`, one row a result (see the module doc); `layers` names the
    `assets/resource` bundles to load, in order (`base pc` is a PC run's), none for the config's own `base`."""
    shots = sorted(root.glob("*.png"))
    if not shots:
        raise SystemExit(f"no *.png in {root}")
    if wrong := [f"{p.name} {png_size(p)}" for p in shots if png_size(p) != SIZE]:
        raise SystemExit(f"not {SIZE[0]}x{SIZE[1]}: {', '.join(wrong)}")
    if absent := [n for n in layers if not (REPO / "assets" / "resource" / n).is_dir()]:
        raise SystemExit(f"no bundle assets/resource/{absent[0]}")
    with tempfile.TemporaryDirectory(prefix="shot-sweep-") as tmp, contextlib.ExitStack() as stack:
        tmp = Path(tmp)
        details = tmp / "details.json"
        config = tmp / "maatools.config.mts"
        if layers:
            (REPO / "debug").mkdir(exist_ok=True)  # gitignored, on the repo's drive (layers_interface)
            interface_dir = stack.enter_context(tempfile.TemporaryDirectory(prefix="layers-", dir=REPO / "debug"))
            interface = layers_interface(layers, Path(interface_dir))
        else:
            interface = None
        config.write_text(config_text(root.resolve(), [p.name for p in shots], details, tmp / "debug", nodes, interface),
                          encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k not in ("SHARD", "SHARDS")}
        run([shutil.which("pnpm") or "pnpm", "exec", "maa-tools", "test", str(config)], cwd=REPO, env=env, check=False)
        if not details.is_file():
            raise SystemExit("maa-tools wrote no details: see its output above")
        return rows(json.loads(details.read_text(encoding="utf-8")))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("dir", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--nodes", nargs="*", default=[])
    ap.add_argument("--layers", nargs="*", default=[], help="resource bundles in load order, e.g. base pc (the PC runner's)")
    args = ap.parse_args(argv)
    found = sweep(args.dir, args.nodes, args.layers)
    args.out.write_text(json.dumps(found, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(found)} results, {sum(bool(r['hit']) for r in found)} hits -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
