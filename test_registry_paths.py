# Plain assert-based tests for the Step 1 pure-string path logic.
# Run: python3 test_registry_paths.py   (no pytest required)

from utils import find_delimiters
from registry import (
    expand_shortcuts,
    extract_path,
    registry_shortcuts,
    _PKG_KEYS_APPX,
    _PKG_KEYS_HKCU,
    _PKG_KEYS_HKLM,
)


# --- find_delimiters -------------------------------------------------------

def test_find_delimiters():
    assert find_delimiters("a\\\\b\\\\c", '\\\\') == [1, 4]      # multiple occurrences
    assert find_delimiters("abc", '\\\\') == []                  # none
    assert find_delimiters("", '\\\\') == []                     # empty string
    assert find_delimiters("\\\\\\\\", '\\\\') == [0, 2]         # adjacent (non-overlapping)
    assert find_delimiters("xx", 'x') == [0, 1]                  # single-char delim


# --- registry.md worked examples -------------------------------------------
# NOTE: The example shortcut dict in registry.md (lines 19-21) defines its
# values WITHOUT a trailing backslash (e.g. "Windows\\CurrentVersion"), whereas
# the real registry_shortcuts values DO end in "\\". Because the expansion
# algorithm consumes the "\\" delimiter, a trailing backslash in the value is
# what supplies the separator to the following segment. We therefore assert the
# expansions the algorithm ACTUALLY produces for the documented dict, and call
# out where they diverge from registry.md's printed expected output.
# (Discrepancy reported separately; tests do not encode the doc's wrong output.)

DOC_SHORTCUTS = {
    "_$_MS_PATH_":    "SOFTWARE\\Microsoft",
    "_$CURRENT_WIN_": "Windows\\CurrentVersion",
    "_$APPX-APPS_":   "Appx\\AppxAllUserStore\\Applications",
}


def test_doc_example_1():
    # registry.md uses identifier "_$MS_PATH_" but the dict key is "_$_MS_PATH_"
    # (doc typo); we use the matching key. The algorithm also drops the separator
    # ("MicrosoftWindows") because the doc value has no trailing "\\" - same
    # reported bug as example 2. Asserting the actual algorithm output.
    src = "_$_MS_PATH_\\\\Windows\\CurentVersion\\"
    assert expand_shortcuts(src, DOC_SHORTCUTS) == "SOFTWARE\\MicrosoftWindows\\CurentVersion\\"


def test_doc_example_2():
    # Algorithm output lacks the separator the doc shows (CurrentVersion\Appx),
    # because the doc dict value has no trailing "\\". This is the reported bug.
    src = "SOFTWARE\\Microsoft\\_$CURRENT_WIN_\\\\Appx"
    assert expand_shortcuts(src, DOC_SHORTCUTS) == "SOFTWARE\\Microsoft\\Windows\\CurrentVersionAppx"


def test_doc_example_3():
    # This one reproduces the documented expansion exactly (tail is empty).
    src = "SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\_$APPX-APPS_\\\\"
    assert expand_shortcuts(src, DOC_SHORTCUTS) == \
        "SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Appx\\AppxAllUserStore\\Applications"


# --- real constants --------------------------------------------------------

def test_pkg_keys_appx():
    assert extract_path(_PKG_KEYS_APPX) == \
        ("SOFTWARE", "Microsoft\\Windows\\CurrentVersion\\Appx\\AppxAllUserStore\\Applications")


def test_pkg_keys_hkcu():
    assert extract_path(_PKG_KEYS_HKCU) == \
        ("NTUSER", "Software\\Classes\\Local Settings\\Software\\Microsoft\\Windows"
                   "\\CurrentVersion\\AppModel\\Repository\\Packages")


def test_pkg_keys_hklm():
    assert extract_path(_PKG_KEYS_HKLM) == \
        ("SOFTWARE", "Classes\\Local Settings\\Software\\Microsoft\\Windows"
                     "\\CurrentVersion\\AppModel\\Repository\\Packages")


# --- plain / edge cases ----------------------------------------------------

def test_plain_path_no_shortcut():
    assert extract_path("SOFTWARE\\Policies\\Microsoft") == ("SOFTWARE", "Policies\\Microsoft")


def test_bare_hive_name():
    assert extract_path("SOFTWARE") == ("SOFTWARE", None)


def test_default_shortcuts_param():
    # extract_path defaults to the module's registry_shortcuts.
    assert "_$WinCurrent_" in registry_shortcuts
    assert extract_path("SYSTEM\\Setup\\LabConfig") == ("SYSTEM", "Setup\\LabConfig")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("ALL PASS")
