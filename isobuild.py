import logging
import os
import shutil
import subprocess

# Bootable-ISO build for Linux via xorriso (facade: a thin subprocess wrapper;
# no Python library produces a dual-boot Windows install ISO). This replaces the
# Windows-only oscdimg path from tiny11maker.ps1:467 —
#   oscdimg -m -o -u2 -udfver102
#     -bootdata:2#p0,e,b<src>\boot\etfsboot.com#pEF,e,b<src>\efi\microsoft\boot\efisys.bin
#     <src> tiny11.iso
# i.e. a dual El Torito catalog: a BIOS entry (etfsboot.com, no emulation) plus
# a UEFI entry (efisys.bin, no emulation), over ISO 9660 + UDF.
#
# The xorriso -as mkisofs equivalent we emit:
#   xorriso -as mkisofs -iso-level 3 [-volid VOLID]
#     -b <boot/etfsboot.com> -no-emul-boot -boot-load-size 8 -boot-info-table
#     -eltorito-alt-boot
#     -e <efi/microsoft/boot/efisys.bin> -no-emul-boot
#     -o <out.iso> <source_dir>
# Notes:
#   -iso-level 3  multi-extent files, so an install.wim >4 GiB fits (NOT
#                 -allow-limited-size, which would silently truncate it). This is
#                 what covers the large WIM in lieu of UDF.
#   -e            marks the second El Torito entry as the EFI-platform image.
# We do NOT emit oscdimg's UDF (-u2/-udfver102): xorriso's mkisofs emulation has
# no -udf option, and ISO 9660 level 3 (multi-extent) + Joliet/Rock-Ridge (on by
# default under -as mkisofs) boots Windows setup and carries the >4 GiB WIM.
# oscdimg's -m (ignore size cap) and -o (dedup) have no needed xorriso analog.

BIOS_BOOT_REL = "boot/etfsboot.com"
UEFI_BOOT_REL = "efi/microsoft/boot/efisys.bin"


class IsoBuildError(Exception):
    """Raised when the ISO cannot be built (missing tool, missing boot files,
    or a non-zero xorriso exit)."""


# Resolve a forward-slash relative path under base case-INSENSITIVELY, returning
# the actual on-disk relative path (forward slashes) or None. The Linux fs is
# case-sensitive but extracted Windows media varies (BOOT vs boot, EFISYS.BIN
# vs efisys.bin), so we walk the requested path segment by segment, matching
# each component without regard to case.
def _resolve_ci(base, rel):
    current = base
    parts = []
    for want in rel.split("/"):
        if not want:
            continue
        try:
            entries = os.listdir(current)
        except OSError:
            return None
        match = next((e for e in entries if e.lower() == want.lower()), None)
        if match is None:
            return None
        parts.append(match)
        current = os.path.join(current, match)
    return "/".join(parts)


# Build a bootable Windows install ISO from source_dir into output_iso.
# source_dir is the staged workspace (prep_path) holding the modified media tree.
# Raises IsoBuildError if xorriso is absent, either boot image is missing, or
# xorriso exits non-zero (stderr is surfaced). When dry_run, the command is
# logged and nothing is run or written; the planned argv is returned.
def build_iso(source_dir, output_iso, *, volid=None, dry_run=False):
    xorriso = shutil.which("xorriso")
    if not xorriso:
        raise IsoBuildError(
            "xorriso not found on PATH; install it (e.g. `apt install xorriso`) "
            "to build the ISO.")

    # Locate both boot images (case-insensitive); a Windows ISO must be bootable,
    # so a missing boot image is a hard error, never a silent non-bootable ISO.
    bios_rel = _resolve_ci(source_dir, BIOS_BOOT_REL)
    uefi_rel = _resolve_ci(source_dir, UEFI_BOOT_REL)
    missing = [r for r, p in ((BIOS_BOOT_REL, bios_rel), (UEFI_BOOT_REL, uefi_rel)) if p is None]
    if missing:
        raise IsoBuildError(
            f"boot image(s) not found under {source_dir}: {', '.join(missing)}; "
            "cannot build a bootable ISO.")

    cmd = [xorriso, "-as", "mkisofs", "-iso-level", "3"]
    if volid:
        cmd += ["-volid", volid]
    cmd += [
        "-b", bios_rel, "-no-emul-boot", "-boot-load-size", "8", "-boot-info-table",
        "-eltorito-alt-boot",
        "-e", uefi_rel, "-no-emul-boot",
        "-o", output_iso, source_dir,
    ]

    if dry_run:
        logging.info("DRY-RUN: would build ISO: %s", " ".join(cmd))
        return cmd

    logging.info("Building ISO with xorriso: %s", " ".join(cmd))
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise IsoBuildError(
            f"xorriso failed (exit {result.returncode}):\n{result.stderr}")
    logging.info("ISO created: %s", output_iso)
    return cmd
