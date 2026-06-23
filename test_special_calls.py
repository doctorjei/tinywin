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


# A stub image that records delete_path calls and exposes `architecture`, the
# minimal surface special_calls.remove_edge touches.
class FakeImage:
    def __init__(self, architecture="amd64"):
        self.architecture = architecture
        self.deleted = []

    def delete_path(self, path_bytes, flags):
        self.deleted.append((path_bytes, flags))


def test_callable_invoked_when_image_present():
    # Uses the real special_calls.remove_edge via the [module, name] spec, proving
    # the lazy import + dispatch resolve a real importable module + attribute.
    img = FakeImage(architecture="amd64")
    execution.apply_changeset(
        {"callable": ["special_calls", "remove_edge"]}, registry=None, image=img)
    assert len(img.deleted) == 1, "expected remove_edge to issue one delete_path"
    path_bytes, flags = img.deleted[0]
    assert b"amd64_microsoft-edge-webview" in path_bytes, path_bytes
    assert flags == execution._DELETE_FLAG_RECURSIVE


def test_callable_skipped_when_image_none():
    # No image -> callable dispatch is skipped quietly (callables act on images).
    # If it tried to run, remove_edge would AttributeError on None.architecture.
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
    test_callable_skipped_when_image_none()
    test_call_special_namespace_fallback()
    test_call_special_unresolvable_raises()
    test_dependents_seam_noop_shapes()
    test_dependents_bad_shape_raises()
    print("ALL PASS")
