#!/usr/bin/env python3
import logging
import os
import shutil

import wimlib  # python-wimlib

from wimlib import file as wimfile
from wimlib.compression import set_default_compression_level
from wimlib.compression import COMPRESSION_TYPE_LZMS

import tiny_configurer as configurer
import wimflow
from utils import YN_CHECK, validated_input, terminate

RELEASE = "2025-07-alpha"
BAD_INPUT_MSG = "%s; please try again."

# Mount-free pipeline: hives are edited offline (see wimflow); we never mount.


# Locate (or build) install.wim/boot.wim under source_media and stage a build
# workspace. Raises/terminates on missing images. Returns nothing.
def prepare_build(workspace, source_media, overwrite=False):
    # Get the media path if we don't have it yet.
    if not source_media:
        check = lambda p: None if not os.path.isdir(p) else p
        prompt = "Please enter path for Windows media: "
        source_media = validated_input(prompt, BAD_INPUT_MSG % "Invalid path", check)

    # Confirm before clobbering an existing workspace; only then remove it.
    if os.path.exists(workspace) and not overwrite:
        prompt = f"{workspace} exists. Overwrite [y/N]? "
        result = validated_input(prompt, BAD_INPUT_MSG % "Answer 'Y' or 'N'", YN_CHECK)
        if not (result.upper() == 'Y'):
            terminate(f"Directory {workspace} is not empty; aborting.")

    if os.path.exists(workspace):
        shutil.rmtree(workspace)

    logging.info(f"Searching for install files in {source_media}...")
    boot_image_path = os.path.join(source_media, "sources/boot.wim")
    image_path = os.path.join(source_media, "sources/install.wim")
    esd_path = os.path.join(source_media, "sources/install.esd")

    # Error cases - no boot images and/or no installation images.
    if not os.path.isfile(boot_image_path):
        terminate("No boot images found; terminating.")

    if not os.path.isfile(image_path) and not os.path.isfile(esd_path):
        terminate("No installation images found; terminating.")

    # Copy installation media (excluding install.esd) into the workspace.
    logging.info("Copying Windows installation media...")
    copy_filter = shutil.ignore_patterns('install.esd')
    shutil.copytree(source_media, workspace, dirs_exist_ok=True, ignore=copy_filter)
    logging.info("Copy complete!\n")

    # If there's no WIM but there is an ESD file, attempt conversion (best-effort,
    # secondary path). The converted WIM lands in the workspace's sources dir.
    staged_wim = os.path.join(workspace, "sources/install.wim")
    if not os.path.isfile(image_path) and os.path.isfile(esd_path):
        logging.info("Converting installation ESD into WIM; this may take a while...")
        logging.info('NOTE: unable to check integrity (not implemented).')
        target_wim = wimfile.WimFile(os.path.join(workspace, "sources/install2.wim"))
        esd_file = wimfile.WimFile.from_file(esd_path)
        esd_file.set_output_compression_type(COMPRESSION_TYPE_LZMS)
        esd_file.images[1].export_image(target_wim)
        target_wim.write()
        os.replace(os.path.join(workspace, "sources/install2.wim"), staged_wim)
        logging.info("Conversion successful.\n")


# Testable core: drive the mount-free pipeline over the staged workspace.
# Resolves install.wim/boot.wim under prep_path/sources and runs process_wim for
# each image whose changeset group is non-empty. Skips (logging) any image with
# no changesets or a missing wim. Each image gets its own scratch subdir.
def build_images(prep_path, changesets, scratch_root, *, install_index=1, boot_index=2):
    changesets = changesets or {}
    sources = os.path.join(prep_path, "sources")

    jobs = [
        ("os_image", os.path.join(sources, "install.wim"), install_index),
        ("boot_image", os.path.join(sources, "boot.wim"), boot_index),
    ]

    results = []
    for group, wim_path, index in jobs:
        group_changes = list((changesets.get(group) or {}).values())

        if not group_changes:
            logging.info(f"No changesets for {group}; skipping.")
            continue

        if not os.path.isfile(wim_path):
            logging.info(f"No image for {group} ({wim_path}); skipping.")
            continue

        scratch = os.path.join(scratch_root, group)
        os.makedirs(scratch, exist_ok=True)
        logging.info(f"Applying {len(group_changes)} changeset(s) to {wim_path} (index {index})...")
        results.append(wimflow.process_wim(wim_path, index, group_changes, scratch))

    return results


def main():
    # Load all configuration values (runtime and file-based).
    runtime, config = configurer.initialize()
    set_default_compression_level(COMPRESSION_TYPE_LZMS, 100)
    wimlib.set_error_printing(True)

    logging.info(f"Welcome to the tiny11 image creator! (Release: {RELEASE}).")

    # Set up the build directory (if not provided).
    if not runtime.build_path:
        runtime.build_path = os.path.join(os.environ.get('TMPDIR', '/tmp/'), "tiny11")

    logging.info(f"Buildpath / workspace set to {runtime.build_path}.")
    os.makedirs(prep_path := os.path.join(runtime.build_path, "prep"), exist_ok=True)
    prepare_build(prep_path, runtime.media_path, runtime.yes)

    # Choose the base (install) image index.
    install_wim = os.path.join(prep_path, "sources/install.wim")
    wim_file = wimfile.WimFile.from_file(install_wim)

    if runtime.yes:
        img_index = 1  # Automated: default to the first image.
    else:
        logging.info("Image Records\n-------------")
        logging.info(wim_file.images.get_listing())
        check = lambda k: int(k) if k.isdigit() and int(k) in wim_file.images.keys() else None
        prompt = "Select a base image: "
        img_index = validated_input(prompt, BAD_INPUT_MSG % "Invalid index", check)

    # Drive the mount-free pipeline over both images.
    scratch_root = os.path.join(runtime.build_path, "scratch")
    os.makedirs(scratch_root, exist_ok=True)
    build_images(prep_path, runtime.changesets, scratch_root, install_index=img_index)

    logging.info("Image build complete.")

    # TODO: copy autounattend.xml into the workspace for OOBE/MS-account bypass
    #   (was: Copy-Item autounattend.xml -> <prep>\autounattend.xml). The oobe
    #   changeset already references it via copy_path (PARKED in the WIM flow).

    # TODO: build the bootable ISO from the staged workspace. PARKED on Linux:
    #   the Windows oscdimg.exe path does not apply and xorriso is NOT installed
    #   here, so ISO creation is intentionally not implemented.

    # Best-effort cleanup of the scratch tree.
    try:
        shutil.rmtree(scratch_root)
    except OSError as e:
        logging.warning(f"Cleanup of {scratch_root} failed: {e}")

    logging.info("Creation completed!")


if __name__ == "__main__":
    main()
