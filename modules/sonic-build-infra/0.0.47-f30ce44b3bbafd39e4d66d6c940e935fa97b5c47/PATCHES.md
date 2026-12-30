# Registry patches

The five patches are those of 0.0.46, regenerated against this source. Their changed lines are unchanged.

- Apply the published version to the module declaration.
- Expose the existing kernel cross-runtime interfaces to the registry checks.
- Use the identical WPA manual inputs from the official SONiC repository.
- Select the official rules_go 0.65.0.sonic.3 for standalone consumers.
- Select rules_distroless 0.9.4.sonic.27, whose APT tool lock comes from upstream SONiC.
