import plistlib
from pathlib import Path
import struct
import tempfile
import unittest

from verify_macos_compatibility import ARM, INTEL, verify_app_compatibility


def thin(cpu, major=14, *, legacy=False, platform=1):
    version = major << 16
    command = (struct.pack("<4I", 0x24, 16, version, 26 << 16) if legacy
               else struct.pack("<6I", 0x32, 24, platform, version, 26 << 16, 0))
    subtype = 0 if cpu == ARM else 3
    return struct.pack("<8I", 0xFEEDFACF, cpu, subtype, 2, 1, len(command), 0, 0) + command


def universal(*slices):
    table, bodies = [], []
    offset = 8 + len(slices) * 20
    for binary in slices:
        cpu, subtype = struct.unpack_from("<2I", binary, 4)
        table.append(struct.pack(">5I", cpu, subtype, offset, len(binary), 0))
        bodies.append(binary)
        offset += len(binary)
    return struct.pack(">2I", 0xCAFEBABE, len(slices)) + b"".join(table + bodies)


class CompatibilityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app = Path(tmp.name) / "glance.app"
        self.contents = self.app / "Contents"
        self.data = universal(thin(ARM), thin(INTEL, legacy=True))
        self.put("Info.plist", plistlib.dumps({"CFBundleExecutable": "glance", "LSMinimumSystemVersion": "14.0"}))
        self.put("MacOS/glance", self.data)

    def put(self, path, data):
        destination = self.contents / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)

    def test_verifies_separate_helper_and_framework_deployment(self):
        self.put("Frameworks/Test.framework/Versions/A/Test", self.data)
        self.put("MacOS/GlanceIRService", self.data)
        self.put("Resources/brio-ir-probe", self.data)
        self.assertEqual(verify_app_compatibility(self.app, require_infrared=True), 4)

    def test_rejects_single_arch_dependency(self):
        self.put("Frameworks/Helper.app/Contents/MacOS/helper", thin(ARM))
        with self.assertRaisesRegex(ValueError, r"Helper.app.*expected arm64 \+ x86_64"):
            verify_app_compatibility(self.app)

    def test_rejects_sequoia_or_non_macos_slice(self):
        for slices, expected in [
            ((thin(ARM), thin(INTEL, 15)), "newer than 14.0"),
            ((thin(ARM), thin(INTEL, platform=6)), "non-macOS platform"),
        ]:
            with self.subTest(expected=expected):
                self.put("MacOS/glance", universal(*slices))
                with self.assertRaisesRegex(ValueError, expected):
                    verify_app_compatibility(self.app)

    def test_rejects_binary_truncation_and_missing_helper(self):
        self.put("MacOS/glance", self.data[:-1])
        with self.assertRaisesRegex(ValueError, "outside the file"):
            verify_app_compatibility(self.app)
        self.put("MacOS/glance", self.data)
        with self.assertRaisesRegex(ValueError, "required executables missing"):
            verify_app_compatibility(self.app, require_infrared=True)

    def test_rejects_misleading_plist_override(self):
        metadata = {"CFBundleExecutable": "glance", "LSMinimumSystemVersion": "14.0",
                    "LSMinimumSystemVersionByArchitecture": {"x86_64": "15.0"}}
        self.put("Info.plist", plistlib.dumps(metadata))
        with self.assertRaisesRegex(ValueError, "overrides exclude Sonoma"):
            verify_app_compatibility(self.app)
