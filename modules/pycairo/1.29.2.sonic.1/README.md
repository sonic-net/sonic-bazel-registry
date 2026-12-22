# pycairo 1.29.2.sonic.1

Builds upstream pycairo 1.29.2 from its PyPI source archive
(SHA256 `3e69fff74fe64f5ba2dfa31f67c6bdf26413342574047437d2ac520d35e9a489`) to
match `sonic-host-services`' `pycairo==1.29.2` requirement. No upstream source
patch or pip wheel is used.

This release keeps the native build and packaging contract of `1.26.1.sonic.2`:
`_cairo` is compiled with Bazel against CPython 3.13 headers and Debian's
`libcairo2-dev`, for ordinary CPython on AMD64 Linux with glibc. Upstream 1.29.2
builds with meson-python and has no `setup.py`, so the compiler flags follow its
`meson.build` (no `-Winline`, no `-std=c99`) and the metadata follows its
`PKG-INFO` (Requires-Python `>=3.10`, no Home-page or classifiers).

Use `@pycairo//:pycairo.runtime` for the direct installation TAR. Registry CI
runs the upstream test suite against that installation. Upstream dropped its
hypothesis tests in 1.28, so the test lock holds only pytest. The previous
published module remains unchanged.
