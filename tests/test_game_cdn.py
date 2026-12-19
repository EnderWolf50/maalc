"""tools/game_cdn.py (#1021): a new client's bundles from the catalog and the CDN, without the emulator."""

import http.server
import threading

import pytest

import game_cdn as gc

STATIC = "static_s1_0_assets_all_9fd67c23bc1902c686b4231cc46f6d3a.bundle"
P10612 = "p10612_assets_all_0ff3459f5cd4dc83182d965f76455506.bundle"
MONO = "a1d6854c8735f72d1361b49be9648465_monoscripts_f90a5a0384939c069456474a324e0bdf.bundle"


def part(text: str) -> bytes:
    return len(text).to_bytes(4, "little") + text.encode()


def record(file: str, *folder_parts: str, between: bytes = b"\xa2\x01(\x00\xa0\xde\x06\x00") -> bytes:
    """One bundle as catalog_S1.bin writes it: the file name, other fields, the content hash's 16 bytes, then the cache
    folder's parts, last first (the layouts of 1.121.1's static data, p10612 and monoscripts bundles)."""
    content_hash = bytes.fromhex(file.removesuffix(".bundle").rsplit("_", 1)[1])
    return part(file) + between + content_hash + b"".join(map(part, folder_parts)) + b"\x00\x00 \x00\x04\x00\x00\x00"


def test_each_bundle_of_the_catalog_gives_its_cache_folder_and_its_content_hash():
    catalog = (b"\x00" * 40 + record(STATIC, "64bd0105e9544bef32ddae650b8bcb26")
               + record(P10612, "f74ad9a9a75113a4fbfaa15fe438af90",  # the internal id's parts come between: 99 bytes on
                        between=part("downloadaos.limbuscompanycdn.org") + part("https:/") + b"\xd9\x17\x07\x00" * 12)
               + record(MONO, "monoscripts", "a1d6854c8735f72d1361b49be9648465"))
    assert gc.catalog_bundles(catalog) == {
        STATIC: ("64bd0105e9544bef32ddae650b8bcb26", "9fd67c23bc1902c686b4231cc46f6d3a"),
        P10612: ("f74ad9a9a75113a4fbfaa15fe438af90", "0ff3459f5cd4dc83182d965f76455506"),
        MONO: ("a1d6854c8735f72d1361b49be9648465_monoscripts", "f90a5a0384939c069456474a324e0bdf")}


def test_a_bundle_name_with_no_content_hash_after_it_is_not_a_bundle_record():
    catalog = part(STATIC) + b"\x00" * 300 + record("p1_assets_all_" + "1" * 32 + ".bundle", "a" * 32)
    assert list(gc.catalog_bundles(catalog)) == ["p1_assets_all_" + "1" * 32 + ".bundle"]


def test_a_pull_takes_the_bundles_whose_version_changed_or_are_new_and_drops_the_ones_the_catalog_left_out():
    catalog = {"a_1.bundle": ("aa", "v2"), "b_1.bundle": ("bb", "v1"), "c_1.bundle": ("cc", "v3")}
    changed, gone = gc.cdn_changes(catalog, {"aa": "v1", "bb": "v1", "dd": "v9"})
    assert changed == {"a_1.bundle": ("aa", "v2"), "c_1.bundle": ("cc", "v3")} and gone == ["dd"]


def test_the_remote_load_path_is_the_folder_of_the_remote_catalog_hash():
    settings = {"m_CatalogLocations": [
        {"m_Keys": ["AddressablesMainContentCatalogRemoteHash"],
         "m_InternalId": "https://downloadaos.limbuscompanycdn.org/a20261217_49hd_lx6lohceVHFmAT0/catalog_S1.hash"},
        {"m_Keys": ["AddressablesMainContentCatalogCacheHash"],
         "m_InternalId": "{UnityEngine.Application.persistentDataPath}/com.unity.addressables/catalog_S1.hash"}]}
    assert gc.remote_path(settings) == "https://downloadaos.limbuscompanycdn.org/a20261217_49hd_lx6lohceVHFmAT0/"
    with pytest.raises(SystemExit, match="no remote catalog"):
        gc.remote_path({"m_CatalogLocations": settings["m_CatalogLocations"][1:]})


def test_the_client_version_comes_from_the_xapk_file_name():
    assert gc.xapk_version('attachment; filename="Limbus+Company_1.121.1_APKPure.xapk"') == "1.121.1"
    assert gc.xapk_version("https://x/XAPK/abc?filename=Limbus+Company_1.119.0_APKPure.xapk&full_size=1") == "1.119.0"
    with pytest.raises(SystemExit, match="no client version"):
        gc.xapk_version("attachment; filename=game.xapk")


class ShortBody(http.server.BaseHTTPRequestHandler):
    """Promises 1000 bytes, sends 100 and closes, as a dropped connection does."""

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", "1000")
        self.end_headers()
        self.wfile.write(b"x" * 100)
        self.close_connection = True

    def log_message(self, *args):
        pass


def test_a_download_cut_short_raises_rather_than_leaving_a_short_file_taken_for_whole(tmp_path):
    server = http.server.HTTPServer(("127.0.0.1", 0), ShortBody)
    threading.Thread(target=server.handle_request, daemon=True).start()
    with pytest.raises(OSError, match="100 of 1000 bytes"):
        gc.download(f"http://127.0.0.1:{server.server_port}/x.bundle", tmp_path / "__data")
    server.server_close()
