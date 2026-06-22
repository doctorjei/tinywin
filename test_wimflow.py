# End-to-end tests for the mount-free WIM flow (wimflow.process_wim).
# Run: python3 test_wimflow.py     (plain asserts; no pytest)
#
# Builds an uncompressed WIM fixture at test time with the `wimcapture` CLI
# (a source tree carrying SOFTWARE/SYSTEM hive copies plus a dummy Bloat file),
# runs process_wim over it, then reopens the WIM to prove the registry edit
# persisted and the deleted file is gone.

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
import wimflow

FIXTURE = os.path.join(HERE, "fixtures", "minimal.hive")
SOFTWARE_REL = registry._hive_paths["SOFTWARE"]  # Windows/System32/config/SOFTWARE


# Build a source tree + capture it to an uncompressed WIM. Returns the wim path.
def _make_wim(workdir):
    src = os.path.join(workdir, "src")
    config = os.path.join(src, "Windows", "System32", "config")
    os.makedirs(config)
    shutil.copy(FIXTURE, os.path.join(config, "SOFTWARE"))
    shutil.copy(FIXTURE, os.path.join(config, "SYSTEM"))
    # Dummy bloat file to exercise delete_path.
    bloat = os.path.join(src, "Bloat")
    os.makedirs(bloat)
    with open(os.path.join(bloat, "junk.txt"), "w") as f:
        f.write("delete me")

    wim_path = os.path.join(workdir, "test.wim")
    subprocess.run(
        ["wimcapture", src, wim_path, "--compress=none"],
        check=True, capture_output=True)
    return wim_path


def test_process_wim_roundtrip():
    workdir = tempfile.mkdtemp(prefix="tinywin_wimflow_")
    try:
        wim_path = _make_wim(workdir)

        # One changeset: set a dword in SOFTWARE and delete the Bloat dir.
        changesets = [
            {
                "registry": {
                    "update": [
                        {"path": "SOFTWARE\\Vendor\\App", "name": "Flag",
                         "type": "dword", "value": 7},
                    ],
                },
                "delete_path": ["Bloat"],
            },
        ]

        scratch = os.path.join(workdir, "scratch")
        os.makedirs(scratch)
        wimflow.process_wim(wim_path, 1, changesets, scratch)

        # --- Reopen and verify the registry edit persisted. ---
        wim = WimFile.from_file(wim_path)
        image = wim.images[1]
        verify_root = os.path.join(workdir, "verify")
        os.makedirs(verify_root)
        image.extract_paths(
            verify_root.encode(), [("/" + SOFTWARE_REL).encode()], 0)

        reg = registry.Registry(verify_root)
        try:
            val = reg.key("SOFTWARE\\Vendor\\App").get_value("Flag")
            assert val == registry.dword(7), "registry edit did not persist: %r" % (val,)
        finally:
            reg.close()

        # --- The Bloat file must be gone: extracting it should raise. ---
        gone_root = os.path.join(workdir, "gone")
        os.makedirs(gone_root)
        raised = False
        try:
            image.extract_paths(gone_root.encode(), [b"/Bloat/junk.txt"], 0)
        except wimlib.WimException:
            raised = True
        assert raised, "expected WimException extracting deleted /Bloat/junk.txt"
    finally:
        shutil.rmtree(workdir)


def test_hives_for_changesets():
    # update + delete pull their hives; unprovision pulls the package hives.
    changesets = [
        {"registry": {"update": [{"path": "SOFTWARE\\A", "name": "x",
                                  "type": "dword", "value": 1}]}},
        {"registry": {"delete": ["SYSTEM\\B\\C"]}},
    ]
    hives = wimflow.hives_for_changesets(changesets)
    assert "SOFTWARE" in hives and "SYSTEM" in hives, hives

    unprov = [{"registry": {"unprovision": ["Some.Package"]}}]
    pkg_hives = wimflow.hives_for_changesets(unprov)
    expected = {registry.extract_path(b)[0] for b in (
        registry._PKG_KEYS_APPX, registry._PKG_KEYS_HKCU, registry._PKG_KEYS_HKLM)}
    assert expected <= pkg_hives, (expected, pkg_hives)


if __name__ == "__main__":
    test_hives_for_changesets()
    test_process_wim_roundtrip()
    print("ALL PASS")
