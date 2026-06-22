import logging
import os

import registry
import execution

from wimlib.file import WimFile

# Mount-free WIM flow: edit Windows hives offline WITHOUT mounting the image.
# Only the few hive files ever touch disk uncompressed. The flow:
#   open WIM -> pick image -> extract just the needed hives to a scratch dir ->
#   Registry(scratch) + apply changesets (registry edits + file ops) -> commit ->
#   for each edited hive: delete_path(image) then add_tree(disk -> image) -> write().
# The hive extract/add-back BRACKET lives here; per-changeset registry+file
# application lives in execution.apply_changeset.


# Absolute, forward-slash image path for a hive name (e.g. "SOFTWARE" ->
# "/Windows/System32/config/SOFTWARE"). _hive_paths is root-relative.
def _hive_image_path(name):
    return ("/" + registry._hive_paths[name]).encode()


# Union of hive NAMES a list of changesets touches, so we extract only those.
# Sources: registry.update[].path, registry.delete[] (via extract_path), plus —
# if any changeset unprovisions — the three package-key locations' hives.
def hives_for_changesets(changesets):
    hives = set()
    unprovision_seen = False

    for cs in changesets:
        reg = cs.get("registry") or {}
        for entry in reg.get("update") or []:
            hives.add(registry.extract_path(entry["path"])[0])
        for path in reg.get("delete") or []:
            hives.add(registry.extract_path(path)[0])
        if reg.get("unprovision"):
            unprovision_seen = True

    # Unprovision deletes hit all three package-key locations; pull their hives.
    if unprovision_seen:
        for base in (registry._PKG_KEYS_APPX, registry._PKG_KEYS_HKCU, registry._PKG_KEYS_HKLM):
            hives.add(registry.extract_path(base)[0])

    return hives


# Apply changesets to ONE open image, mutating it in memory (caller writes).
# Extracts the needed hives to scratch_dir, edits them via the registry layer
# plus image file ops, then folds the edited hives back into the image.
def apply_changesets_to_image(image, changesets, scratch_dir):
    hives = hives_for_changesets(changesets)
    # rel = root-relative forward-slash hive path; also the on-disk layout under
    # scratch_dir (extract_paths preserves structure).
    rels = {name: registry._hive_paths[name] for name in hives}

    # 1. Extract just the needed hives, preserving their directory structure.
    for name in hives:
        image.extract_paths(scratch_dir.encode(), [_hive_image_path(name)], 0)

    # 2. Apply every changeset against a Registry rooted at scratch_dir.
    reg = registry.Registry(scratch_dir)
    try:
        for cs in changesets:
            execution.apply_changeset(cs, reg, image)
        reg.commit()
    finally:
        reg.close()

    # 3. Fold each edited hive back: delete the old image copy, add the new file.
    for name in hives:
        rel = rels[name]
        image_path = _hive_image_path(name)
        execution._delete_path_tolerant(image, image_path)
        disk_path = os.path.join(scratch_dir, rel)
        image.add_tree(disk_path.encode(), image_path, 0)


# Top-level entry: open a WIM file, apply changesets to one image, write in place.
# Thin wrapper tiny11maker (thread 3) will call. `recompress` is a documented
# no-op hook for now (would re-encode via export_image into a fresh WIM).
def process_wim(wim_path, image_index, changesets, scratch_dir, *, recompress=False):
    wim = WimFile.from_file(wim_path)
    image = wim.images[image_index]
    apply_changesets_to_image(image, changesets, scratch_dir)

    # TODO(recompress): re-encode by export_image into a new compressed WIM
    # instead of overwriting in place. Parked; overwrite preserves compression.
    if recompress:
        logging.info("recompress requested but not implemented; writing in place.")

    wim.write()  # wimlib_overwrite: in-place (the WIM was opened from a file).
    return {"wim": wim_path, "image": image_index, "hives": sorted(hives_for_changesets(changesets))}
