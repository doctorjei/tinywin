import importlib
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


# Resolve and invoke a changeset `callable:` escape-hatch spec against an image.
#
# `spec` is the documented [module, name] pair, e.g. ["special_calls", "remove_edge"].
# We first try to resolve it as an importable module + attribute. The import is
# LAZY (importlib.import_module, done HERE rather than a top-level
# `import special_calls`) precisely because special_calls imports execution at
# module top: a top-level import here would close the cycle and break loading.
#
# Documented "variable-lookup fallback": if the [module, name] cannot be resolved
# as an importable module + attribute, fall back to looking `name` up in a
# caller-provided `namespace` mapping (e.g. a globals() dict). This keeps the hook
# usable for callers that register functions dynamically rather than via an
# importable module. The fallback is intentionally minimal.
#
# The resolved function is called as fn(image); callables act on the image.
def _call_special(spec, image, namespace=None):
    module_name, name = spec
    fn = None
    try:
        module = importlib.import_module(module_name)
        fn = getattr(module, name)
    except (ImportError, AttributeError):
        # Variable-lookup fallback: resolve `name` from the caller's namespace.
        if namespace is not None and name in namespace:
            fn = namespace[name]
    if fn is None:
        raise ValueError(
            "callable spec could not be resolved: %r (module/attr import failed "
            "and no matching name in namespace)" % (spec,))
    return fn(image)


# Recognize and validate the (tinywin-invented) `dependents:` extension seam.
#
# CONTRACT (reserved for future use): `dependents` is a tinywin extension with NO
# PowerShell analog. It is a DEFINED-but-currently-INERT seam: this handler only
# recognizes the section and validates its shape minimally; it deliberately does
# NOT execute any behavior. The intended future semantics (e.g. expressing that a
# changeset pulls in other changesets) are reserved and not yet designed, so we
# do not guess them here. Treating it as a validated no-op turns a dangling TODO
# into a stable, forward-compatible seam.
#
# Accepted shapes (minimal validation): null/absent (nothing to do), or a list.
def _handle_dependents(dependents):
    if dependents is None:
        return
    if not isinstance(dependents, list):
        raise ValueError(
            "dependents must be a list (or null); got %r" % (type(dependents).__name__,))
    logging.info(
        "changeset 'dependents' seam present (%d entr%s); defined-but-inert "
        "extension reserved for future use, taking no action.",
        len(dependents), "y" if len(dependents) == 1 else "ies")


# Dry-run preview: LOG every intended op of one changeset WITHOUT touching
# anything (no hivex/wimlib imports, no WIM open, no hive extract). This is the
# dependency-light counterpart to apply_changeset: it lets `--dry-run` produce a
# faithful op-by-op preview even when libwimlib/hivex are unavailable.
def plan_changeset(changes):
    reg = changes.get("registry") or {}

    for entry in reg.get("update") or []:
        logging.info(
            "DRY-RUN: registry update path=%r name=%r type=%r value=%r",
            entry.get("path"), entry.get("name"), entry.get("type"), entry.get("value"))

    for path in reg.get("delete") or []:
        logging.info("DRY-RUN: registry delete key=%r", path)

    # Unprovision targets are PREFIXES resolved against the live image at apply
    # time; with nothing to open we can only log the declared prefixes.
    for prefix in reg.get("unprovision") or []:
        logging.info("DRY-RUN: registry unprovision prefix=%r", prefix)

    for p in changes.get("delete_path") or []:
        logging.info("DRY-RUN: delete_path path=%r", p)

    for pair in changes.get("copy_path") or []:
        logging.info("DRY-RUN: copy_path src=%r dest=%r", pair[0], pair[1])

    if "callable" in changes:
        spec = changes["callable"]
        logging.info("DRY-RUN: callable module=%r name=%r", spec[0], spec[1])

    if changes.get("dependents") is not None:
        logging.info("DRY-RUN: dependents present (%r)", changes["dependents"])


# Thin orchestrator: apply one changeset's sections to one image.
# The registry section is always wired. File ops (delete_path / copy_path) and
# the callable escape hatch run only when an `image` is given (the mount-free WIM
# flow); callers without an image still get the registry half.
def apply_changeset(changes, registry, image=None, *, namespace=None):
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

        # callable: escape hatch ([module, name]); image-level, so only when an
        # image is present. Registry-only callers skip this quietly: callables
        # act on the image and have nothing to do without one.
        if "callable" in changes:
            _call_special(changes["callable"], image, namespace=namespace)

    # dependents: defined-but-inert extension seam (validated no-op). Recognized
    # regardless of image presence so shape errors surface for any caller.
    if "dependents" in changes:
        _handle_dependents(changes["dependents"])
