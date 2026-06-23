# Plain assert-based tests for the changeset `callable:` escape hatch and the
# `dependents:` extension seam in execution.apply_changeset.
# Run: python3 test_special_calls.py   (no pytest required)

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
# Make the python-wimlib fork importable (special_calls -> execution is fine
# without it, but keep parity with the other suites that self-insert the fork).
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "python-wimlib")))

import execution


# A minimal wimlib-image stub mirroring the surface special_calls.remove_edge
# touches: get_property("WINDOWS/ARCH"), iterate_dir_tree (immediate children of
# WinSxS, invoking the callback with dentries carrying .filename/.full_path), and
# delete_path (recorded). Seeds two Edge-WebView versions plus an unrelated dir.
class _Dentry:
    def __init__(self, full_path):
        self.full_path = full_path
        self.filename = full_path.rsplit(b"/", 1)[-1]


class FakeImage:
    def __init__(self, arch=b"9", children=None):
        self.arch = arch
        self.deleted = []
        self.children = children if children is not None else [
            b"/Windows/WinSxS/amd64_microsoft-edge-webview_31bf3856ad364e35_10.0.1_none_a",
            b"/Windows/WinSxS/amd64_microsoft-edge-webview_31bf3856ad364e35_10.0.2_none_b",
            b"/Windows/WinSxS/amd64_microsoft-windows-foundation_31bf3856ad364e35_none_c",
        ]

    def get_property(self, name):
        return self.arch if name == "WINDOWS/ARCH" else b""

    def iterate_dir_tree(self, path, flags, callback, context=None):
        for full in self.children:
            callback(_Dentry(full), context)

    def delete_path(self, path_bytes, flags):
        self.deleted.append((path_bytes, flags))


def test_callable_invoked_when_image_present():
    # Uses the real special_calls.remove_edge via the [module, name] spec, proving
    # the lazy import + dispatch resolve a real importable module + attribute, and
    # that the WinSxS wildcard is resolved to BOTH concrete edge-webview dirs.
    img = FakeImage(arch=b"9")
    execution.apply_changeset(
        {"callable": ["special_calls", "remove_edge"]}, registry=None, image=img)
    assert len(img.deleted) == 2, f"expected 2 deletes, got {img.deleted}"
    for path_bytes, flags in img.deleted:
        assert b"amd64_microsoft-edge-webview" in path_bytes, path_bytes
        assert flags == execution._DELETE_FLAG_RECURSIVE
    # The unrelated foundation component must NOT be deleted.
    assert all(b"foundation" not in p for p, _ in img.deleted)


def test_remove_edge_unknown_arch_skips():
    # An unrecognized WINDOWS/ARCH value -> warn + no deletes (not a crash).
    img = FakeImage(arch=b"999")
    execution.apply_changeset(
        {"callable": ["special_calls", "remove_edge"]}, registry=None, image=img)
    assert img.deleted == [], "unknown arch should delete nothing"


def test_callable_skipped_when_image_none():
    # No image -> callable dispatch is skipped quietly (callables act on images).
    # If it tried to run, remove_edge would fail on None.get_property.
    execution.apply_changeset(
        {"callable": ["special_calls", "remove_edge"]}, registry=None, image=None)
    # Reaching here without raising is the assertion.


def test_call_special_namespace_fallback():
    # When [module, name] is not importable, fall back to the caller namespace.
    calls = []

    def my_fn(image):
        calls.append(image)
        return "ok"

    sentinel = object()
    result = execution._call_special(
        ["no_such_module_xyz", "my_fn"], sentinel, namespace={"my_fn": my_fn})
    assert calls == [sentinel]
    assert result == "ok"


def test_call_special_unresolvable_raises():
    raised = False
    try:
        execution._call_special(["no_such_module_xyz", "nope"], object(), namespace={})
    except ValueError:
        raised = True
    assert raised, "expected ValueError when spec resolves to nothing"


def test_dependents_seam_noop_shapes():
    # null/absent and list shapes are accepted as a validated no-op.
    execution.apply_changeset({"dependents": None}, registry=None, image=None)
    execution.apply_changeset({"dependents": ["a", "b"]}, registry=None, image=None)
    # Recognized even with an image present (no behavior, just validation).
    execution.apply_changeset({"dependents": []}, registry=None, image=FakeImage())


def test_dependents_bad_shape_raises():
    raised = False
    try:
        execution.apply_changeset({"dependents": {"k": "v"}}, registry=None, image=None)
    except ValueError:
        raised = True
    assert raised, "expected ValueError on non-list dependents"


if __name__ == "__main__":
    test_callable_invoked_when_image_present()
    test_remove_edge_unknown_arch_skips()
    test_callable_skipped_when_image_none()
    test_call_special_namespace_fallback()
    test_call_special_unresolvable_raises()
    test_dependents_seam_noop_shapes()
    test_dependents_bad_shape_raises()
    print("ALL PASS")
