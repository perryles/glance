import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from verify_public_macos_release import validate_profile, verify_signature

TEAM = "ABCDEFGHIJ"
BUNDLE = "com.perryles.glance"
IDENTITY = TEAM + "." + BUNDLE


class PublicReleaseTest(unittest.TestCase):
    def test_signature_policy(self):
        good = f"Authority=Developer ID Application: Example\nTeamIdentifier={TEAM}\nCodeDirectory v=20500 flags=0x10000(runtime)\n"
        for details, app, valid in [
            (good, True, True),
            (good.replace("Developer ID Application", "Apple Development"), True, False),
            (good.replace(TEAM, "ZZZZZZZZZZ"), True, False),
            (good.replace("(runtime)", "(none)"), True, False),
            (good.replace("(runtime)", "(none)"), False, True),
        ]:
            with self.subTest(app=app, valid=valid, details=details):
                with patch("verify_public_macos_release.run", side_effect=["", details]) as command:
                    path = Path("/synthetic/Glance.app")
                    if valid:
                        verify_signature(path, TEAM, app=app)
                    else:
                        with self.assertRaises(ValueError):
                            verify_signature(path, TEAM, app=app)
                    self.assertEqual("--deep" in command.call_args_list[0].args, app)

    def test_all_device_keychain_profile_policy(self):
        profile = {
            "ProvisionsAllDevices": True, "Platform": ["OSX"], "TeamIdentifier": [TEAM],
            "ExpirationDate": datetime.now(timezone.utc) + timedelta(days=1),
            "Entitlements": {"com.apple.application-identifier": IDENTITY,
                             "keychain-access-groups": [TEAM + ".*"]},
        }
        signed = {"com.apple.application-identifier": IDENTITY, "keychain-access-groups": [IDENTITY],
                  "com.apple.security.device.camera": True}
        validate_profile(profile, signed, TEAM, BUNDLE)
        for profile_override, signed_override in [
            ({"ProvisionsAllDevices": False}, {}),
            ({"ProvisionedDevices": ["one"]}, {}),
            ({"TeamIdentifier": ["ZZZZZZZZZZ"]}, {}),
            ({"ExpirationDate": datetime.now(timezone.utc) - timedelta(days=1)}, {}),
            ({"Platform": ["iOS"]}, {}),
            ({"Entitlements": {"com.apple.application-identifier": IDENTITY}}, {}),
            ({}, {"keychain-access-groups": []}),
            ({}, {"com.apple.application-identifier": TEAM + ".other"}),
            ({}, {"com.apple.security.get-task-allow": True}),
        ]:
            with self.subTest(profile_override=profile_override, signed_override=signed_override):
                with self.assertRaises(ValueError):
                    validate_profile(profile | profile_override, signed | signed_override, TEAM, BUNDLE)


if __name__ == "__main__":
    unittest.main()
