"""Changeset `callable:` escape-hatch functions (mount-free WIM model).

These are wired into the changeset `callable` hook in execution.apply_changeset:
a changeset's `callable: [module, name]` (e.g. ["special_calls", "remove_edge"])
is resolved LAZILY via importlib and invoked as fn(image). Because this module
imports `execution` at top level, execution must NOT import this module at top
level (it would close the import cycle); execution._call_special does the import
lazily instead.

Functions here take an open wimlib `image` and act via image.delete_path /
iterate_dir_tree, using execution._DELETE_FLAG_RECURSIVE (REQUIRED to remove a
directory subtree).
"""
import logging

import execution

# wimlib iterate-dir-tree flag for immediate children only (not exposed by the
# fork): WIMLIB_ITERATE_DIR_TREE_FLAG_CHILDREN.
_ITERATE_CHILDREN = 0x00000002

# WIM XML "WINDOWS/ARCH" property value -> WinSxS component arch prefix.
# (0=x86, 5=arm, 9=amd64/x64, 12=arm64.) get_property returns bytes.
_ARCH_PREFIXES = {b"0": "x86", b"5": "arm", b"9": "amd64", b"12": "arm64"}

# Stable Edge-WebView WinSxS component identity (includes the public-key token).
_EDGE_WEBVIEW_COMPONENT = "microsoft-edge-webview_31bf3856ad364e35"


def remove_edge(image, mount_path=None):
    """Delete the architecture-specific Edge-WebView component directory(ies)
    from the image's WinSxS store.

    The PowerShell original removed `WinSxS\\<arch>_microsoft-edge-webview_*`
    with a wildcard. wimlib's delete_path takes EXACT paths, so we resolve the
    wildcard by enumerating WinSxS's immediate children and deleting each match
    recursively. Architecture comes from the image's WIM XML metadata; an image
    can carry more than one version of the component (each is removed).
    """
    arch_raw = image.get_property("WINDOWS/ARCH")
    prefix = _ARCH_PREFIXES.get(arch_raw)
    if prefix is None:
        logging.warning("remove_edge: unknown image architecture %r; skipping.", arch_raw)
        return

    target_prefix = f"{prefix}_{_EDGE_WEBVIEW_COMPONENT}".encode()

    # Collect first, then delete: don't mutate the tree mid-iteration.
    matches = []
    def _collect(dentry, _ctx):
        name = dentry.filename
        if name and name.startswith(target_prefix):
            matches.append(dentry.full_path)
        return 0

    image.iterate_dir_tree(b"/Windows/WinSxS", _ITERATE_CHILDREN, _collect)

    if not matches:
        logging.info("remove_edge: no %s* component found in WinSxS.", target_prefix.decode())
        return

    for path in matches:
        logging.info("remove_edge: deleting %s", path.decode(errors="replace"))
        image.delete_path(path, execution._DELETE_FLAG_RECURSIVE)
