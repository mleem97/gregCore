#!/usr/bin/env python3
"""Check external smoke-test artifact structure; not a game execution test."""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

REQUIRED = ("doctor.json", "fingerprint.json", "hook-install-report.json", "loaded-mod-report.json")
LOGS = ("MelonLoader.log", "gregCore.log")
HASH_FIELDS = ("AssemblyCSharpSha256", "GameAssemblySha256", "MetadataSha256")
VERSION_FIELDS = ("UnityVersion", "MelonLoaderVersion", "Il2CppInteropVersion")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_report(path):
    report = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(report, (dict, list)) and bool(report), f"{path.name}: empty or invalid report")
    return report


def fingerprint(report, game_field):
    require(isinstance(report, dict), "fingerprint must be an object")
    require(all(isinstance(report.get(k), str) and re.fullmatch(r"[0-9a-fA-F]{64}", report[k])
                for k in HASH_FIELDS), "fingerprint is missing a game file hash")
    fields = (game_field, *HASH_FIELDS, *VERSION_FIELDS)
    require(all(isinstance(report.get(k), str) and report[k].strip() for k in fields),
            "fingerprint is missing version data")
    digest = hashlib.sha256("\n".join(report[k] for k in fields).encode("utf-8")).hexdigest()
    require(report.get("CombinedSha256") == digest, "inconsistent combined fingerprint")
    return digest


def validate(root, expect_safe_mode):
    missing = [name for name in (*REQUIRED, *LOGS) if not (root / name).is_file()
               or (root / name).stat().st_size == 0]
    require(not missing, "missing or empty: " + ", ".join(missing))
    doctor, scan, hooks, _loaded = [read_report(root / name) for name in REQUIRED]
    require(isinstance(doctor, dict) and isinstance(hooks, dict), "doctor and hooks must be objects")
    require(fingerprint(doctor.get("Fingerprint"), "GameVersion") ==
            fingerprint(scan, "GameBuild"), "reports refer to different game fingerprints")
    expected = "UNSUPPORTED_GAME_BUILD" if expect_safe_mode else "SUPPORTED_GAME_BUILD"
    require(doctor.get("Status") == expected, f"expected doctor status {expected}")
    require(doctor.get("ErrorCode") == ("UNSUPPORTED_GAME_BUILD" if expect_safe_mode else ""),
            "unexpected doctor error code")
    require(doctor.get("SafeMode") is expect_safe_mode and hooks.get("SafeMode") is expect_safe_mode,
            "missing or inconsistent safe mode")
    require(doctor.get("SelfTestResult") in ("not-run", "passed"),
            "missing or failed doctor self-test status")
    match = doctor.get("FingerprintMatch")
    require(match == hooks.get("FingerprintMatch") and
            match in (("mismatch", "unknown") if expect_safe_mode else ("match",)),
            "inconsistent fingerprint match")
    for field in ("Installed", "Failed", "Skipped", "Disabled"):
        entries = hooks.get(field)
        require(isinstance(entries, list) and all(isinstance(e, dict) and
                isinstance(e.get("HookId"), str) and e["HookId"].strip() for e in entries),
                f"missing or invalid hook report: {field}")
    require(not hooks["Failed"], "hook installation reported failures")
    if expect_safe_mode:
        require(not hooks["Installed"] and bool(hooks["Disabled"]), "safe-mode hook evidence missing")
    else:
        require(bool(hooks["Installed"]), "no installed hooks recorded")
    for field in ("FailedHooks", "ModLoadErrors"):
        require(doctor.get(field) == [], f"missing or nonempty doctor {field}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact_directory", type=Path)
    parser.add_argument("--expect-safe-mode", action="store_true",
                        help="check the separate unsupported-build negative test, not a supported release")
    args = parser.parse_args(argv)
    try:
        validate(args.artifact_directory, args.expect_safe_mode)
    except (OSError, ValueError) as error:
        print(f"artifact check failed: {error}", file=sys.stderr)
        return 1
    mode = "unsupported-build safe-mode" if args.expect_safe_mode else "supported-build"
    print(f"{mode} artifact structure passed; manual runtime smoke-test review still required")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
