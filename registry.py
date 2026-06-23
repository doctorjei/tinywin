import os

from utils import find_delimiters

# Step 1 (this file): constants/taxonomy + pure-string path logic only.
# Later steps add the object model: RegValue, Hive, RegistryKey, Registry.

# File paths to hives, etc.
_SYSTEM_HIVE_PATH = "Windows/System32/config/"
_COMMON_HIVES = ["COMPONENTS", "DEFAULT", "DRIVERS", "SOFTWARE", "SYSTEM" ]
_SECURITY_HIVES = ["ELAM", "SAM", "SECURITY"]
_UNCOMMON_HIVES = ["BBI", "BCD-Template", "userdiff", "VSMIDK"]
_SYSTEM_HIVES = _COMMON_HIVES + _SECURITY_HIVES + _UNCOMMON_HIVES

# Special registry paths
_PKG_PATH_HKCR = "Local Settings\\Software\\_$WinCurrent_\\\\AppModel\\Repository\\Packages"
_PKG_KEYS_APPX = "SOFTWARE\\_$WinCurrent_\\\\Appx\\AppxAllUserStore\\Applications"
_PKG_KEYS_HKCU = "NTUSER\\Software\\Classes\\" + _PKG_PATH_HKCR
_PKG_KEYS_HKLM = "SOFTWARE\\Classes\\" + _PKG_PATH_HKCR

# Internal shortcuts (dictionary-based)
# NOTE: paths must match the WIM's stored case exactly — wimlib extract_paths is
# CASE-SENSITIVE. Real media stores the default-user hive as Users/Default/
# NTUSER.DAT (upper) and the config hives upper-cased, so we mirror that.
_hive_paths = {"": _SYSTEM_HIVE_PATH, "NTUSER": "Users/Default/NTUSER.DAT" }
_hive_paths.update({hive: os.path.join(_hive_paths[""], hive) for hive in _SYSTEM_HIVES})

# Registry path shortcut - map to a hive and/or key path. (No nested shortcuts!)
registry_shortcuts = {
    "_$WinCurrent_": "Microsoft\\Windows\\CurrentVersion\\",
    "_$WOW64Current_": "WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\"
}


# Expand the "<identifier>\\" double-backslash shortcut syntax (see registry.md).
# Left-to-right, non-nesting; unknown identifiers expand to "".
def expand_shortcuts(path, shortcuts):
    # First, get the locations of the double-backslash delimiters.
    split_indices = find_delimiters(path, '\\\\')
    search_start = 0
    new_path = ""

    for split_index in split_indices:
        pivot = path[search_start:split_index].rfind('\\') + 1 + search_start # Shortcut start.
        head = path[search_start:pivot] # Pre-shortcut head.
        identifier = path[pivot:split_index] # Shortcut identifier.

        new_path += head + shortcuts.get(identifier, "")
        search_start = split_index + 2 # Move search start to prep for next iteration.

    # Add any remaining path sections to the new path (the "tail") and return.
    new_path += path[search_start:]
    return new_path


# Expand shortcuts, then split hive name from key path on the first single backslash.
# Returns (hive_name, key_path); key_path is None when there is no backslash.
def extract_path(path, shortcuts=registry_shortcuts):
    new_path = expand_shortcuts(path, shortcuts)

    if new_path.find('\\') == -1:
        hive, key_path = new_path, None
    else:
        hive, key_path = new_path.split('\\', 1)

    return hive, key_path


# Step 2 (this file): typed-value layer. Pure Python encode/decode; no hivex.

# Registry value type codes (match the regf/hivex type numbers).
REG_NONE = 0
REG_SZ = 1
REG_EXPAND_SZ = 2
REG_BINARY = 3
REG_DWORD = 4
REG_MULTI_SZ = 7
REG_QWORD = 11


