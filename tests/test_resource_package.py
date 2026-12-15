"""The versions the program knows and the manifest helpers the agent and the tools share (#766, ADR 0012)."""

import hashlib
import json

import pytest

import resource_package as rp


def test_the_program_knows_format_5_and_template_10():
    # format 5 (#1017): the Simplified original of the names the Agent compares the PC client's screen with: `cn` on each theme
    # pack of theme_pack_names.json, on each grace of graces.json (and `effects.cn`), and events.yaml's `zh_cn` overrides;
    # fields format 4's data lacks.
    # format 4 (#961): gift_effects.json's enhanced effects (plus, plus2) and their marked runs (up), gift_text.json's plus2_*,
    # fields format 3's data lacks.
    # format 3 (#899): theme_pack_names.json, the theme packs' Chinese names the settings GUI reads, a file format 2's data
    # lacks.
    # format 2 (#849): map_weights.yaml weighs Hidden Battle (hidden), a field format 1's data lacks. Nothing reads it
    # since #868 (Hidden Battle is no map node), and the field stays.
    # template 10 (#991): GoHome's HomeText reads HomeProgressPanel, an entry with a max_hit. An agent for template 9
    # still picks it once that is used up, so HomeText hits on every look with nothing to act and GoHome never times
    # out; nor does it clear its hit count with GoHome's other limited nodes.
    # template 9 (#937): GoHome's HomeBackArrow, a second StaysUnknown node after HomeBack. An agent for template 8 counts
    # each as a screen GoHome knows (its hub_knows leaves out only the node itself), so HomeBack's wait looks at
    # HomeBackArrow, whose own wait looks at HomeBack, and so on into a RecursionError before any key or tap.
    # template 8 (#958): GoHome's HomeMirror runs the custom action of that name, which an agent for template 7 lacks.
    # template 7 (#648): the root warning's Halt (DeviceRooted) sits inside RecoverL3, after which an agent for
    # template 6 would run RecoverL3 again, its stop procedure too: it does not read STUCK["halted"] there.
    # template 6 (#886): the agent tells a card with no Consecutive Battle box by LuxConsecLabel, a node template 5's
    # pipeline lacks.
    # template 5 (#434): the entry switch and the prompts after floors 5 and 10 act through ParallelModeSwitch,
    # ParallelSwitch and ParallelPrompt; template 4's pipeline names the custom action ParallelModeOff, which this agent
    # no longer has (the label node of that name stays). Template 5 also carries #851's AdversityPage, whose custom action
    # PassAdversity an agent for template 4 lacks, and #850's HiddenBattle popup.
    # template 4 (#840): the agent matches the map's shop with MapNodeShopIconFlame too, a node template 3's pipeline lacks.
    # template 3 (#813, ADR 0015): the pipeline without the global options' node, as the agent reads the task options
    # from the settings file; template 2's agent read them from the attach of that node and of the entry nodes (#782)
    assert (rp.FORMAT, rp.TEMPLATE) == (5, 10)


def test_versions_compare_as_tuples_of_ints():
    assert rp.version_key("2026.11.16") < rp.version_key("2026.11.16.2") < rp.version_key("2026.11.17")
    assert rp.version_key("2026.11.9") < rp.version_key("2026.11.16")  # numbers, not text
    assert rp.is_newer("2026.11.16.2", "2026.11.16") and not rp.is_newer("2026.11.16", "2026.11.16")
    assert not rp.is_newer("2026.11.15", "2026.11.16")


def test_a_version_that_is_not_dotted_numbers_is_refused():
    for bad in ("", "2026-11-16", "2026.11.x", "v1"):
        with pytest.raises(ValueError):
            rp.version_key(bad)


def test_sha256_of_a_file_is_its_hex_digest(tmp_path):
    f = tmp_path / "a.bin"
    f.write_bytes(b"abc")
    assert rp.sha256_file(f) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"  # the FIPS 180 vector


def write_manifest(base, **fields):
    manifest = {"version": "2026.11.16", "client": "1.118.1", "format": 1, "template": 1, "sources": [], "files": {}}
    (base / "manifest.json").write_text(json.dumps({**manifest, **fields}), encoding="utf-8")


def test_read_manifest_returns_the_package_in_use(tmp_path):
    write_manifest(tmp_path, sources=["https://example.test/r"])
    assert rp.read_manifest(tmp_path)["sources"] == ["https://example.test/r"]


def test_no_manifest_reads_as_none(tmp_path):
    assert rp.read_manifest(tmp_path) is None


def test_a_manifest_that_is_not_one_is_an_error_naming_what_is_wrong(tmp_path):
    (tmp_path / "manifest.json").write_text("{", encoding="utf-8")
    with pytest.raises(rp.ManifestError, match="manifest.json"):
        rp.read_manifest(tmp_path)
    write_manifest(tmp_path, format="1")
    with pytest.raises(rp.ManifestError, match="format"):
        rp.read_manifest(tmp_path)
    (tmp_path / "manifest.json").write_text(json.dumps({"version": "2026.11.16"}), encoding="utf-8")
    with pytest.raises(rp.ManifestError, match="client"):
        rp.read_manifest(tmp_path)


def test_the_log_line_names_version_client_format_and_template(tmp_path):
    write_manifest(tmp_path, version="2026.11.16.2", client="1.119.0", format=1, template=2)
    assert rp.log_line(tmp_path) == "resource package: version 2026.11.16.2, client 1.119.0, format 1, template 2"


def test_the_log_line_says_so_when_there_is_no_package_or_it_cannot_be_read(tmp_path):
    assert rp.log_line(tmp_path) == "resource package: none (no manifest.json)"
    (tmp_path / "manifest.json").write_text("{", encoding="utf-8")
    assert rp.log_line(tmp_path).startswith("resource package: unreadable (")


def test_sha256_matches_hashlib_on_a_file_bigger_than_one_read(tmp_path):
    f = tmp_path / "big.bin"
    f.write_bytes(b"x" * (3 * 1024 * 1024 + 5))
    assert rp.sha256_file(f) == hashlib.sha256(f.read_bytes()).hexdigest()


def test_package_text_files_are_checked_out_with_lf_so_every_runner_hashes_the_same_bytes():
    # the release zip is built on Windows and the publish on Linux; manifest.json holds each file's sha256
    import subprocess
    from pathlib import Path
    repo = Path(__file__).resolve().parent.parent
    for name in ("data/shop.yaml", "data/event_table.json", "pipeline/mail.json"):
        out = subprocess.run(["git", "check-attr", "eol", "--", f"assets/resource/base/{name}"], cwd=repo, capture_output=True,
                             text=True, check=True).stdout
        assert out.strip().endswith("eol: lf"), out
