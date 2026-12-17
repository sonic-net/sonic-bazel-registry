# SONiC build infrastructure 0.0.47

This release uses [sonic-net/sonic-build-infra at `84fb39b2`](https://github.com/sonic-net/sonic-build-infra/commit/84fb39b27be2aeaf9555edaf31360decf599afa9). [Source changes since 0.0.46](https://github.com/sonic-net/sonic-build-infra/compare/be56281eb6c0a868f663ca0167e12c95d014e108...84fb39b27be2aeaf9555edaf31360decf599afa9):

- `site_packages` reads its requirements from a file (`requires_file`), as `py_wheel` does ([sonic-build-infra #42](https://github.com/sonic-net/sonic-build-infra/pull/42)). sonic-buildimage uses it to write each wheel's runtime requirements once.
- Renovate updates, including security updates, to the shared Rust crate set in `rust/deps`: dashmap 6.2.1, file-rotate 0.9.0, human-panic 2.0.8, regex 1.13.2, signal-hook 0.3.18, sysinfo 0.40.5, uuid 1.29.3, injectorpp `eaf60983`, and `Cargo.lock` updates. Consumers of these crates build with the new versions.
- click 8.5.1 in the repository's Python tool lock, and GitHub Actions updates.

`MODULE.bazel` is the same as 0.0.46 apart from the version, so consumers resolve the same dependencies. The registry patches, overlay and presubmit checks are those of 0.0.46.