# A typed (type, value) registry value. Hides hivex's {t, value: bytes} shape.
class RegValue:
    def __init__(self, type, value):
        self.type = type
        self.value = value

    # Encode self.value to its on-disk bytes per self.type (see table in plan).
    def to_bytes(self):
        if self.type in (REG_SZ, REG_EXPAND_SZ):
            return self.value.encode("utf-16-le") + b"\x00\x00"
        if self.type == REG_MULTI_SZ:
            # Each string UTF-16LE + NUL, then a final NUL terminator (double-NUL).
            out = b"".join(s.encode("utf-16-le") + b"\x00\x00" for s in self.value)
            return out + b"\x00\x00"
        if self.type == REG_DWORD:
            return int(self.value).to_bytes(4, "little")
        if self.type == REG_QWORD:
            return int(self.value).to_bytes(8, "little")
        if self.type == REG_BINARY:
            return bytes(self.value)
        if self.type == REG_NONE:
            return b""
        raise ValueError("unknown registry type: %r" % (self.type,))

    # The dict hivex.node_set_value consumes (value NAME is added by the caller).
    def to_hivex(self):
        return {"t": self.type, "value": self.to_bytes()}

    # Decode raw on-disk bytes of the given type back into a RegValue.
    @classmethod
    def from_bytes(cls, type, raw):
        if type in (REG_SZ, REG_EXPAND_SZ):
            s = raw.decode("utf-16-le")
            if s.endswith("\x00"):
                s = s[:-1]  # Strip the NUL terminator.
            return cls(type, s)
        if type == REG_MULTI_SZ:
            s = raw.decode("utf-16-le")
            parts = s.split("\x00")
            # Drop trailing empty element(s) from the NUL/double-NUL terminators.
            while parts and parts[-1] == "":
                parts.pop()
            return cls(type, parts)
        if type in (REG_DWORD, REG_QWORD):
            return cls(type, int.from_bytes(raw, "little"))
        if type == REG_BINARY:
            return cls(type, bytes(raw))
        if type == REG_NONE:
            return cls(type, b"")
        raise ValueError("unknown registry type: %r" % (type,))

    def __eq__(self, other):
        if not isinstance(other, RegValue):
            return NotImplemented
        return self.type == other.type and self.value == other.value

    def __repr__(self):
        return "RegValue(type=%r, value=%r)" % (self.type, self.value)


# Constructor helpers returning RegValue instances.
def dword(i):
    return RegValue(REG_DWORD, i)


def qword(i):
    return RegValue(REG_QWORD, i)


def sz(s):
    return RegValue(REG_SZ, s)


def expand_sz(s):
    return RegValue(REG_EXPAND_SZ, s)


def multi_sz(list_of_str):
    return RegValue(REG_MULTI_SZ, list(list_of_str))


def binary(b):
    return RegValue(REG_BINARY, bytes(b))


def none():
    return RegValue(REG_NONE, b"")


# Step 3 (this file): the Hive wrapper over hivex. THE ONLY place hivex is used.

import hivex  # noqa: E402 - kept local to the facade; nothing outside touches it.


# Raised when a hive is dirty (regf seq1 != seq2) and editing is unsafe.
class DirtyHiveError(Exception):
    pass


# Read the regf base-block sequence numbers directly from the file:
# primary uint32 @0x0004, secondary uint32 @0x0008 (little-endian). Returns (seq1, seq2).
def _read_hive_seqs(path):
    with open(path, "rb") as f:
        f.seek(0x0004)
        seq1 = int.from_bytes(f.read(4), "little")
        f.seek(0x0008)
        seq2 = int.from_bytes(f.read(4), "little")
    return seq1, seq2


# Wraps ONE hive file via hivex. The single seam where hivex is visible.
class Hive:
    def __init__(self, path, *, write=True, allow_dirty=False):
        # Clean-state guard FIRST, before opening hivex (the .LOG hazard).
        seq1, seq2 = _read_hive_seqs(path)
        if seq1 != seq2 and not allow_dirty:
            raise DirtyHiveError(
                "dirty hive %s: seq1=%d != seq2=%d" % (path, seq1, seq2))

        self.path = path
        self._write = write
        self._clean = (seq1 == seq2)
        # hivex itself rejects a dirty hive unless opened unsafe; mirror our guard.
        self._h = hivex.Hivex(path, write=write, unsafe=allow_dirty)

    # True iff the open-time sequence numbers matched.
    @property
    def is_clean(self):
        return self._clean

    # Raw root node id (RegistryKey wrapper deferred to Step 4).
    @property
    def root_node(self):
        if self._h is None:
            raise ValueError("hive is closed: %s" % (self.path,))
        return self._h.root()

    # The root node wrapped as a RegistryKey (Step 4).
    @property
    def root(self):
        return RegistryKey(self, self._h.root())

    # Flush pending edits back to the opened file.
    def commit(self):
        if self._h is None:
            raise ValueError("hive is closed: %s" % (self.path,))
        if not self._write:
            raise ValueError("hive opened read-only: %s" % (self.path,))
        self._h.commit(None)

    # Drop the handle (hivex frees on GC; there is no close()). Idempotent.
    def close(self):
        self._h = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        # Clean exit: commit (if writable) then close. On exception: discard.
        if exc_type is None and self._write:
            self.commit()
        self.close()
        return False


