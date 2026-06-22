import logging

from registry import (
    dword, qword, sz, expand_sz, multi_sz, binary, none,
    _PKG_KEYS_APPX, _PKG_KEYS_HKCU, _PKG_KEYS_HKLM,
)

# Changeset engine: apply ONE changeset to ONE image. This step wires only the
# REGISTRY half onto the new registry layer (Steps 1-5). File-op / WIM / callable
# branches are parked on the mount-free WIM-flow thread (see _TODO_wim_flow).

# Map the changeset `type` strings to the registry value constructors.
# `none` takes no value; everything else takes the plain Python value.
_TYPE_CTORS = {
    "dword": dword,
    "qword": qword,
    "sz": sz,
    "expand_sz": expand_sz,
    "multi_sz": multi_sz,
    "binary": binary,
    "none": none,
}


# Apply a changeset's `registry` section against an open Registry.
# reg_changes is the dict under `registry:`; three optional keys:
#   update      -> list of {path, name, type, value} dicts
#   delete      -> list of key-path strings (shortcuts allowed)
#   unprovision -> list of appx package-name prefixes
def apply_registry_changes(reg_changes, registry):
    # Additions / updates: typed value at path\name.
    for entry in reg_changes.get("update") or []:
        ctor = _TYPE_CTORS.get(entry["type"])
        if ctor is None:
            raise ValueError("unknown registry type: %r" % (entry["type"],))
        # `none` carries no value; all others take the plain Python value.
        value = ctor() if entry["type"] == "none" else ctor(entry["value"])
        registry.set(entry["path"], entry["name"], value)

    # Deletes: tolerate already-absent keys so debloat stays idempotent.
    for path in reg_changes.get("delete") or []:
        _delete_tolerant(registry, path)

    # Unprovision (policy: prefix-match package list -> keys) lives here, not in
    # the registry layer.
    if reg_changes.get("unprovision"):
        unprovision(registry, reg_changes["unprovision"])


# Delete a key, tolerating absence (KeyError). Idempotent debloat helper.
def _delete_tolerant(registry, path):
    try:
        registry.delete(path)
    except KeyError:
        logging.info("registry delete: key already absent, skipping: %s", path)


# Unprovision appx packages by package-name prefix. POLICY (not registry layer):
# enumerate provisioned packages, prefix-match, then delete each target's key
# under all three package locations. Generic op-shape; no hardcoded packages.
def unprovision(registry, prefixes):
    # A missing provisioned-packages key means there's nothing to unprovision.
    try:
        provisioned = registry.subkeys(_PKG_KEYS_APPX)
    except KeyError:
        logging.info("unprovision: no provisioned-packages key present; skipping.")
        return
    # A package is "Name_publisherhash"; match on the pre-underscore name.
    targets = [
        name for name in provisioned
        if "_" in name and name.split("_")[0] in prefixes
    ]

    for target in targets:
        for base in (_PKG_KEYS_APPX, _PKG_KEYS_HKCU, _PKG_KEYS_HKLM):
            _delete_tolerant(registry, base + "\\" + target)


# libwimlib delete flags (from wimlib.h; the fork doesn't export them).
# RECURSIVE is REQUIRED to delete a directory — plain delete_path on a dir errors
# with WIMLIB_ERR_IS_DIRECTORY. Most changeset delete_path targets are dirs, so we
# always pass RECURSIVE (harmless on a plain file). A missing path still raises
# WIMLIB_ERR_PATH_DOES_NOT_EXIST, which the tolerant helper swallows.
_DELETE_FLAG_RECURSIVE = 0x00000002


# Convert a changeset file path (backslash or forward-slash, relative) into an
# absolute, forward-slash WIM image path: "Bloat\\x" -> "/Bloat/x".
def _image_path(p):
    return ("/" + p.replace("\\", "/")).encode()


# Delete an image path (recursively), tolerating absence (WimException) for idempotency.
def _delete_path_tolerant(image, path_bytes):
    import wimlib  # lazy: keep execution.py importable without libwimlib.
    try:
        image.delete_path(path_bytes, _DELETE_FLAG_RECURSIVE)
    except wimlib.WimException:
        logging.info("image delete: path already absent, skipping: %s", path_bytes)


# Thin orchestrator: apply one changeset's sections to one image.
# The registry section is always wired. File ops (delete_path / copy_path) run
# only when an `image` is given (the mount-free WIM flow); callers without an
# image still get the registry half.
def apply_changeset(changes, registry, image=None):
    if "registry" in changes:
        apply_registry_changes(changes["registry"], registry)

    # File ops are image-level (mount-free WIM flow): need an open Image to act on.
    if image is not None:
        # delete_path: remove each rel path from the image; tolerate already-absent.
        for p in changes.get("delete_path") or []:
            _delete_path_tolerant(image, _image_path(p))

        # copy_path: add each [src, dest] tree from the local FS into the image.
        for src, dest in changes.get("copy_path") or []:
            image.add_tree(src.encode(), _image_path(dest), 0)

    # _TODO_wim_flow: the `callable:` escape hatch (special_calls / variable
    # lookup, format [module, name]) depends on thread 3 (special_calls). Parked.
    #   if "callable" in changes: execute_special_function(...)

    # TODO: "dependents" seam — design pending.
