"""Check the prepared APT views against the existing archive labels."""

load("@rules_distroless//apt:payload.bzl", "DebPayloadInfo")

def _prepared_payload_contract_test_impl(ctx):
    views = []
    for prepared, original in zip(ctx.attr.prepared, ctx.attr.original):
        entries = prepared[DebPayloadInfo].entries.to_list()
        expected = original[DefaultInfo].files.to_list()
        actual = [raw for raw, _, _ in entries]
        if not expected or actual != expected:
            fail("%s selected %s, expected %s" % (prepared.label, actual, expected))
        views.append([(tar, index) for _, tar, index in entries])
    for first, copied in [(views[0], views[1]), (views[2], views[3])]:
        if first != copied:
            fail("Dependency sets with the same packages must reuse the same TAR and index files")
    launcher = ctx.actions.declare_file(ctx.label.name + ".sh")
    ctx.actions.write(launcher, "#!/bin/sh\nexit 0\n", is_executable = True)
    return [DefaultInfo(executable = launcher)]

prepared_payload_contract_test = rule(
    implementation = _prepared_payload_contract_test_impl,
    test = True,
    attrs = {
        "original": attr.label_list(mandatory = True),
        "prepared": attr.label_list(mandatory = True, providers = [DebPayloadInfo]),
    },
)
