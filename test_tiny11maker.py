# End-to-end integration test for the mount-free tiny11 pipeline.
# Run: python3 test_tiny11maker.py     (plain asserts; no pytest)
#
# Stages a fake Windows media tree (install.wim + boot.wim built from the
# minimal.hive fixture via the wimcapture CLI), drives build_images over it with
# a small in-test changeset dict, then reopens both wims to prove the registry
# edits persisted and a bloat dir was deleted.

import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
# Make the python-wimlib fork importable (it lives beside the project).
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "python-wimlib")))

import wimlib
from wimlib.file import WimFile

import registry
import tiny11maker

FIXTURE = os.path.join(HERE, "fixtures", "minimal.hive")

SOFTWARE_REL = registry._hive_paths["SOFTWARE"]
SYSTEM_REL = registry._hive_paths["SYSTEM"]
DEFAULT_REL = registry._hive_paths["DEFAULT"]
NTUSER_REL = registry._hive_paths["NTUSER"]


# Capture src tree into an uncompressed single-image WIM (image index 1).
def _capture(src, wim_path):
    subprocess.run(
        ["wimcapture", src, wim_path, "--compress=none"],
        check=True, capture_output=True)


# Place a copy of the fixture hive at rel (forward-slash, root-relative) under src.
def _place_hive(src, rel):
    dest = os.path.join(src, *rel.split("/"))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.copy(FIXTURE, dest)


# Build prep/sources/{install.wim,boot.wim} from fake source trees.
def _make_media(prep):
    sources = os.path.join(prep, "sources")
    os.makedirs(sources)

    # --- install (os) source tree: SOFTWARE/SYSTEM/NTUSER hives + a Bloat dir. ---
    os_src = os.path.join(prep, "os_src")
    for rel in (SOFTWARE_REL, SYSTEM_REL, NTUSER_REL):
        _place_hive(os_src, rel)
    bloat = os.path.join(os_src, "Bloat")
    os.makedirs(bloat)
    with open(os.path.join(bloat, "junk.txt"), "w") as f:
        f.write("delete me")
    _capture(os_src, os.path.join(sources, "install.wim"))

    # --- boot source tree: SYSTEM/DEFAULT/NTUSER hives. ---
    boot_src = os.path.join(prep, "boot_src")
    for rel in (SYSTEM_REL, DEFAULT_REL, NTUSER_REL):
        _place_hive(boot_src, rel)
    _capture(boot_src, os.path.join(sources, "boot.wim"))


# Extract one hive from an image into root and return an open Registry on it.
def _extract_registry(image, root, rel):
    os.makedirs(root, exist_ok=True)
    image.extract_paths(root.encode(), [("/" + rel).encode()], 0)
    return registry.Registry(root)


def test_build_images_end_to_end():
    workdir = tempfile.mkdtemp(prefix="tinywin_maker_")
    try:
        prep = os.path.join(workdir, "prep")
        _make_media(prep)

        # Small, self-contained changesets (no copy_path/callable/unprovision).
        changesets = {
            "os_image": {
                "demo": {
                    "registry": {
                        "update": [
                            {"path": "SOFTWARE\\Vendor\\App", "name": "Flag",
                             "type": "dword", "value": 42},
                        ],
                    },
                    "delete_path": ["Bloat"],
                },
            },
            "boot_image": {
                # Real bypass_requirements-style edit on the SYSTEM hive.
                "bypass_requirements": {
                    "registry": {
                        "update": [
                            {"path": "SYSTEM\\Setup\\LabConfig",
                             "name": "BypassTPMCheck", "type": "dword", "value": 1},
                        ],
                    },
                },
            },
        }

        scratch_root = os.path.join(workdir, "scratch")
        os.makedirs(scratch_root)
        # wimcapture makes single-image wims at index 1 -> use 1 for both.
        tiny11maker.build_images(
            prep, changesets, scratch_root, install_index=1, boot_index=1)

        sources = os.path.join(prep, "sources")

        # --- install.wim: dword persisted, Bloat gone. ---
        wim = WimFile.from_file(os.path.join(sources, "install.wim"))
        image = wim.images[1]

        reg = _extract_registry(image, os.path.join(workdir, "v_os"), SOFTWARE_REL)
        try:
            val = reg.key("SOFTWARE\\Vendor\\App").get_value("Flag")
            assert val == registry.dword(42), "os registry edit lost: %r" % (val,)
        finally:
            reg.close()

        raised = False
        try:
            image.extract_paths(
                os.path.join(workdir, "v_bloat").encode(), [b"/Bloat/junk.txt"], 0)
        except wimlib.WimException:
            raised = True
        assert raised, "expected /Bloat/junk.txt to be deleted from install.wim"

        # --- boot.wim: SYSTEM\Setup\LabConfig\BypassTPMCheck == dword(1). ---
        boot = WimFile.from_file(os.path.join(sources, "boot.wim"))
        boot_image = boot.images[1]
        breg = _extract_registry(boot_image, os.path.join(workdir, "v_boot"), SYSTEM_REL)
        try:
            bval = breg.key("SYSTEM\\Setup\\LabConfig").get_value("BypassTPMCheck")
            assert bval == registry.dword(1), "boot bypass edit lost: %r" % (bval,)
        finally:
            breg.close()
    finally:
        shutil.rmtree(workdir)


def test_build_images_skips_empty_and_missing():
    workdir = tempfile.mkdtemp(prefix="tinywin_maker_skip_")
    try:
        prep = os.path.join(workdir, "prep")
        _make_media(prep)
        scratch_root = os.path.join(workdir, "scratch")
        os.makedirs(scratch_root)

        # Empty group + None group -> no jobs run, no raise.
        results = tiny11maker.build_images(
            prep, {"os_image": {}, "boot_image": None}, scratch_root,
            install_index=1, boot_index=1)
        assert results == [], "expected no jobs for empty/None changeset groups"

        # Missing boot.wim -> boot job skipped cleanly.
        os.remove(os.path.join(prep, "sources", "boot.wim"))
        changes = {
            "os_image": {"demo": {"registry": {"update": [
                {"path": "SOFTWARE\\A", "name": "x", "type": "dword", "value": 1}]}}},
            "boot_image": {"bypass": {"registry": {"update": [
                {"path": "SYSTEM\\B", "name": "y", "type": "dword", "value": 1}]}}},
        }
        results = tiny11maker.build_images(
            prep, changes, scratch_root, install_index=1, boot_index=1)
        wims = [r["wim"] for r in results]
        assert any(w.endswith("install.wim") for w in wims), wims
        assert not any(w.endswith("boot.wim") for w in wims), wims
    finally:
        shutil.rmtree(workdir)


if __name__ == "__main__":
    test_build_images_skips_empty_and_missing()
    test_build_images_end_to_end()
    print("ALL PASS")
