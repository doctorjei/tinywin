# Plain assert-based tests for the Step 5 Registry facade.
# Run: python3 test_registry.py   (no pytest required)
# NEVER mutate the fixtures: build a fresh fake system root per test (commit writes in place).

import os
import shutil
import tempfile

from registry import Registry, Hive, dword, sz

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "minimal.hive")


# Build a fresh fake system root with SOFTWARE, SYSTEM, and NTUSER hives. Caller removes it.
def _make_root():
    root = tempfile.mkdtemp(prefix="tinywin_reg_")
    config = os.path.join(root, "Windows", "System32", "config")
    default = os.path.join(root, "Users", "Default")
    os.makedirs(config)
    os.makedirs(default)
    shutil.copy(FIXTURE, os.path.join(config, "SOFTWARE"))
    shutil.copy(FIXTURE, os.path.join(config, "SYSTEM"))
    shutil.copy(FIXTURE, os.path.join(default, "NTUSER.DAT"))
    return root


def test_getitem_caches():
    root = _make_root()
    try:
        reg = Registry(root)
        h = reg["SOFTWARE"]
        assert isinstance(h, Hive)
        # Same name returns the IDENTICAL cached object.
        assert reg["SOFTWARE"] is reg["SOFTWARE"]
        assert reg["SOFTWARE"] is h
        reg.close()
    finally:
        shutil.rmtree(root)


def test_unknown_hive_raises():
    root = _make_root()
    try:
        reg = Registry(root)
        raised = False
        try:
            reg["NOPE"]
        except KeyError:
            raised = True
        assert raised, "expected KeyError on unknown hive name"
        reg.close()
    finally:
        shutil.rmtree(root)


def test_resolve():
    root = _make_root()
    try:
        reg = Registry(root)
        h, kp = reg.resolve("SOFTWARE\\Policies\\X")
        assert kp == "Policies\\X"
        assert h is reg["SOFTWARE"]
        # A shortcut expands within the key path.
        h2, kp2 = reg.resolve("SOFTWARE\\_$WinCurrent_\\\\Foo")
        assert kp2 == "Microsoft\\Windows\\CurrentVersion\\" + "Foo"
        assert h2 is reg["SOFTWARE"]
        reg.close()
    finally:
        shutil.rmtree(root)


def test_set_subkeys_get_value():
    root = _make_root()
    try:
        reg = Registry(root)
        reg.set("SOFTWARE\\Policies\\Microsoft\\X", "DW", dword(1))
        assert "X" in reg.subkeys("SOFTWARE\\Policies\\Microsoft")
        assert reg.key("SOFTWARE\\Policies\\Microsoft\\X").get_value("DW") == dword(1)
        reg.close()
    finally:
        shutil.rmtree(root)


def test_delete_value_and_delete_key():
    root = _make_root()
    try:
        reg = Registry(root)
        reg.set("SOFTWARE\\Stuff\\Leaf", "Keep", dword(1))
        reg.set("SOFTWARE\\Stuff\\Leaf", "Drop", dword(2))
        # delete_value removes just one value.
        reg.delete_value("SOFTWARE\\Stuff\\Leaf", "Drop")
        assert reg.key("SOFTWARE\\Stuff\\Leaf").get_value("Keep") == dword(1)
        raised = False
        try:
            reg.key("SOFTWARE\\Stuff\\Leaf").get_value("Drop")
        except KeyError:
            raised = True
        assert raised, "expected KeyError on deleted value"
        # delete removes the whole key.
        assert "Leaf" in reg.subkeys("SOFTWARE\\Stuff")
        reg.delete("SOFTWARE\\Stuff\\Leaf")
        assert "Leaf" not in reg.subkeys("SOFTWARE\\Stuff")
        reg.close()
    finally:
        shutil.rmtree(root)


def test_key_no_path_is_root():
    root = _make_root()
    try:
        reg = Registry(root)
        assert reg.key("SOFTWARE").name == reg["SOFTWARE"].root.name
        reg.close()
    finally:
        shutil.rmtree(root)


def test_subkeys_returns_list_of_str():
    root = _make_root()
    try:
        reg = Registry(root)
        reg.set("SOFTWARE\\A", "V", dword(1))
        reg.set("SOFTWARE\\B", "V", dword(1))
        s = reg.subkeys("SOFTWARE")
        assert isinstance(s, list)
        assert all(isinstance(x, str) for x in s)
        reg.close()
    finally:
        shutil.rmtree(root)


def test_persistence_end_to_end():
    root = _make_root()
    try:
        with Registry(root) as reg:
            reg.set("SOFTWARE\\Persist\\Here", "V", dword(99))
        # Fresh Registry reads the committed value back.
        reg2 = Registry(root)
        assert reg2.key("SOFTWARE\\Persist\\Here").get_value("V") == dword(99)
        reg2.close()
    finally:
        shutil.rmtree(root)


if __name__ == "__main__":
    test_getitem_caches()
    test_unknown_hive_raises()
    test_resolve()
    test_set_subkeys_get_value()
    test_delete_value_and_delete_key()
    test_key_no_path_is_root()
    test_subkeys_returns_list_of_str()
    test_persistence_end_to_end()
    print("ALL PASS")
