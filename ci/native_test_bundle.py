#!/usr/bin/env python3
"""Transfer Bazel test invocations and their runfiles to a native runner."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile


# sonic-build-infra's cc_test wrapper prepares the target's libraries with the
# Python in this execution-platform tool bundle.
BUILD_TOOL_RUNTIME = "foreign_runtime_amd64"


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2) + "\n")


def digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def capture(directory: Path, argv: list[str], environments: dict | None = None) -> None:
    """Receive the command from Bazel's own test setup without running it."""
    runfiles = Path(os.environ["TEST_SRCDIR"])
    cwd = Path.cwd()
    executable = Path(os.path.abspath(cwd / argv[0]))
    if not executable.is_relative_to(runfiles) or not executable.is_file():
        raise ValueError(f"Bazel's test entry point is outside its runfiles: {argv[0]}")
    target = os.environ["TEST_TARGET"]
    environment = environments[target] if environments is not None else {"declared": [], "inherited": []}
    # Export only inputs declared by this Bazel test. Inherited values are read
    # on the execution worker, so ambient build credentials cannot be exported.
    keys = ("BAZEL_TEST", "TEST_BINARY", "TEST_TARGET", "TEST_SIZE", "TEST_WORKSPACE",
            "TEST_RANDOM_SEED", "TEST_RUN_NUMBER", "TEST_SHARD_INDEX", "TEST_TOTAL_SHARDS", "TZ")
    record = {
        "target": target,
        "timeout": int(os.environ["TEST_TIMEOUT"]),
        "runfiles": str(runfiles),
        "cwd": str(cwd.relative_to(runfiles)),
        "executable": str(executable.relative_to(runfiles)),
        "args": argv[1:],
        "env": {key: os.environ[key] for key in keys if key in os.environ},
        "declared_env": {key: os.environ[key] for key in environment["declared"] if key in os.environ},
        "inherited_env": environment["inherited"],
    }
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", dir=directory, delete=False) as result:
        json.dump(record, result)


def mirrored_path(root: Path, original: Path) -> Path:
    if not original.is_absolute() or ".." in original.parts:
        raise ValueError(f"Expected an absolute Bazel path: {original}")
    return root / original.relative_to("/")


def stage_build_tool_runtime(source: Path, root: Path, python: Path) -> None:
    """Keep only Python, so a test that needs another AMD64 tool fails on its missing file."""
    destination = mirrored_path(root, source)
    (destination / "bin").mkdir(parents=True)
    shutil.copy2(source / "toolchain.json", destination)
    launcher = destination / "bin/python3"
    launcher.symlink_to(os.path.relpath(mirrored_path(root, python) / "bin/python3", launcher.parent))


