# bitarray 2.8.5.sonic.1

Builds upstream bitarray 2.8.5 at commit
[`5ce583bb5003fef6b960cf7935472f89b9f1e10f`](https://github.com/ilanschnell/bitarray/tree/5ce583bb5003fef6b960cf7935472f89b9f1e10f)
to match SONiC config-engine's `bitarray==2.8.5` runtime requirement.
The source archive has SHA256
`2a08bd01bfa1f5e24c0c05d55722f52e047aa13fe378dea63b1aa773c7a01ab8`.
No upstream source patch or pip wheel is used.

This release retains the native build and packaging contract of
`2.8.1.sonic.3`: both C extensions are compiled with Bazel and CPython 3.13
headers for ordinary CPython on AMD64 Linux with glibc.

Use `@bitarray//:pkg` as a Python dependency, `@bitarray//:whl` for the
`bitarray-2.8.5-cp313-cp313-linux_x86_64.whl` wheel, and
`@bitarray//:bitarray.runtime` for a direct installation TAR with matching
`PythonRuntimeInfo`. The wheel and TAR share their source files, compiled
extensions and metadata declaration. The direct TAR does not build or unpack
the wheel.

The package includes upstream Python files, typing files, headers, pickle
fixtures, tests and the upstream license. Metadata is Core Metadata 2.4;
regular files, including the native extensions, have mode 0644.

Registry CI runs both complete upstream test modules from the source
target, the installed wheel and the installed direct TAR. The wheel contract
checks the actual 2.8.5 source-file hashes, metadata, native ABI, license, modes
and RECORD. The previous published module remains unchanged.
