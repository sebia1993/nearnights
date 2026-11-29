"""Verify a real Windows x64 release candidate directory and source SHA.
Run after frozen GUI/manual/prompt render tests, before artifact upload or publication.
"""
import argparse
import hashlib
from pathlib import Path
import re
import struct


def verify_candidate(directory, expected_sha):
    root = Path(directory)
    if not re.fullmatch(r"[0-9a-f]{40}", expected_sha):
        raise ValueError("Invalid expected candidate SHA")
    names = {"NearNightsStudio.exe", "SHA256SUMS.txt", "CANDIDATE_SHA.txt"}
    if {p.name for p in root.iterdir()} != names:
        raise ValueError("Unexpected/missing candidate files")
    if (root / "CANDIDATE_SHA.txt").read_text(encoding="utf-8-sig").strip() != expected_sha:
        raise ValueError("Candidate SHA mismatch")
    exe = root / "NearNightsStudio.exe"
    checksum = (root / "SHA256SUMS.txt").read_text(encoding="utf-8-sig").split()
    if len(checksum) != 2 or checksum[1] != exe.name or not re.fullmatch(r"[0-9a-fA-F]{64}", checksum[0]):
        raise ValueError("Invalid checksum record")
    size = exe.stat().st_size
    with exe.open("rb") as f:
        if f.read(2) != b"MZ":
            raise ValueError("Not a PE executable")
        f.seek(0x3c)
        offset = struct.unpack("<I", f.read(4))[0]
        if offset < 64 or offset + 26 > size:
            raise ValueError("Invalid PE offset")
        f.seek(offset)
        if f.read(4) != b"PE\0\0" or struct.unpack("<H", f.read(2))[0] != 0x8664:
            raise ValueError("Not Windows AMD64 PE")
        f.seek(offset + 24)
        if struct.unpack("<H", f.read(2))[0] != 0x20b:
            raise ValueError("Not a PE32+ executable")
        f.seek(0)
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    if digest != checksum[0].lower():
        raise ValueError("EXE checksum mismatch")
    print(f"VERIFIED_CANDIDATE {expected_sha} {exe.name} {size} SHA256={digest}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory")
    parser.add_argument("expected_sha")
    args = parser.parse_args()
    verify_candidate(args.directory, args.expected_sha)
