# Test fixtures

## `minimal.hive`

A minimal, valid Windows registry hive (regf format), used by the registry-layer
and WIM-flow tests as a throwaway hive to edit. Tests copy it to a tempfile
before opening (hivex `commit()` writes in place), so the fixture is never
mutated.

Provenance: it is the `images/minimal` test hive from **libguestfs/hivex**
(<https://github.com/libguestfs/hivex>), which is licensed under LGPLv2.1.
Vendored here (8 KB) so the test suite is self-contained and offline.
