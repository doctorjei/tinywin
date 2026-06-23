# Tests for the xorriso ISO build (isobuild.build_iso).
# Run: python3 test_isobuild.py     (plain asserts; no pytest)
#
# Builds a synthetic Windows-media tree (dummy boot images + install.wim), makes
# a real ISO with xorriso, and verifies the dual El Torito boot catalog (BIOS +
# UEFI) and contents via `xorriso -report_el_torito` / `-find`. Also covers
# case-insensitive boot-file discovery, the missing-boot-image error, and
# dry-run. SKIPS cleanly (still ALL PASS) if xorriso is not installed.

import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
# Make the python-wimlib fork importable (it lives beside the project).
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "python-wimlib")))

import isobuild


def _make_tree(root, *, bios_rel="boot/etfsboot.com",
               uefi_rel="efi/microsoft/boot/efisys.bin", with_uefi=True):
    src = os.path.join(root, "src")
    def _write(rel, n):
        path = os.path.join(src, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(os.urandom(n))
    _write(bios_rel, 2048)
    if with_uefi:
        _write(uefi_rel, 2048)
    _write("sources/install.wim", 4096)
    _write("setup.exe", 16)
    return src


def _xorriso_report(iso):
    out = subprocess.run(["xorriso", "-indev", iso, "-report_el_torito", "plain"],
                         capture_output=True, text=True)
    return out.stdout + out.stderr


def _xorriso_find(iso):
    out = subprocess.run(["xorriso", "-indev", iso, "-find", "/"],
                         capture_output=True, text=True)
    return out.stdout + out.stderr


def test_build_and_boot_catalog():
    with tempfile.TemporaryDirectory() as d:
        src = _make_tree(d)
        iso = os.path.join(d, "out.iso")
        cmd = isobuild.build_iso(src, iso)

        assert os.path.isfile(iso) and os.path.getsize(iso) > 0, "ISO not produced"

        report = _xorriso_report(iso)
        # Dual El Torito catalog: one BIOS entry and one UEFI entry.
        assert "BIOS" in report, f"no BIOS boot entry:\n{report}"
        assert "UEFI" in report, f"no UEFI boot entry:\n{report}"
        assert "etfsboot.com" in report, f"BIOS image path missing:\n{report}"
        assert "efisys.bin" in report, f"UEFI image path missing:\n{report}"

        listing = _xorriso_find(iso)
        assert "/sources/install.wim" in listing, f"install.wim missing:\n{listing}"
        assert "/setup.exe" in listing, f"setup.exe missing:\n{listing}"
        # The emitted command carries iso-level 3 and both boot images.
        assert "-iso-level" in cmd and "3" in cmd
        assert "-eltorito-alt-boot" in cmd


def test_case_insensitive_boot_discovery():
    # Extracted media may use upper-case names; discovery must still find them.
    with tempfile.TemporaryDirectory() as d:
        src = _make_tree(d, bios_rel="BOOT/ETFSBOOT.COM",
                         uefi_rel="EFI/Microsoft/Boot/EFISYS.BIN")
        iso = os.path.join(d, "out.iso")
        isobuild.build_iso(src, iso)
        report = _xorriso_report(iso)
        assert "BIOS" in report and "UEFI" in report, f"boot entries missing:\n{report}"


def test_missing_boot_image_raises():
    with tempfile.TemporaryDirectory() as d:
        src = _make_tree(d, with_uefi=False)  # no efisys.bin
        iso = os.path.join(d, "out.iso")
        try:
            isobuild.build_iso(src, iso)
        except isobuild.IsoBuildError as e:
            assert "efisys.bin" in str(e), f"unexpected error text: {e}"
        else:
            assert False, "expected IsoBuildError for missing UEFI boot image"
        assert not os.path.exists(iso), "no ISO should be produced on error"


def test_dry_run_touches_nothing():
    with tempfile.TemporaryDirectory() as d:
        src = _make_tree(d)
        iso = os.path.join(d, "out.iso")
        cmd = isobuild.build_iso(src, iso, dry_run=True)
        assert not os.path.exists(iso), "dry-run must not create the ISO"
        joined = " ".join(cmd)
        assert "xorriso" in joined and "etfsboot.com" in joined and "efisys.bin" in joined


if __name__ == "__main__":
    if shutil.which("xorriso") is None:
        print("SKIP: xorriso not installed")
        print("ALL PASS")
        sys.exit(0)
    test_build_and_boot_catalog()
    test_case_insensitive_boot_discovery()
    test_missing_boot_image_raises()
    test_dry_run_touches_nothing()
    print("ALL PASS")
