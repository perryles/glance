#!/usr/bin/env python3
"""Fail closed on a Glance DMG that is unsafe to publish."""

import argparse
from datetime import datetime, timezone
import plistlib
import re
import subprocess
import sys
import tempfile
from fnmatch import fnmatchcase
from pathlib import Path


def run(*args: str) -> str:
    return subprocess.run(args, check=True, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT).stdout


def verify_signature(path: Path, team: str, *, app: bool) -> None:
    verify = ["codesign", "--verify", "--strict", "--verbose=2"]
    if app:
        verify.append("--deep")
    run(*verify, str(path))
    details = run("codesign", "-dv", "--verbose=4", str(path)).splitlines()
    if f"TeamIdentifier={team}" not in details:
        raise ValueError(f"Unexpected signing team: {path.name}")
    authority = next((line for line in details if line.startswith("Authority=")), "")
    if not authority.startswith("Authority=Developer ID Application: "):
        raise ValueError(f"Developer ID Application required: {path.name}")
    if app and not any(re.search(r"^CodeDirectory .*flags=.*\([^)]*\bruntime\b", line)
                       for line in details):
        raise ValueError("Glance.app was not signed with hardened runtime")


def validate_profile(profile: dict, signed: dict, team: str, bundle_id: str) -> None:
    expires = profile.get("ExpirationDate")
    if (profile.get("ProvisionedDevices") is not None or
            profile.get("ProvisionsAllDevices") is not True or
            team not in profile.get("TeamIdentifier", []) or
            "OSX" not in profile.get("Platform", []) or
            not isinstance(expires, datetime) or
            expires.replace(tzinfo=timezone.utc) <= datetime.now(timezone.utc)):
        raise ValueError("Expected an unexpired all-device macOS profile for the signing team")
    if signed.get("com.apple.security.get-task-allow") or not signed.get("com.apple.security.device.camera"):
        raise ValueError("Public release must enable camera access and disable debug attachment")
    identity = signed.get("com.apple.application-identifier", "")
    allowed = profile.get("Entitlements", {})
    groups = signed.get("keychain-access-groups", [])
    if (not identity.endswith("." + bundle_id) or groups != [identity] or
            not fnmatchcase(identity, allowed.get("com.apple.application-identifier", "")) or
            not any(fnmatchcase(identity, pattern) for pattern in allowed.get("keychain-access-groups", []))):
        raise ValueError("Signed app and protected keychain group must match the authorized identity")


def verify_keychain_profile(app: Path, team: str, bundle_id: str) -> None:
    profile_path = app / "Contents/embedded.provisionprofile"
    if not profile_path.is_file():
        raise ValueError("Missing Developer ID profile for protected keychain access")

    def read_plist(*args: str) -> dict:
        data = subprocess.run(args, check=True, stdout=subprocess.PIPE).stdout
        return plistlib.loads(data)

    profile = read_plist("security", "cms", "-D", "-i", str(profile_path))
    signed = read_plist("codesign", "-d", "--entitlements", ":-", str(app))
    validate_profile(profile, signed, team, bundle_id)


def verify_release(dmg: Path, team: str, version: str) -> None:
    verify_signature(dmg, team, app=False)
    run("xcrun", "stapler", "validate", str(dmg))
    with tempfile.TemporaryDirectory(prefix="glance-release-") as temp:
        mount = Path(temp) / "image"
        mount.mkdir()
        run("hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", str(mount), str(dmg))
        try:
            app = mount / "Glance.app"
            contents = app / "Contents"
            if app.is_symlink() or not app.is_dir():
                raise ValueError("DMG must contain a real Glance.app bundle")
            info = plistlib.loads((contents / "Info.plist").read_bytes())
            if info.get("CFBundleIdentifier") != "com.perryles.glance":
                raise ValueError("Unexpected bundle identifier")
            if info.get("CFBundleShortVersionString") != version:
                raise ValueError("Bundle version does not match the intended release")
            verify_signature(app, team, app=True)
            verify_keychain_profile(app, team, info["CFBundleIdentifier"])
            try:
                from verify_macos_compatibility import verify_app_compatibility
            except ImportError as error:
                raise ValueError("Universal/Sonoma compatibility verifier unavailable") from error
            has_ir = (contents / "MacOS/GlanceIRService").is_file() or (contents / "Resources/brio-ir-probe").is_file()
            verify_app_compatibility(app, require_infrared=has_ir)
            run("spctl", "--assess", "--type", "execute", "--verbose=2", str(app))
        finally:
            run("hdiutil", "detach", str(mount))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dmg", type=Path)
    parser.add_argument("--team", required=True, help="Expected Developer ID team identifier")
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    if sys.platform != "darwin":
        parser.error("Run this check on macOS")
    dmg = args.dmg.resolve()
    if dmg.suffix.lower() != ".dmg" or not dmg.is_file():
        parser.error("Provide the exact local DMG file intended for upload")
    if not re.fullmatch(r"[A-Z0-9]{10}", args.team):
        parser.error("--team must be a 10-character Apple team identifier")
    try:
        verify_release(dmg, args.team, args.version)
    except subprocess.CalledProcessError as error:
        output = error.stdout.decode(errors="replace") if isinstance(error.stdout, bytes) else error.stdout
        print(f"Release rejected: {output or error}", file=sys.stderr)
        return 1
    except (OSError, ValueError, plistlib.InvalidFileException) as error:
        print(f"Release rejected: {error}", file=sys.stderr)
        return 1
    print("Release signing and Gatekeeper checks passed; clean-Mac launch test still required.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
