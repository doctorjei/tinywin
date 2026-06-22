# Tests for tiny_configurer.initialize() (+ leaf-module import sanity).
# Run from the repo dir so ./changesets.yml resolves: python3 test_configurer.py
# Plain asserts; no pytest. Makes the python-wimlib fork importable beside the project.
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "python-wimlib")))

import tiny_configurer


def test_initialize_basic():
    saved = sys.argv
    try:
        sys.argv = ["prog", "MEDIA", "BUILD"]
        runtime, config = tiny_configurer.initialize()
    finally:
        sys.argv = saved

    assert runtime.media_path == "MEDIA", runtime.media_path
    assert runtime.build_path == "BUILD", runtime.build_path
    assert isinstance(runtime.changesets, dict), type(runtime.changesets)
    assert "os_image" in runtime.changesets, runtime.changesets.keys()
    assert "boot_image" in runtime.changesets, runtime.changesets.keys()


def test_initialize_log_level():
    saved = sys.argv
    try:
        sys.argv = ["prog", "M", "B", "--log_level", "DEBUG"]
        runtime, config = tiny_configurer.initialize()
    finally:
        sys.argv = saved

    assert runtime.log_level == logging.DEBUG, runtime.log_level


def test_imports():
    import special_calls
    import utils
    assert hasattr(special_calls, "remove_edge")
    assert hasattr(utils, "validated_input")
    assert hasattr(utils, "get_identifier")


if __name__ == "__main__":
    # Run from the repo dir so ./changesets.yml resolves.
    os.chdir(HERE)
    test_initialize_basic()
    test_initialize_log_level()
    test_imports()
    print("ALL PASS")
