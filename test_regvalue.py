from registry import (
    RegValue, dword, qword, sz, expand_sz, multi_sz, binary, none,
    REG_DWORD, REG_SZ,
)

# Exact bytes.
assert dword(1).to_bytes() == b"\x01\x00\x00\x00"
assert dword(0).to_bytes() == b"\x00\x00\x00\x00"
assert sz("A").to_bytes() == b"A\x00\x00\x00"          # 'A' = 41 00, then NUL 00 00.
assert qword(1).to_bytes() == b"\x01" + b"\x00" * 7

# Multi-sz encoding spot checks.
assert multi_sz([]).to_bytes() == b"\x00\x00"
assert multi_sz(["a"]).to_bytes() == b"a\x00\x00\x00" + b"\x00\x00"

# Round-trips for every helper.
samples = [
    dword(0),
    dword(0xDEADBEEF),
    qword(2 ** 40),
    sz(""),
    sz("Hello"),
    expand_sz("%PATH%"),
    multi_sz([]),
    multi_sz(["a"]),
    multi_sz(["a", "bb", "ccc"]),
    binary(b"\x00\x01\x02"),
    none(),
]
for v in samples:
    rt = RegValue.from_bytes(v.type, v.to_bytes())
    assert rt == v, "round-trip failed: %r -> %r" % (v, rt)

# to_hivex() shape and contents.
d = dword(5).to_hivex()
assert d == {"t": REG_DWORD, "value": b"\x05\x00\x00\x00"}, d
h = sz("Hi").to_hivex()
assert h["t"] == REG_SZ
assert h["value"] == sz("Hi").to_bytes()

print("ALL PASS")
