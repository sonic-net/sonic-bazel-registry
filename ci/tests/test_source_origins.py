"""Publication and consumer audits use the same upstream source policy."""

import json
from pathlib import Path
import subprocess
import sys
import unittest


CI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI))
from check_source_origin import POLICY, check_archive


class SourceOriginsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.origins = json.loads(POLICY.read_bytes())

    def test_known_upstream_origins_and_mirrors(self):
        cases = {
            "rules_go": "https://github.com/bazel-contrib/rules_go/releases/download/v0.65.0/rules_go.zip",
            "bitarray": "https://codeload.github.com/ilanschnell/bitarray/tar.gz/abc",
            "p4c": "https://downloadcontent.opensuse.org/repositories/home:/p4lang/Debian_11/p4lang-p4c_1.tar.gz",
            "sonic-example": "https://api.github.com/repos/sonic-net/sonic-example/tarball/abc",
            "www-authenticate": "https://files.pythonhosted.org/packages/a/b/c/www-authenticate-0.9.tar.gz",
        }
        for module, url in cases.items():
            with self.subTest(module=module):
                check_archive(module, {"url": url, "mirror_urls": [url]}, self.origins)

    def test_forks_wrong_upstreams_and_ambiguous_paths(self):
        for url in (
            "https://github.com/securely1g/rules_go/archive/v1.tar.gz",
            "https://raw.githubusercontent.com/another-fork/rules_go/main/rules.zip",
            "https://api.github.com/repos/Another-Fork/rules_go/tarball/v1",
            "https://github.com/bazel-contrib/rules_python/archive/v1.tar.gz",
            "https://github.com/sonic-net/example/%2e%2e/%2e%2e/contributor/other/tar.gz",
            "https://github.com/sonic-net%2frepo/archive/main.tar.gz",
            "https://github.com.example.org/sonic-net/rules_go/archive/v1.tar.gz",
            "https://github.com@other.org/sonic-net/rules_go/archive/v1.tar.gz",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                check_archive("rules_go", {"url": url}, self.origins)
        with self.assertRaisesRegex(ValueError, "mirror_urls"):
            check_archive("rules_go", {"url": "https://github.com/sonic-net/example/archive/v1.tar.gz",
                                       "mirror_urls": "https://bad.example/package"}, self.origins)

    def test_cli_batch_fails_when_second_manifest_has_a_personal_mirror(self):
        source = {"url": "https://github.com/bazel-contrib/rules_go/archive/test.tar.gz"}
        batch = [{"module": "rules_go", "source": source}]
        command = [sys.executable, "-IS", str(CI / "check_source_origin.py"), "--batch", "-"]
        result = subprocess.run(command, input=json.dumps(batch), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        batch.append({"module": "other", "source": {
            "url": "https://github.com/sonic-net/other/archive/test.tar.gz",
            "mirror_urls": ["https://codeload.github.com/personal/other/tar.gz/test"],
        }})
        result = subprocess.run(command, input=json.dumps(batch), capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("other: unapproved mirror_urls", result.stderr)