def stage_runfile(source: Path, root: Path, allowed: list[Path], runtimes: dict[Path, Path],
                  runtime_repositories: dict[str, Path], staged: set[Path]) -> None:
    """Preserve symlink relationships so launchers and ELF RUNPATHs still work."""
    if source in staged:
        return
    resolved = source.resolve(strict=True)
    if not any(resolved.is_relative_to(directory) for directory in allowed):
        raise ValueError(f"Runfile points outside Bazel's working directories: {source}")
    staged.add(source)
    destination = mirrored_path(root, source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    target = resolved
    if source.is_dir() and source.name in runtime_repositories:
        # Bazel can materialize a runfiles repository as a directory of
        # per-file links. Replace the directory before traversing it: Linux
        # CPython extension basenames themselves encode the architecture.
        target = runtime_repositories[source.name]
    else:
        for amd64, arm64 in runtimes.items():
            if resolved.is_relative_to(amd64):
                target = arm64 / resolved.relative_to(amd64)
                break
    if target != source:
        stage_runfile(target, root, allowed, runtimes, runtime_repositories, staged)
        replacement = mirrored_path(root, target)
        if destination.is_symlink() or destination.exists():
            if destination.resolve() != replacement.resolve():
                raise ValueError(f"Conflicting relocated runfile: {source}")
        else:
            destination.symlink_to(os.path.relpath(replacement, destination.parent))
    elif source.is_dir() and source.name == BUILD_TOOL_RUNTIME:
        if not runtimes:
            raise ValueError(f"No ARM Python to replace the one in {source}")
        stage_build_tool_runtime(source, root, next(iter(runtimes.values())))
    elif source.is_dir():
        destination.mkdir(exist_ok=True)
        for child in source.iterdir():
            stage_runfile(child, root, allowed, runtimes, runtime_repositories, staged)
    elif stat.S_ISREG(source.stat().st_mode):
        # The evidence archive records these files, never rewriting the inputs.
        try:
            os.link(source, destination)
        except OSError:
            shutil.copy2(source, destination)
    else:
        raise ValueError(f"Unsupported runfile type: {source}")


def check_targets(invocations: list[dict], targets: list[str]) -> None:
    shards: dict[str, dict[int, set[int]]] = {}
    totals: dict[str, int] = {}
    for invocation in invocations:
        label = invocation["target"]
        env = invocation["env"]
        total = int(env.get("TEST_TOTAL_SHARDS", "0")) or 1
        shard = int(env.get("TEST_SHARD_INDEX", "0"))
        run_number = int(env.get("TEST_RUN_NUMBER", "0"))
        run_shards = shards.setdefault(label, {}).setdefault(run_number, set())
        if (shard < 0 or shard >= total or shard in run_shards
                or totals.setdefault(label, total) != total):
            raise ValueError(f"Duplicate or inconsistent test invocation: {label}")
        run_shards.add(shard)
    if set(shards) != set(targets):
        missing = sorted(set(targets) - shards.keys())
        unexpected = sorted(shards.keys() - set(targets))
        raise ValueError(f"Incomplete set of tests: missing {missing}, unexpected {unexpected}")
    if any(len(run_shards) != totals[label] for label, runs in shards.items() for run_shards in runs.values()):
        raise ValueError("Test bundle is missing one or more shards")


def package(directory: Path, captured: Path, allowed: list[Path], mappings: list[dict],
            identity: dict, targets: list[str], normalize, test_setup: Path) -> None:
    invocations = [json.loads(path.read_text()) for path in captured.glob("*.json")]
    for invocation in invocations:
        invocation["target"] = normalize(invocation["target"])
    check_targets(invocations, targets)
    directory.mkdir()
    shutil.copy2(test_setup, directory / "test-setup.sh")
    root = directory / "files"
    runtimes = {Path(item["destination"]): Path(item["source"]) for item in mappings}
    runtime_repositories = {item["native_repository"]: Path(item["source"]) for item in mappings}
    staged: set[Path] = set()
    for runtime in runtimes.values():
        stage_runfile(runtime, root, allowed, runtimes, runtime_repositories, staged)
    for invocation in invocations:
        # The original runfiles MANIFEST contains absolute build runner paths.
        # The native test uses the relocated runfiles tree directly.
        runfiles = Path(invocation["runfiles"])
        for child in runfiles.iterdir():
            if child.name != "MANIFEST":
                stage_runfile(child, root, allowed, runtimes, runtime_repositories, staged)
    invocations.sort(key=lambda item: (item["target"], int(item["env"].get("TEST_RUN_NUMBER", "0")),
                                       int(item["env"].get("TEST_SHARD_INDEX", "0"))))
    write_json(directory / "manifest.json", {"identity": identity, "invocations": invocations,
               "python_runtimes": [{"path": item["source"], "native": item["native"]} for item in mappings]})


def run_test(invocation: dict, root: Path, output: Path, test_setup: Path) -> dict:
    original = Path(invocation["runfiles"])
    runfiles = mirrored_path(root, original)
    cwd = (runfiles / invocation["cwd"]).resolve(strict=True)
    executable = runfiles / invocation["executable"]
    if not cwd.is_relative_to(root) or not executable.resolve(strict=True).is_relative_to(root):
        raise ValueError("Test working directory or executable escapes its artifact")
    output.mkdir()
    temporary = root.parent / "scratch" / output.name
    temporary.mkdir(parents=True)
    undeclared = output / "undeclared"
    undeclared.mkdir()
    annotations = output / "annotations"
    annotations.mkdir()
    premature = output / "premature-exit"
    infrastructure_failure = output / "infrastructure-failure"
    shard_status = output / "shard-status"
    xml = output / "test.xml"

    def rebase(value: str) -> str:
        return value.replace(str(original) + "/", str(runfiles) + "/")

    env = {
        "HOME": str(temporary), "TMPDIR": str(temporary),
        "PATH": "/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8",
        **{name: os.environ[name] for name in invocation["inherited_env"] if name in os.environ},
        **{name: rebase(value) for name, value in invocation["declared_env"].items()},
        **invocation["env"], "PWD": str(cwd),
        "TEST_SRCDIR": str(runfiles), "RUNFILES_DIR": str(runfiles), "JAVA_RUNFILES": str(runfiles),
        "PYTHON_RUNFILES": str(runfiles), "TEST_TMPDIR": str(temporary),
        "TEST_UNDECLARED_OUTPUTS_DIR": str(undeclared), "TEST_UNDECLARED_OUTPUTS_ANNOTATIONS_DIR": str(annotations),
        "TEST_UNDECLARED_OUTPUTS_MANIFEST": str(output / "outputs.manifest"),
        "TEST_UNDECLARED_OUTPUTS_ANNOTATIONS": str(output / "outputs.annotations"),
        "XML_OUTPUT_FILE": str(xml), "TEST_PREMATURE_EXIT_FILE": str(premature),
        "TEST_INFRASTRUCTURE_FAILURE_FILE": str(infrastructure_failure),
        "TEST_WARNINGS_OUTPUT_FILE": str(output / "warnings"),
        "TEST_LOGSPLITTER_OUTPUT_FILE": str(output / "splitlogs"),
        "TEST_UNUSED_RUNFILES_LOG_FILE": str(output / "unused-runfiles"),
        "TEST_TIMEOUT": str(invocation["timeout"]), "EXPERIMENTAL_SPLIT_XML_GENERATION": "0",
    }
    if int(env.get("TEST_TOTAL_SHARDS", "0")) > 0:
        env["TEST_SHARD_STATUS_FILE"] = str(shard_status)
    args = [rebase(value) for value in invocation["args"]]
    relative_executable = "./" + os.path.relpath(executable, cwd)
    timeout = invocation["timeout"]
    if type(timeout) is not int or timeout <= 0:
        raise ValueError("Invalid Bazel test timeout")
    result = {"target": invocation["target"], "shard": int(env.get("TEST_SHARD_INDEX", "0")),
              "run": int(env.get("TEST_RUN_NUMBER", "0")), "log": output.name + "/test.log",
              "executable_sha256": digest(executable)}
    with (output / "test.log").open("w") as log:
        try:
            with subprocess.Popen(["/bin/bash", str(test_setup), relative_executable, *args], cwd=cwd, env=env,
                                  stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                  start_new_session=True) as process:
                try:
                    result["exit_code"] = process.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    # Give Bazel's launcher time to forward termination to
                    # the separate process group it starts for the test.
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        pass
                    raise
                finally:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
            if premature.exists() or infrastructure_failure.exists():
                result["error"] = "Test reported premature exit or an infrastructure failure"
            if "TEST_SHARD_STATUS_FILE" in env and not shard_status.exists():
                result["error"] = "Test did not acknowledge its requested shard"
        except subprocess.TimeoutExpired:
            result["error"] = f"Test exceeded its {timeout}s timeout"
        except OSError as error:
            result["error"] = str(error)
    if xml.is_file():
        result["xml"] = xml.relative_to(output.parent).as_posix()
    return result


def run(archive: Path, sha256: str, artifacts: Path, identity: dict, targets: list[str], *, verify_python) -> None:
    if digest(archive) != sha256:
        raise ValueError("Native test archive does not match the cross-build digest")
    artifacts = artifacts.resolve()
    artifacts.mkdir(parents=True, exist_ok=True)
    # Some tests hard-link runfiles into TEST_TMPDIR. Keep the extracted files
    # and test temporaries on the same filesystem.
    with tempfile.TemporaryDirectory(prefix="native-test-files-", dir=artifacts.parent) as temporary:
        extracted = Path(temporary)
        with tarfile.open(archive) as payload:
            payload.extractall(extracted, filter="data")
        manifest = json.loads((extracted / "manifest.json").read_text())
        if manifest["identity"] != identity:
            raise ValueError("Native test bundle belongs to a different registry build")
        invocations = manifest["invocations"]
        check_targets(invocations, targets)
        root = extracted / "files"
        for index, runtime in enumerate(manifest["python_runtimes"]):
            verify_python(mirrored_path(root, Path(runtime["path"])), runtime["native"],
                          artifacts / f"test-python-{index}.json")
        results = []
        for index, invocation in enumerate(invocations, 1):
            result = run_test(invocation, root, artifacts / f"test-{index:03}", extracted / "test-setup.sh")
            results.append(result)
            status = result.get("error") or f"exit {result.get('exit_code')}"
            print(f"{result['target']} (shard {result['shard']}): {status}", flush=True)
        failed = [result for result in results if result.get("exit_code") != 0 or "error" in result]
        write_json(artifacts / "validation.json", {"identity": identity, "tests": results,
                  "archive_sha256": sha256, "test_execution": "native-arm64", "passed": not failed})
        if failed:
            raise ValueError(f"{len(failed)} native test invocations failed; see the per-test logs")


if __name__ == "__main__":
    capture(Path(sys.argv[1]), sys.argv[3:], json.loads(Path(sys.argv[2]).read_text()))
