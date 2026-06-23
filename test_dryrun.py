# Tests for --dry-run mode: build_images(dry_run=True) must touch NOTHING.
# Run: python3 test_dryrun.py     (plain asserts; no pytest)
#
# Points build_images at a prep_path that has NO wim files and a scratch_root
# that does not exist, then asserts dry-run still succeeds (proving it never
# tried to open a WIM, create scratch dirs, or write anything), and returns a
# plan with the expected per-group counts.

import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
# Keep parity with the other tests (wimlib fork beside the project), though
# dry-run must work even without it.
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "python-wimlib")))

import execution
import tiny11maker


# A changeset dict exercising every plan_changeset branch, across both groups.
def _changesets():
    return {
        "os_image": {
            "demo": {
                "registry": {
                    "update": [
                        {"path": "SOFTWARE\\Vendor\\App", "name": "Flag",
                         "type": "dword", "value": 42},
                    ],
                    "delete": ["SOFTWARE\\Bloat"],
                    "unprovision": ["Microsoft.BingWeather"],
                },
                "delete_path": ["Bloat"],
                "copy_path": [["autounattend.xml", "Windows/Panther/unattend.xml"]],
                "callable": ["special_calls", "remove_edge"],
                "dependents": ["something"],
            },
        },
        "boot_image": {
            "bypass": {
                "registry": {
                    "update": [
                        {"path": "SYSTEM\\Setup\\LabConfig",
                         "name": "BypassTPMCheck", "type": "dword", "value": 1},
                    ],
                },
            },
        },
    }


def test_dry_run_touches_nothing():
    workdir = tempfile.mkdtemp(prefix="tinywin_dryrun_")
    # NOTE: deliberately do not register cleanup before asserts so a failure
    # leaves evidence; clean up at the end.
    prep = os.path.join(workdir, "prep")
    sources = os.path.join(prep, "sources")
    os.makedirs(sources)  # empty: NO install.wim / boot.wim present.

    scratch_root = os.path.join(workdir, "scratch")  # intentionally NOT created.

    results = tiny11maker.build_images(
        prep, _changesets(), scratch_root,
        install_index=1, boot_index=1, dry_run=True)

    # (a) returns a plan with the expected per-group counts.
    by_group = {r["group"]: r for r in results}
    assert set(by_group) == {"os_image", "boot_image"}, by_group
    assert by_group["os_image"]["count"] == 1, by_group
    assert by_group["boot_image"]["count"] == 1, by_group
    assert all(r["dry_run"] is True for r in results), results

    # (b) NO scratch dirs were created.
    assert not os.path.exists(scratch_root), "dry-run created scratch_root!"
    assert os.listdir(workdir) == ["prep"], (
        "dry-run created unexpected entries: %r" % (os.listdir(workdir),))

    # (c) NO wim files were touched/created.
    assert os.listdir(sources) == [], (
        "dry-run created files under sources: %r" % (os.listdir(sources),))

    import shutil
    shutil.rmtree(workdir)


def test_plan_changeset_pure():
    # plan_changeset on a fully-featured changeset must not raise and must not
    # require wimlib/hivex (it imports neither).
    cs = _changesets()["os_image"]["demo"]
    execution.plan_changeset(cs)
    # Empty / minimal changeset is also fine.
    execution.plan_changeset({})


if __name__ == "__main__":
    test_dry_run_touches_nothing()
    test_plan_changeset_pure()
    print("ALL PASS")
