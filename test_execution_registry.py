# Plain assert-based tests for the Step 6 registry half of the changeset engine.
# Run: python3 test_execution_registry.py   (no pytest required)
# NEVER mutate the fixtures: build a fresh fake system root per test.

import os
import shutil
import tempfile

from registry import (
    Registry, dword, sz,
    _PKG_KEYS_APPX, _PKG_KEYS_HKCU, _PKG_KEYS_HKLM,
)
from execution import apply_registry_changes, unprovision

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "minimal.hive")


# Build a fresh fake system root with SOFTWARE, SYSTEM, and NTUSER hives. Caller removes it.
def _make_root():
    root = tempfile.mkdtemp(prefix="tinywin_exec_")
    config = os.path.join(root, "Windows", "System32", "config")
    default = os.path.join(root, "Users", "Default")
    os.makedirs(config)
    os.makedirs(default)
    shutil.copy(FIXTURE, os.path.join(config, "SOFTWARE"))
    shutil.copy(FIXTURE, os.path.join(config, "SYSTEM"))
    shutil.copy(FIXTURE, os.path.join(default, "ntuser.dat"))
    return root


def test_update_sets_typed_values():
    root = _make_root()
    try:
        reg = Registry(root)
        apply_registry_changes({
            "update": [
                {"path": "SYSTEM\\Setup\\LabConfig", "name": "BypassTPMCheck",
                 "type": "dword", "value": 1},
                {"path": "SOFTWARE\\Vendor\\App", "name": "Title",
                 "type": "sz", "value": "Hello"},
            ],
        }, reg)
        reg.commit()
        reg.close()
        # Verify via a fresh Registry that the typed values landed at the right paths.
        reg2 = Registry(root)
        assert reg2.key("SYSTEM\\Setup\\LabConfig").get_value("BypassTPMCheck") == dword(1)
        assert reg2.key("SOFTWARE\\Vendor\\App").get_value("Title") == sz("Hello")
        reg2.close()
    finally:
        shutil.rmtree(root)


def test_delete_absent_is_tolerated():
    root = _make_root()
    try:
        reg = Registry(root)
        # Should NOT raise even though the key does not exist.
        apply_registry_changes({
            "delete": ["SOFTWARE\\Does\\Not\\Exist"],
        }, reg)
        reg.close()
    finally:
        shutil.rmtree(root)


def test_delete_existing_removes_key():
    root = _make_root()
    try:
        reg = Registry(root)
        reg.set("SOFTWARE\\Bloat\\Thing", "V", dword(1))
        assert "Thing" in reg.subkeys("SOFTWARE\\Bloat")
        apply_registry_changes({
            "delete": ["SOFTWARE\\Bloat\\Thing"],
        }, reg)
        assert "Thing" not in reg.subkeys("SOFTWARE\\Bloat")
        reg.close()
    finally:
        shutil.rmtree(root)


def test_unprovision_prefix_match():
    root = _make_root()
    try:
        reg = Registry(root)
        # Build a fake provisioned structure under the appx applications key.
        appx = reg.key(_PKG_KEYS_APPX, create=True)
        appx.child("Microsoft.MicrosoftEdge.Stable_8wekyb3d8bbwe", create=True)
        appx.child("Keep.Me_abc", create=True)
        # Also seed the HKCU/HKLM repository locations for the Edge target so
        # those deletes hit a real key (exercising all three locations).
        reg.key(_PKG_KEYS_HKCU, create=True).child(
            "Microsoft.MicrosoftEdge.Stable_8wekyb3d8bbwe", create=True)
        reg.key(_PKG_KEYS_HKLM, create=True).child(
            "Microsoft.MicrosoftEdge.Stable_8wekyb3d8bbwe", create=True)

        names = reg.subkeys(_PKG_KEYS_APPX)
        assert "Microsoft.MicrosoftEdge.Stable_8wekyb3d8bbwe" in names
        assert "Keep.Me_abc" in names

        unprovision(reg, ["Microsoft.MicrosoftEdge.Stable"])

        after = reg.subkeys(_PKG_KEYS_APPX)
        assert "Microsoft.MicrosoftEdge.Stable_8wekyb3d8bbwe" not in after
        assert "Keep.Me_abc" in after
        # The HKCU/HKLM copies are gone too.
        assert "Microsoft.MicrosoftEdge.Stable_8wekyb3d8bbwe" not in reg.subkeys(_PKG_KEYS_HKCU)
        assert "Microsoft.MicrosoftEdge.Stable_8wekyb3d8bbwe" not in reg.subkeys(_PKG_KEYS_HKLM)
        reg.close()
    finally:
        shutil.rmtree(root)


def test_unknown_type_raises():
    root = _make_root()
    try:
        reg = Registry(root)
        raised = False
        try:
            apply_registry_changes({
                "update": [
                    {"path": "SOFTWARE\\X", "name": "V", "type": "bogus", "value": 1},
                ],
            }, reg)
        except ValueError:
            raised = True
        assert raised, "expected ValueError on unknown registry type"
        reg.close()
    finally:
        shutil.rmtree(root)


if __name__ == "__main__":
    test_update_sets_typed_values()
    test_delete_absent_is_tolerated()
    test_delete_existing_removes_key()
    test_unprovision_prefix_match()
    test_unknown_type_raises()
    print("ALL PASS")
