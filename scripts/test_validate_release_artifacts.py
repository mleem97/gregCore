"""Synthetic regression tests for the portable artifact checker."""
import hashlib
import json
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import tempfile
import unittest
from pathlib import Path

from validate_release_artifacts import main


class ArtifactGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        fields = dict(GameVersion="fixture", AssemblyCSharpSha256="a"*64,
                      GameAssemblySha256="b"*64, MetadataSha256="c"*64,
                      UnityVersion="fixture", MelonLoaderVersion="fixture",
                      Il2CppInteropVersion="fixture")
        fields["CombinedSha256"] = hashlib.sha256("\n".join(fields.values()).encode()).hexdigest()
        scan = dict(fields)
        scan["GameBuild"] = scan.pop("GameVersion")
        self.doctor = dict(Status="SUPPORTED_GAME_BUILD", SafeMode=False, ErrorCode="",
                           Fingerprint=fields, FingerprintMatch="match", SelfTestResult="not-run",
                           FailedHooks=[], ModLoadErrors=[])
        self.hooks = dict(SafeMode=False, FingerprintMatch="match", Installed=[{"HookId":"fixture"}],
                          Failed=[], Skipped=[], Disabled=[])
        self.write("fingerprint.json", scan)
        self.write("loaded-mod-report.json", {"synthetic": True})
        for name in ("MelonLoader.log", "gregCore.log"):
            (self.root / name).write_text("synthetic\n")

    def write(self, name, data):
        (self.root / name).write_text(json.dumps(data), encoding="utf-8")

    def result(self, *args):
        self.write("doctor.json", self.doctor)
        self.write("hook-install-report.json", self.hooks)
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main([*args, str(self.root)])
        return code, stdout.getvalue(), stderr.getvalue()

    def verify(self, expected, *args):
        code, stdout, stderr = self.result(*args)
        self.assertEqual(code, expected, stdout + stderr)

    def safe_mode(self):
        self.doctor.update(Status="UNSUPPORTED_GAME_BUILD", SafeMode=True,
                           ErrorCode="UNSUPPORTED_GAME_BUILD", FingerprintMatch="mismatch")
        self.hooks.update(SafeMode=True, FingerprintMatch="mismatch", Installed=[],
                          Disabled=[{"HookId":"fixture"}])

    def test_supported_structure(self):
        self.verify(0)

    def test_early_doctor_inventory_can_be_empty(self):
        self.doctor.update(LoadedMods=[], ActiveLanguageHosts=[])
        self.verify(0)

    def test_separate_unsupported_mode(self):
        self.safe_mode()
        self.verify(1)
        self.verify(0, "--expect-safe-mode")

    def test_empty_reports(self):
        self.doctor = {}
        self.hooks = {}
        self.verify(1)

    def test_unknown_status(self):
        self.doctor["Status"] = "UNKNOWN"
        self.verify(1)

    def test_false_safe_mode_unsupported(self):
        self.safe_mode()
        self.hooks["SafeMode"] = False
        self.verify(1, "--expect-safe-mode")

    def test_boolean_not_string(self):
        self.hooks["SafeMode"] = "false"
        self.verify(1)

    def test_missing_safe_mode(self):
        del self.doctor["SafeMode"]
        self.verify(1)

    def test_failed_self_test(self):
        self.doctor["Status"] = "SELF_TEST_FAILED"
        self.verify(1)

    def test_missing_self_test(self):
        del self.doctor["SelfTestResult"]
        self.verify(1)

    def test_failed_self_test_field(self):
        self.doctor["SelfTestResult"] = "failed"
        self.verify(1)

    def test_reported_error(self):
        self.doctor["ErrorCode"] = "fixture-error"
        self.verify(1)

    def test_inconsistent_fingerprint_match(self):
        self.hooks["FingerprintMatch"] = "unknown"
        self.verify(1)

    def test_invalid_fingerprint_hash(self):
        self.doctor["Fingerprint"]["MetadataSha256"] = ""
        self.verify(1)

    def test_mixed_fingerprints(self):
        fp = self.doctor["Fingerprint"]
        fp["GameVersion"] = "different"
        fp["CombinedSha256"] = hashlib.sha256("\n".join(
            fp[k] for k in ("GameVersion", "AssemblyCSharpSha256", "GameAssemblySha256",
                            "MetadataSha256", "UnityVersion", "MelonLoaderVersion",
                            "Il2CppInteropVersion")).encode()).hexdigest()
        self.verify(1)

    def test_empty_loaded_report(self):
        self.write("loaded-mod-report.json", {})
        self.verify(1)

    def test_corrupt_loaded_report(self):
        (self.root / "loaded-mod-report.json").write_text("not JSON")
        self.verify(1)

    def test_missing_log(self):
        (self.root / "gregCore.log").unlink()
        self.verify(1)

    def test_no_installed_hooks(self):
        self.hooks["Installed"] = []
        self.verify(1)

    def test_unexpected_installed_in_safe_mode(self):
        self.safe_mode()
        self.hooks["Installed"] = [{"HookId":"fixture"}]
        self.verify(1, "--expect-safe-mode")

    def test_missing_disabled_in_safe_mode(self):
        self.safe_mode()
        self.hooks["Disabled"] = []
        self.verify(1, "--expect-safe-mode")

    def test_failed_hook(self):
        self.hooks["Failed"] = [{"HookId":"fixture"}]
        self.verify(1)

    def test_mod_errors(self):
        self.doctor["ModLoadErrors"] = ["fixture"]
        self.verify(1)


if __name__ == "__main__":
    unittest.main()
