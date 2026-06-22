# Plain assert-based tests for the Step 4 RegistryKey wrapper.
# Run: python3 test_registrykey.py   (no pytest required)
# NEVER mutate the fixture: copy it to a tempfile per test (commit writes in place).

import os
import shutil
import tempfile

from registry import Hive, dword, sz, multi_sz, expand_sz, binary

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "minimal.hive")


# Copy the fixture to a fresh tempfile; caller removes it.
def _copy_fixture():
    fd, tmp = tempfile.mkstemp(suffix=".hive")
    os.close(fd)
    shutil.copy(FIXTURE, tmp)
    return tmp


def test_create_and_list_child():
    tmp = _copy_fixture()
    try:
        hive = Hive(tmp, write=True)
        root = hive.root
        assert root.names() == []
        child = root.child("Sub", create=True)
        assert child.name == "Sub"
        assert "Sub" in root.names()
        hive.close()
    finally:
        os.remove(tmp)


def test_path_create_and_navigate():
    tmp = _copy_fixture()
    try:
        hive = Hive(tmp, write=True)
        root = hive.root
        made = root.path("A\\B\\C", create=True)
        assert made.name == "C"
        # Navigate the same path with no create.
        c = root.path("A\\B\\C")
        assert c.name == "C"
        assert "B" in root.path("A").names()
        # Empty / None relative path returns self.
        assert root.path("").name == root.name
        assert root.path(None).name == root.name
        hive.close()
    finally:
        os.remove(tmp)


def test_getitem():
    tmp = _copy_fixture()
    try:
        hive = Hive(tmp, write=True)
        root = hive.root
        root.child("Here", create=True)
        assert root["Here"].name == "Here"
        raised = False
        try:
            root["Missing"]
        except KeyError:
            raised = True
        assert raised, "expected KeyError on missing child"
        hive.close()
    finally:
        os.remove(tmp)


def test_value_roundtrips():
    tmp = _copy_fixture()
    try:
        hive = Hive(tmp, write=True)
        k = hive.root.child("Vals", create=True)
        k.set_value("DW", dword(7))
        assert k.get_value("DW") == dword(7)
        k.set_value("S", sz("hello"))
        assert k.get_value("S") == sz("hello")
        k.set_value("M", multi_sz(["a", "bb", "ccc"]))
        assert k.get_value("M") == multi_sz(["a", "bb", "ccc"])
        k.set_value("E", expand_sz("%PATH%"))
        assert k.get_value("E") == expand_sz("%PATH%")
        k.set_value("B", binary(b"\x00\x01\x02"))
        assert k.get_value("B") == binary(b"\x00\x01\x02")
        hive.close()
    finally:
        os.remove(tmp)


def test_set_value_preserves_others():
    tmp = _copy_fixture()
    try:
        hive = Hive(tmp, write=True)
        k = hive.root.child("Two", create=True)
        k.set_value("One", dword(1))
        k.set_value("Two", sz("two"))
        assert k.get_value("One") == dword(1)
        assert k.get_value("Two") == sz("two")
        hive.close()
    finally:
        os.remove(tmp)


def test_delete_value():
    tmp = _copy_fixture()
    try:
        hive = Hive(tmp, write=True)
        k = hive.root.child("Del", create=True)
        k.set_value("Keep", dword(1))
        k.set_value("Drop", dword(2))
        k.delete_value("Drop")
        assert k.get_value("Keep") == dword(1)
        raised = False
        try:
            k.get_value("Drop")
        except KeyError:
            raised = True
        assert raised, "expected KeyError on deleted value"
        # Deleting a missing value raises KeyError.
        raised = False
        try:
            k.delete_value("NeverThere")
        except KeyError:
            raised = True
        assert raised, "expected KeyError deleting a missing value"
        hive.close()
    finally:
        os.remove(tmp)


def test_delete_subtree():
    tmp = _copy_fixture()
    try:
        hive = Hive(tmp, write=True)
        root = hive.root
        x = root.child("X", create=True)
        assert "X" in root.names()
        x.delete()
        assert x.exists is False
        assert "X" not in root.names()
        hive.close()
    finally:
        os.remove(tmp)


def test_persistence_end_to_end():
    tmp = _copy_fixture()
    try:
        hive = Hive(tmp, write=True)
        k = hive.root.child("Persist", create=True)
        k.set_value("V", dword(42))
        hive.commit()
        hive.close()

        # Reopen the same file; the value reads back through a fresh wrapper.
        hive2 = Hive(tmp, write=False)
        again = hive2.root["Persist"]
        assert again.get_value("V") == dword(42)
        hive2.close()
    finally:
        os.remove(tmp)


def test_get_value_missing():
    tmp = _copy_fixture()
    try:
        hive = Hive(tmp, write=True)
        k = hive.root.child("Empty", create=True)
        raised = False
        try:
            k.get_value("Nope")
        except KeyError:
            raised = True
        assert raised, "expected KeyError on missing value"
        hive.close()
    finally:
        os.remove(tmp)


if __name__ == "__main__":
    test_create_and_list_child()
    test_path_create_and_navigate()
    test_getitem()
    test_value_roundtrips()
    test_set_value_preserves_others()
    test_delete_value()
    test_delete_subtree()
    test_persistence_end_to_end()
    test_get_value_missing()
    print("ALL PASS")