# Step 4 (this file): RegistryKey wraps one node. Uses RegValue for values.
class RegistryKey:
    def __init__(self, hive, node_id):
        self._hive = hive
        self._node = node_id
        self._deleted = False

    # Shorthand for the hivex handle (the single seam, owned by Hive).
    @property
    def _h(self):
        return self._hive._h

    # This node's name.
    @property
    def name(self):
        return self._h.node_name(self._node)

    # True unless delete() was called on this wrapper.
    @property
    def exists(self):
        return not self._deleted

    # child[name] -> RegistryKey; KeyError if missing.
    def __getitem__(self, name):
        return self.child(name)

    # Existing child; create it (node_add_child) if missing and create=True.
    def child(self, name, *, create=False):
        node = self._h.node_get_child(self._node, name)
        if not node:
            if not create:
                raise KeyError(name)
            node = self._h.node_add_child(self._node, name)
        return RegistryKey(self._hive, node)

    # Walk a "A\\B\\C" relative path; optional mkdir-p via create. "" -> self.
    def path(self, rel, *, create=False):
        if not rel:
            return self
        key = self
        for part in rel.split("\\"):
            if part == "":  # Skip empty segments (leading/trailing/doubled).
                continue
            key = key.child(part, create=create)
        return key

    # Child keys, wrapped.
    def subkeys(self):
        return [RegistryKey(self._hive, n) for n in self._h.node_children(self._node)]

    # Child key names.
    def names(self):
        return [self._h.node_name(n) for n in self._h.node_children(self._node)]

    # Typed value by name -> RegValue; KeyError if missing.
    # NB: this hivex build's node_get_value RAISES on a missing value rather than
    # returning 0, so resolve by enumerating node_values and matching value_key.
    def get_value(self, name):
        for valh in self._h.node_values(self._node):
            if self._h.value_key(valh) == name:
                t, data = self._h.value_value(valh)
                return RegValue.from_bytes(t, data)
        raise KeyError(name)

    # Add/replace ONE value, preserving the node's other values.
    def set_value(self, name, value):
        self._h.node_set_value(
            self._node, {"key": name, "t": value.type, "value": value.to_bytes()})

    # Drop one value by rebuilding the node's value set without it.
    # (hivex has no single-value delete.) KeyError if the name wasn't present.
    def delete_value(self, name):
        kept = []
        found = False
        for valh in self._h.node_values(self._node):
            key = self._h.value_key(valh)
            if key == name:
                found = True
                continue
            t, data = self._h.value_value(valh)
            kept.append({"key": key, "t": t, "value": data})
        if not found:
            raise KeyError(name)
        self._h.node_set_values(self._node, kept)

    # Delete this node and its subtree; mark the wrapper unusable.
    def delete(self):
        self._h.node_delete_child(self._node)
        self._deleted = True
        self._node = None

    def __repr__(self):
        if self._deleted:
            return "RegistryKey(<deleted>)"
        return "RegistryKey(name=%r)" % (self.name,)


# Step 5 (this file): Registry ties hives together by name; caches open hives.
class Registry:
    def __init__(self, system_root, *, write=True, allow_dirty=False):
        self._root = system_root
        self._write = write
        self._allow_dirty = allow_dirty
        self._hives = {}  # hive_name -> open Hive (cached).

    # Hive by name; opened once and cached. KeyError on unknown name.
    def __getitem__(self, hive_name):
        if hive_name not in self._hives:
            path = os.path.join(self._root, _hive_paths[hive_name])
            self._hives[hive_name] = Hive(
                path, write=self._write, allow_dirty=self._allow_dirty)
        return self._hives[hive_name]

    # Split a registry path into its (cached) hive and the relative key path.
    def resolve(self, path):
        hive_name, key_path = extract_path(path)
        return self[hive_name], key_path

    # RegistryKey at path; create=True makes intermediate keys. No key path -> root.
    def key(self, path, *, create=False):
        hive, key_path = self.resolve(path)
        if key_path is None:
            return hive.root
        return hive.root.path(key_path, create=create)

    # Commit every cached writable hive.
    def commit(self):
        if not self._write:
            return
        for hive in self._hives.values():
            hive.commit()

    # Close every cached hive and forget them.
    def close(self):
        for hive in self._hives.values():
            hive.close()
        self._hives.clear()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        # Clean exit: commit (if writable) then close. On exception: discard.
        if exc_type is None and self._write:
            self.commit()
        self.close()
        return False

    # Set one value, auto-creating the key path.
    def set(self, path, name, value):
        self.key(path, create=True).set_value(name, value)

    # Delete a key (and subtree). KeyError if missing.
    def delete(self, path):
        self.key(path).delete()

    # Delete one value. KeyError if missing.
    def delete_value(self, path, name):
        self.key(path).delete_value(name)

    # Child key names at path.
    def subkeys(self, path):
        return self.key(path).names()
