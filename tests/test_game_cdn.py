"""tools/game_cdn.py (#1021): a new client's bundles from the catalog and the CDN, without the emulator."""

import pytest

import game_cdn as gc

STATIC = "static_s1_0_assets_all_9fd67c23bc1902c686b4231cc46f6d3a.bundle"


def record(file: str, cache_folder: str) -> bytes:
    """One remote bundle as catalog_S1.bin writes it (1.119.0's static data bundle, byte for byte but the hash bytes)."""
    return (b"\xff\xff\xff\xff\xd1a\x07\x00>\x00\x00\x00" + file.encode() + b"\xa2\x01(\x00\xa0\xde\x06\x00" + bytes(16)
            + b"\x00\x00\x00\x00\x20\x00\x00\x00" + cache_folder.encode() + b"\x00\x00 \x00\x04\x00\x00\x00")


def test_each_bundle_of_the_catalog_gives_its_cache_folder_and_its_content_hash():
    catalog = (b"\x00" * 40 + record(STATIC, "64bd0105e9544bef32ddae650b8bcb26")
               + record("p10612_assets_all_0ff3459f5cd4dc83182d965f76455506.bundle", "0444b13d04980ff95b8a4483387ee789"))
    assert gc.catalog_bundles(catalog) == {
        STATIC: ("64bd0105e9544bef32ddae650b8bcb26", "9fd67c23bc1902c686b4231cc46f6d3a"),
        "p10612_assets_all_0ff3459f5cd4dc83182d965f76455506.bundle": ("0444b13d04980ff95b8a4483387ee789",
                                                                     "0ff3459f5cd4dc83182d965f76455506")}


def test_a_bundle_name_with_no_cache_folder_after_it_is_not_a_remote_bundle():
    # The catalog also names the bundles built into the APK, laid out otherwise: they are not on the CDN.
    catalog = STATIC.encode() + b"\x00" * 80 + record("p1_assets_all_" + "1" * 32 + ".bundle", "a" * 32)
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
