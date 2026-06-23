# Installing tinywin (Python port)

## Python dependencies

Install the pip-installable deps:

    pip install -r requirements.txt

These are `PyYAML` (changeset parsing), `hivex` (registry backend), and `cffi`
(needed by the WIM backend fork).

## System packages

- `python3-hivex` — on Debian/Ubuntu, installing the distro package
  (`sudo apt install python3-hivex`) is preferred over `pip install hivex`.
- The WIM tooling (libwimlib): `sudo apt install libwim-dev wimtools`.
- `xorriso` (`sudo apt install xorriso`) — builds the bootable output ISO
  (replaces the Windows-only `oscdimg`).

## python-wimlib fork (WIM backend)

The WIM backend is a vendored fork of `python-wimlib` that is **not on PyPI**.
It lives as a sibling checkout at `../python-wimlib` and must be importable on
`sys.path` at runtime. Either install it editable from the tinywin/ directory:

    pip install -e ../python-wimlib

or add it to `PYTHONPATH`:

    export PYTHONPATH=/path/to/python-wimlib

The `test_*.py` files self-insert this path, but normal runtime does not.
