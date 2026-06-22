# Plain assert-based tests for the Step 3 Hive wrapper over hivex.
# Run: python3 test_hive.py   (no pytest required)
# NEVER mutate the fixture: copy it to a tempfile per test (commit writes in place).

import os
import shutil
import struct
import tempfile

from registry import Hive, DirtyHiveError, _read_hive_seqs

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "minimal.hive")


# Copy the fixture to a fresh tempfile; caller removes it.
def _copy_fixture():
    fd, tmp = tempfile.mkstemp(suffix=".hive")
    os.close(fd)
    shutil.copy(FIXTURE, tmp)
    return tmp


def test_open_clean():
    tmp = _copy_fixture()
    try:
        hive = Hive(tmp, write=True)
        assert hive.is_clean is True
        assert hive.root_node is not None
        # White-box: the raw node id names the proto-hive root.
        assert hive._h.node_name(hive.root_node) == "$$$PROTO.HIV"
        hive.close()
    finally:
        os.remove(tmp)


def test_context_manager_commits_and_closes():
    tmp = _copy_fixture()
    try:
        with Hive(tmp, write=True) as hive:
            assert hive._h is not None
        # After the block: committed (no error) and handle released.
        assert hive._h is None
    finally:
        os.remove(tmp)


def test_roundtrip_through_lifecycle():
    tmp = _copy_fixture()
    try:
        hive = Hive(tmp, write=True)
        hive._h.node_set_value(
            hive.root_node,
            {"key": "T", "t": 4, "value": b"\x01\x00\x00\x00"})
        hive.commit()
        hive.close()

        # Reopen and confirm the value persisted through our commit path.
        hive2 = Hive(tmp, write=False)
        val = hive2._h.node_get_value(hive2.root_node, "T")
        assert val is not None
        vtype, vbytes = hive2._h.value_value(val)
        assert vtype == 4
        assert vbytes == b"\x01\x00\x00\x00"
        hive2.close()
    finally:
        os.remove(tmp)


# Recompute the regf header checksum (XOR of dwords [0x0..0x1FC), stored @0x1FC).
# hivex validates this, so a hand-patched-but-valid dirty hive needs it fixed.
def _fix_regf_checksum(path):
    with open(path, "r+b") as f:
        data = f.read()
        csum = 0
        for off in range(0, 0x1FC, 4):
            csum ^= struct.unpack_from("<I", data, off)[0]
        csum &= 0xFFFFFFFF
        f.seek(0x1FC)
        f.write(struct.pack("<I", csum))


def test_dirty_guard():
    tmp = _copy_fixture()
    try:
        # Patch the secondary seq @0x0008 so seq1 != seq2 (then fix the checksum,
        # mimicking a real pending-transaction hive: dirty seqs, valid header).
        with open(tmp, "r+b") as f:
            f.seek(0x0008)
            f.write(struct.pack("<I", 999))
        _fix_regf_checksum(tmp)
        seq1, seq2 = _read_hive_seqs(tmp)
        assert seq1 != seq2

        # Default: hard fail.
        raised = False
        try:
            Hive(tmp)
        except DirtyHiveError:
            raised = True
        assert raised, "expected DirtyHiveError on dirty hive"

        # Override: opens, reports not clean.
        hive = Hive(tmp, allow_dirty=True)
        assert hive.is_clean is False
        hive.close()
    finally:
        os.remove(tmp)


def test_readonly_commit_raises():
    tmp = _copy_fixture()
    try:
        hive = Hive(tmp, write=False)
        raised = False
        try:
            hive.commit()
        except ValueError:
            raised = True
        assert raised, "expected error committing a read-only hive"
        hive.close()
    finally:
        os.remove(tmp)


if __name__ == "__main__":
    test_open_clean()
    test_context_manager_commits_and_closes()
    test_roundtrip_through_lifecycle()
    test_dirty_guard()
    test_readonly_commit_raises()
    print("ALL PASS")
