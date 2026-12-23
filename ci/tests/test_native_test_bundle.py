"""Exercise the handoff between a Bazel build directory and a test runner."""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from unittest import mock


SPEC = importlib.util.spec_from_file_location(
    "native_test_bundle", Path(__file__).resolve().parents[1] / "native_test_bundle.py")
bundle = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bundle)


class NativeTestBundleTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.build = self.root / "build"
        self.runfiles = self.build / "bazel-out" / "probe.runfiles"
        self.cwd = self.runfiles / "_main"
        self.cwd.mkdir(parents=True)
        self.captured = self.root / "captured"
        self.captured.mkdir()
        self.archive = self.root / "tests.tar"
        self.results = self.root / "results"
        self.identity = {"revision": "build revision", "module": "test fixture", "target_architecture": "arm64"}
        self.label = "//:probe"
        self.launcher = self.root / "test-setup.sh"
        self.launcher.write_text('printf "%s\\n" launcher > "$TEST_TMPDIR/launcher-ran"\nexec "$@"\n')

        binary = self.build / "probe"
        binary.write_text('''#!/bin/sh
set -eu
test "$1" = "first argument"
test "$2" = "$TEST_SRCDIR/_main/input.txt"
test "$(cat "$2")" = "from build runner"
test "$(cat "$TEST_TMPDIR/launcher-ran")" = launcher
test "$FIXTURE_DECLARED" = "declared by Bazel"
test "$FIXTURE_INHERITED" = "from executing runner"
test -L ./probe
ln -L "$2" "$TEST_TMPDIR/hardlinked-input"
test "$2" -ef "$TEST_TMPDIR/hardlinked-input"
echo "executed the transferred test"
exit "$3"
''')
        binary.chmod(0o755)
        data = self.build / "input.txt"
        data.write_text("from build runner\n")
        (self.cwd / "probe").symlink_to(binary)
        (self.cwd / "input.txt").symlink_to(data)

    def export(self, exit_code="0", labels=None, mappings=()):
        env = {"TEST_TARGET": self.label, "TEST_SRCDIR": str(self.runfiles), "TEST_WORKSPACE": "_main",
               "TEST_TIMEOUT": "10", "PATH": "/build-only/bin", "GITHUB_TOKEN": "do not transfer",
               "FIXTURE_DECLARED": "declared by Bazel", "FIXTURE_INHERITED": "from build runner"}
        previous = Path.cwd()
        try:
            os.chdir(self.cwd)
            with mock.patch.dict(os.environ, env, clear=True):
                bundle.capture(self.captured, ["./probe", "first argument", str(self.cwd / "input.txt"), exit_code],
                               {self.label: {"declared": ["FIXTURE_DECLARED"], "inherited": ["FIXTURE_INHERITED"]}})
        finally:
            os.chdir(previous)

        staging = self.root / "staging"
        bundle.package(staging, self.captured, [self.build], mappings, self.identity,
                       labels or [self.label], lambda label: label, self.launcher)
        with tarfile.open(self.archive, "w") as archive:
            archive.add(staging, arcname=".")
        # The test runner cannot accidentally fall back to files on the build side.
        shutil.rmtree(self.build)
        shutil.rmtree(staging)

    def execute(self, checksum, identity=None):
        with mock.patch.dict(os.environ, {"FIXTURE_INHERITED": "from executing runner"}):
            bundle.run(self.archive, checksum, self.results, identity or self.identity, [self.label],
                       verify_python=self.fail)

    def test_relocated_test_runs_with_its_arguments_and_linked_runfiles(self):
        built_digest = bundle.digest(self.build / "probe")
        self.export()
        self.execute(bundle.digest(self.archive))
        report = json.loads((self.results / "validation.json").read_text())
        self.assertTrue(report["passed"])
        self.assertEqual([(result["target"], result["exit_code"]) for result in report["tests"]], [(self.label, 0)])
        self.assertEqual(report["tests"][0]["executable_sha256"], built_digest)
        self.assertIn("executed the transferred test", (self.results / report["tests"][0]["log"]).read_text())
        with tarfile.open(self.archive) as archive:
            manifest = archive.extractfile("./manifest.json").read()
        self.assertNotIn(b"do not transfer", manifest)
        self.assertNotIn(b"/build-only/bin", manifest)
        self.assertNotIn(b'"FIXTURE_INHERITED": "from build runner"', manifest)

    def test_runtime_directory_uses_the_targets_architecture_specific_files(self):
        amd64 = self.build / "host-python"
        arm64 = self.build / "target-python"
        runtime_repository = "rules_python+fixture+x86_64-unknown-linux-gnu"
        runtime_runfiles = self.runfiles / runtime_repository
        for directory in (amd64, arm64, runtime_runfiles):
            directory.mkdir()
        host_module = amd64 / "_ssl.cpython-311-x86_64-linux-gnu.so"
        target_module = arm64 / "_ssl.cpython-311-aarch64-linux-gnu.so"
        host_module.write_bytes(b"host fixture, never needed by the ARM process")
        target_module.write_bytes(b"target fixture")
        (runtime_runfiles / host_module.name).symlink_to(host_module)
        self.export(mappings=[{"destination": str(amd64), "source": str(arm64),
                               "native_repository": runtime_repository, "native": {}}])
        restored = self.root / "restored"
        with tarfile.open(self.archive) as archive:
            archive.extractall(restored, filter="data")
        runtime = bundle.mirrored_path(restored / "files", runtime_runfiles)
        self.assertEqual((runtime / target_module.name).read_bytes(), b"target fixture")
        self.assertFalse((runtime / host_module.name).exists())

    def test_build_tool_python_runs_the_targets_interpreter(self):
        amd64 = self.build / "host-python"
        arm64 = self.build / "target-python"
        tools = self.build / "exec-bin" / bundle.BUILD_TOOL_RUNTIME
        for directory in (amd64, arm64 / "bin", tools / "bin"):
            directory.mkdir(parents=True)
        python = arm64 / "bin/python3"
        python.write_text('#!/bin/sh\nprintf "target:%s\\n" "$@"\n')
        python.chmod(0o755)
        (tools / "toolchain.json").write_text("{}")
        for name in ("python3", "patch"):
            (tools / "bin" / name).write_bytes(b"host fixture, never needed by the ARM process")
        (self.runfiles / tools.name).symlink_to(tools)
        self.export(mappings=[{"destination": str(amd64), "source": str(arm64),
                               "native_repository": "host-python", "native": {}}])
        restored = self.root / "restored"
        with tarfile.open(self.archive) as archive:
            archive.extractall(restored, filter="data")
        runtime = bundle.mirrored_path(restored / "files", self.runfiles / tools.name).resolve()
        self.assertEqual(subprocess.check_output([runtime / "bin/python3", "one argument"], text=True),
                         "target:one argument\n")
        self.assertTrue((runtime / "toolchain.json").is_file())
        self.assertFalse((runtime / "bin/patch").exists())

    def test_native_process_failure_makes_validation_fail(self):
        self.export(exit_code="19")
        with self.assertRaisesRegex(ValueError, "native test invocations failed"):
            self.execute(bundle.digest(self.archive))
        report = json.loads((self.results / "validation.json").read_text())
        self.assertFalse(report["passed"])
        self.assertEqual(report["tests"][0]["exit_code"], 19)

    def test_rejects_an_incomplete_test_set(self):
        with self.assertRaisesRegex(ValueError, "missing.*//:required"):
            self.export(labels=[self.label, "//:required"])

    def test_rejects_runfiles_that_point_into_the_build_hosts_private_files(self):
        private = self.root / "private.txt"
        private.write_text("private fixture\n")
        (self.cwd / "private.txt").symlink_to(private)
        with self.assertRaisesRegex(ValueError, "outside Bazel's working directories"):
            self.export()
        self.assertFalse(self.archive.exists())

    def test_rejects_the_wrong_digest_or_revision_before_running(self):
        self.export()
        with self.assertRaisesRegex(ValueError, "cross-build digest"):
            self.execute("0" * 64)
        with self.assertRaisesRegex(ValueError, "different registry build"):
            self.execute(bundle.digest(self.archive), {**self.identity, "revision": "other revision"})
        self.assertFalse((self.results / "test-001").exists())


if __name__ == "__main__":
    unittest.main()
