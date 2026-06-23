"""Changeset `callable:` escape-hatch functions (mount-free WIM model).

These are wired into the changeset `callable` hook in execution.apply_changeset:
a changeset's `callable: [module, name]` (e.g. ["special_calls", "remove_edge"])
is resolved LAZILY via importlib and invoked as fn(image). Because this module
imports `execution` at top level, execution must NOT import this module at top
level (it would close the import cycle); execution._call_special does the import
lazily instead.

Functions here take an open wimlib `image` and act via image.delete_path, using
execution._DELETE_FLAG_RECURSIVE (REQUIRED to remove a directory subtree).
"""
import logging

import execution


def remove_edge(image, mount_path=None):
    # Resolve the architecture-specific Edge WebView WinSxS component directory.
    architecture = image.architecture
    if architecture == 'x86_64' or architecture == 'amd64':
        architecture = 'x64'

    if not architecture:
        logging.warning("Architecture information not found.")
        return

    if architecture == 'x64':
        arch_paths = ["Windows/WinSxS/amd64_microsoft-edge-webview_31bf3856ad364e35*"]

    elif architecture == 'arm64':
        arch_paths = ["Windows/WinSxS/arm64_microsoft-edge-webview_31bf3856ad364e35*"]

    else:
        logging.warning(f"Unknown architecture: {architecture}")
        arch_paths = []

    # Remove each path from the image (recursive flag is required for dirs).
    for path in arch_paths:
        image.delete_path(path.encode(), execution._DELETE_FLAG_RECURSIVE)
