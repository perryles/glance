#!/usr/bin/env python3
"""Verify a built Glance .app promises both Mac architectures and a Sonoma floor.

Read only the bundle metadata and Mach-O headers. Does not run or sign the app.
"""
import argparse
from pathlib import Path
import plistlib
import re
import struct

SONOMA = (14, 0, 0)
ARM, INTEL = 0x0100000C, 0x01000007
ARCHES = {ARM: "arm64", INTEL: "x86_64"}
FAT = {b"\xca\xfe\xba\xbe": (">", False), b"\xca\xfe\xba\xbf": (">", True),
       b"\xbe\xba\xfe\xca": ("<", False), b"\xbf\xba\xfe\xca": ("<", True)}
THIN64 = {b"\xcf\xfa\xed\xfe": "<", b"\xfe\xed\xfa\xcf": ">"}
THIN32 = {b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xce"}


def read_at(stream, offset, length):
    stream.seek(offset)
    data = stream.read(length)
    if len(data) != length:
        raise ValueError("truncated binary")
    return data


def as_version(value):
    return value >> 16, (value >> 8) & 255, value & 255


def slice_meta(stream, offset, length):
    fmt = THIN64.get(read_at(stream, offset, 4))
    if fmt is None or length < 32:
        raise ValueError("expected a 64-bit Mach-O slice")
    cpu, subtype, _, ncmds, size = struct.unpack(fmt + "5I", read_at(stream, offset + 4, 20))
    # Reject arm64e and x86_64h-only binaries: older supported hardware needs the generic variants.
    if (cpu, subtype & 0x00FFFFFF) not in {(ARM, 0), (INTEL, 3)}:
        raise ValueError("expected generic arm64 or x86_64 CPU subtype")
    if size > min(length - 32, 16 * 1024 * 1024) or ncmds > size // 8:
        raise ValueError("invalid Mach-O load command table")
    data = read_at(stream, offset + 32, size)
    cursor = 0
    minimums = []
    for _ in range(ncmds):
        if cursor + 8 > size:
            raise ValueError("truncated load command")
        command, count = struct.unpack_from(fmt + "2I", data, cursor)
        if count < 8 or count % 8 or cursor + count > size:
            raise ValueError("invalid load command size")
        if command == 0x32 and count >= 24:  # LC_BUILD_VERSION
            platform, minimum = struct.unpack_from(fmt + "2I", data, cursor + 8)
            if platform != 1:  # PLATFORM_MACOS
                raise ValueError("non-macOS platform slice")
            minimums.append(as_version(minimum))
        elif command == 0x24 and count >= 16:  # LC_VERSION_MIN_MACOSX (older components)
            minimums.append(as_version(struct.unpack_from(fmt + "I", data, cursor + 8)[0]))
        cursor += count
    if len(minimums) != 1 or minimums[0][0] == 0 or cursor != size:
        raise ValueError("missing or ambiguous macOS minimum version")
    return cpu, minimums[0]


def macho_minimums(path):
    """Return per-CPU versions, or None if the file is not a Mach-O image."""
    length = path.stat().st_size
    with path.open("rb") as stream:
        magic = stream.read(4)
        if magic in THIN32:
            raise ValueError("32-bit executable in macOS app")
        if magic in THIN64:
            return dict([slice_meta(stream, 0, length)])
        if magic not in FAT:
            return None
        fmt, wide = FAT[magic]
        count = struct.unpack(fmt + "I", read_at(stream, 4, 4))[0]
        stride = 32 if wide else 20
        floor = 8 + count * stride
        if not 1 <= count <= 16 or floor > length:
            raise ValueError("invalid universal binary table")
        result, ranges = {}, []
        for index in range(count):
            entry = read_at(stream, 8 + index * stride, stride)
            cpu, _, offset, size = struct.unpack_from(fmt + ("IIQQ" if wide else "IIII"), entry)
            if offset < floor or size < 32 or offset + size > length:
                raise ValueError("Mach-O slice is outside the file")
            if any(start < offset + size and offset < stop for start, stop in ranges):
                raise ValueError("overlapping Mach-O slices")
            ranges.append((offset, offset + size))
            actual_cpu, minimum = slice_meta(stream, offset, size)
            if cpu != actual_cpu or cpu in result:
                raise ValueError("duplicate or mismatched slice")
            result[cpu] = minimum
        return result


def plist_version(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{1,4}\.\d{1,4}(?:\.\d{1,4})?", value):
        raise ValueError("missing or invalid Info.plist macOS minimum version")
    return tuple(int(part) for part in value.split(".")) + (0,) * (2 - value.count("."))


def verify_app_compatibility(app: Path, *, require_infrared: bool = False):
    contents = app / "Contents"
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    if plist_version(info.get("LSMinimumSystemVersion")) != SONOMA:
        raise ValueError("app must advertise macOS 14.0 as the minimum")
    overrides = info.get("LSMinimumSystemVersionByArchitecture", {})
    if not isinstance(overrides, dict) or any(plist_version(version) > SONOMA for version in overrides.values()):
        raise ValueError("Info.plist architecture overrides exclude Sonoma 14.0")
    executable = info.get("CFBundleExecutable")
    if not isinstance(executable, str) or not re.fullmatch(r"[a-zA-Z0-9_.-]+", executable) or executable in {".", ".."}:
        raise ValueError("invalid app executable name")
    required = {contents / "MacOS" / executable}
    if require_infrared:
        required |= {contents / "MacOS/GlanceIRService", contents / "Resources/brio-ir-probe"}
    found = set()
    for path in sorted(contents.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            metadata = macho_minimums(path)
            if metadata is None:
                continue
            if set(metadata) != ARCHES.keys():
                arches = ", ".join(ARCHES[cpu] for cpu in metadata)
                raise ValueError(f"expected arm64 + x86_64, found {arches}")
            if any(version > SONOMA for version in metadata.values()):
                raise ValueError("a Mach-O slice requires a macOS version newer than 14.0")
        except ValueError as exc:
            raise ValueError(f"{path.relative_to(contents)}: {exc}") from exc
        found.add(path)
    if not required <= found:
        missing = ", ".join(str(p.relative_to(contents)) for p in sorted(required - found))
        raise ValueError("required executables missing: " + missing)
    return len(found)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    parser.add_argument("--require-infrared", action="store_true")
    args = parser.parse_args()
    try:
        count = verify_app_compatibility(args.app, require_infrared=args.require_infrared)
    except (OSError, ValueError, plistlib.InvalidFileException) as exc:
        parser.exit(1, f"Compatibility check failed: {exc}\n")
    print(f"{count} Mach-O files contain generic arm64 and x86_64 slices for macOS 14.0.")


if __name__ == "__main__":
    main()
