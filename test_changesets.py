# Validation tests for changesets.yml (the migrated changeset schema).
# Run: python3 test_changesets.py     (plain asserts; no pytest)
#
# Uses PyYAML (saneyaml is not installed). Two layers of checking:
#   1. Structural: every registry section is well-formed (paths/types/hives).
#   2. End-to-end dry-apply: build a fake multi-hive system root from
#      fixtures/minimal.hive and run execution.apply_registry_changes over
#      EVERY changeset to prove the whole file applies without crashing.

import os
import shutil
import tempfile

import yaml

import registry
import execution

HERE = os.path.dirname(os.path.abspath(__file__))
YAML_PATH = os.path.join(HERE, "changesets.yml")
FIXTURE = os.path.join(HERE, "fixtures", "minimal.hive")

VALID_TYPES = {"dword", "qword", "sz", "expand_sz", "multi_sz", "binary", "none"}


def load_changesets():
    with open(YAML_PATH) as f:
        return yaml.safe_load(f)


def iter_changesets(doc):
    # Yield (image, name, changeset) for every changeset in both images.
    for image in ("os_image", "boot_image"):
        for name, cs in (doc.get(image) or {}).items():
            yield image, name, cs


def test_top_level_structure():
    doc = load_changesets()
    assert isinstance(doc, dict), "top level must be a map"
    assert "os_image" in doc, "missing os_image"
    assert "boot_image" in doc, "missing boot_image"
    assert isinstance(doc["os_image"], dict), "os_image must be a map"
    assert isinstance(doc["boot_image"], dict), "boot_image must be a map"


def test_registry_sections_well_formed():
    doc = load_changesets()
    hives = registry._hive_paths  # supported hive names (keys).
    for image, name, cs in iter_changesets(doc):
        assert isinstance(cs, dict), "%s/%s is not a map" % (image, name)
        reg = cs.get("registry")
        if reg is None:
            continue
        assert isinstance(reg, dict), "%s/%s registry must be a map" % (image, name)

        for entry in reg.get("update") or []:
            label = "%s/%s update entry %r" % (image, name, entry)
            assert isinstance(entry, dict), label + " must be a map"
            for field in ("path", "name", "type", "value"):
                assert field in entry, label + " missing %r" % field
            assert entry["type"] in VALID_TYPES, \
                label + " has invalid type %r" % entry["type"]
            # Hive = first path segment (split on a literal backslash).
            assert isinstance(entry["path"], str), label + " path must be str"
            assert "\\" in entry["path"], label + " path has no backslash"
            hive = entry["path"].split("\\", 1)[0]
            assert hive in hives, \
                label + " unknown hive %r (valid: %s)" % (hive, sorted(hives))

        for path in reg.get("delete") or []:
            assert isinstance(path, str), \
                "%s/%s delete entry is not a str: %r" % (image, name, path)
            assert "\\" in path, \
                "%s/%s delete entry has no backslash: %r" % (image, name, path)
            hive = path.split("\\", 1)[0]
            assert hive in hives, \
                "%s/%s delete unknown hive %r" % (image, name, hive)

        for pkg in reg.get("unprovision") or []:
            assert isinstance(pkg, str), \
                "%s/%s unprovision entry is not a str: %r" % (image, name, pkg)
            assert not pkg.endswith("_"), \
                "%s/%s unprovision %r has un-normalized trailing _" % (image, name, pkg)


def test_paths_round_trip_literal_backslashes():
    # The YAML quoting must yield literal single backslashes (not doubled, not
    # escaped away). Spot-check by confirming no entry contains a forward slash
    # in a registry path and every path splits cleanly into hive\rest.
    doc = load_changesets()
    for image, name, cs in iter_changesets(doc):
        reg = cs.get("registry") or {}
        for entry in reg.get("update") or []:
            p = entry["path"]
            assert "/" not in p, "%s/%s path uses '/': %r" % (image, name, p)
            assert "\\\\" not in p, "%s/%s path has doubled backslash: %r" % (image, name, p)
        for p in reg.get("delete") or []:
            assert "/" not in p, "%s/%s delete path uses '/': %r" % (image, name, p)


def test_os_image_bypass_requirements():
    # FIX 1a: the hardware-requirement bypass must also exist under os_image,
    # mirroring the boot_image block (PS tiny11maker.ps1 lines 195-204).
    doc = load_changesets()
    cs = doc["os_image"].get("bypass_requirements")
    assert cs is not None, "os_image missing bypass_requirements changeset"
    updates = cs["registry"]["update"]
    # 4 UnsupportedHardwareNotificationCache + 5 LabConfig + 1 MoSetup = 10.
    assert len(updates) == 10, \
        "expected 10 dword updates, got %d" % len(updates)
    for entry in updates:
        assert entry["type"] == "dword", \
            "bypass update %r is not dword" % entry
        assert entry["path"].split("\\", 1)[0] in ("DEFAULT", "NTUSER", "SYSTEM"), \
            "bypass update targets unexpected hive: %r" % entry["path"]
    # Sanity: the os_image block matches the boot_image block exactly.
    assert updates == doc["boot_image"]["bypass_requirements"]["registry"]["update"], \
        "os_image bypass_requirements must mirror the boot_image block"


def test_edge_system32_webview_delete_path():
    # FIX 1b: the System32 Edge-WebView stub dir delete (PS lines 178-180).
    doc = load_changesets()
    paths = doc["os_image"]["edge_browser"]["delete_path"]
    assert "Windows/System32/Microsoft-Edge-Webview" in paths, \
        "edge_browser delete_path missing System32 Microsoft-Edge-Webview entry"


def _make_root():
    # Fresh fake system root: copy the fixture to every hive file the changesets
    # reference (SOFTWARE, SYSTEM, DEFAULT under config; NTUSER as NTUSER.DAT).
    root = tempfile.mkdtemp(prefix="tinywin_changesets_")
    config = os.path.join(root, "Windows", "System32", "config")
    default = os.path.join(root, "Users", "Default")
    os.makedirs(config)
    os.makedirs(default)
    for hive in ("SOFTWARE", "SYSTEM", "DEFAULT"):
        shutil.copy(FIXTURE, os.path.join(config, hive))
    shutil.copy(FIXTURE, os.path.join(default, "NTUSER.DAT"))
    return root


def test_end_to_end_dry_apply():
    doc = load_changesets()
    root = _make_root()
    try:
        reg = registry.Registry(root)
        # The empty fixture has no appx applications key, so unprovision's
        # enumeration root (_PKG_KEYS_APPX) is absent and registry.subkeys would
        # KeyError. Seed the (empty) key so unprovision enumerates and matches
        # nothing — the intended "matches nothing on the empty fixture" case.
        reg.key(registry._PKG_KEYS_APPX, create=True)
        for image, name, cs in iter_changesets(doc):
            if "registry" not in cs:
                continue
            # Must not raise. (unprovision matches nothing on the empty fixture.)
            execution.apply_registry_changes(cs["registry"], reg)
        reg.commit()
        reg.close()
    finally:
        shutil.rmtree(root)


if __name__ == "__main__":
    test_top_level_structure()
    test_registry_sections_well_formed()
    test_paths_round_trip_literal_backslashes()
    test_os_image_bypass_requirements()
    test_edge_system32_webview_delete_path()
    test_end_to_end_dry_apply()
    print("ALL PASS")
