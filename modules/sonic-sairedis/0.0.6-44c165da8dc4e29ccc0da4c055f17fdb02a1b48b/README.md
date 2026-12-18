# Register merged sonic-sairedis sources

Source: [sonic-net/sonic-sairedis@44c165da](https://github.com/sonic-net/sonic-sairedis/commit/44c165da8dc4e29ccc0da4c055f17fdb02a1b48b).

This entry uses the sonic-net master head on 2026-12-07. The source declares module version `0.0.6` and `sai 1.19.2.sonic.1`. Its `stub.pl` skips `executePonAction`, so the SAI 1.19.2 headers generate a stub that compiles against this interface.

The registry qualifies the version with the full source commit and keeps the explicit reproducible gzip toolchain registration from `0.0.5`.
