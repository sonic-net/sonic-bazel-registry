# Patch provenance

Upstream: hermeticbuild/rules_rs release 0.1.0, the BCR archive and checksum.

- 0001-bcr-module-version.patch: BCR's 0.1.0 version patch, unchanged, from
  https://bcr.bazel.build/modules/rules_rs/0.1.0/patches/module_dot_bazel_version.patch .
- 0002-sonic-module-version.patch: module version 0.1.0.sonic.1, no behavior change.
- 0003-path-dependency-workspace-inheritance.patch: a path dependency outside the root
  Cargo workspace (for example a crate of a submodule) reads `*.workspace = true`
  dependencies and package fields from its own workspace, the nearest `Cargo.toml` with
  `[workspace]` at or above it, as Cargo does. 0.1.0 failed with "no workspace section
  was found". Upstream: https://github.com/hermeticbuild/rules_rs/pull/422 .

`tests/integration` builds and tests such a path dependency.
