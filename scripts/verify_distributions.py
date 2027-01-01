"""Audit a local wheel and sdist against this checkout, then print SHA-256 sums."""

import argparse
from base64 import urlsafe_b64encode
import csv
from email.parser import BytesParser
from hashlib import sha256
from pathlib import Path
import tarfile
from typing import Dict
import zipfile


ROOT = Path(__file__).resolve().parents[1]


def check(condition: bool, message: str) -> None:
    """Fail closed even when the interpreter runs with optimizations."""
    if not condition:
        raise ValueError(message)


def verify_members(files: Dict[str, bytes], inputs: Dict[str, Path], generated: set) -> None:
    """Reject unexpected files and require exact bytes for every release input."""
    difference = set(files) ^ (set(inputs) | generated)
    check(not difference, f"Unexpected or missing distribution members: {sorted(difference)}")
    for name, path in inputs.items():
        check(files[name] == path.read_bytes(), f"Distribution differs from source: {name}")


def verify_sdist(path: Path, package: Dict[str, Path], prefix: str) -> bytes:
    """Inspect the source archive in memory without extracting to disk."""
    inputs = dict(package)
    for name in ("pyproject.toml", "README.md", "LICENSE", "CHANGELOG.md", "MANIFEST.in", "tests/conftest.py"):
        inputs[name] = ROOT / name
    for test in (ROOT / "tests").glob("test_*.py"):
        inputs[f"tests/{test.name}"] = test
    generated = {"PKG-INFO", "setup.cfg"}
    generated.update("kapfinance.egg-info/" + name for name in (
        "PKG-INFO", "SOURCES.txt", "dependency_links.txt", "requires.txt", "top_level.txt"))
    files = {}
    with tarfile.open(path, "r:gz") as archive:
        for member in archive:
            check(member.name.split("/")[0] == prefix and ".." not in member.name.split("/"),
                  f"Invalid sdist path: {member.name}")
            if member.isdir():
                continue
            name = member.name.removeprefix(prefix + "/")
            check(member.isfile() and name not in files, f"Invalid sdist member: {name}")
            files[name] = archive.extractfile(member).read()
    verify_members(files, inputs, generated)
    check(files["PKG-INFO"] == files["kapfinance.egg-info/PKG-INFO"], "Inconsistent sdist metadata")
    return files["PKG-INFO"]


def verify_wheel(path: Path, package: Dict[str, Path], prefix: str) -> bytes:
    """Check the exact wheel members and each RECORD size and digest."""
    info = prefix + ".dist-info/"
    inputs = dict(package)
    inputs[info + "licenses/LICENSE"] = ROOT / "LICENSE"
    with zipfile.ZipFile(path) as archive:
        check(len(set(archive.namelist())) == len(archive.namelist()), "Duplicate wheel member")
        files = {name: archive.read(name) for name in archive.namelist()}
    verify_members(files, inputs, {info + name for name in ("METADATA", "RECORD", "top_level.txt", "WHEEL")})
    check(b"Tag: py3-none-any" in files[info + "WHEEL"].splitlines(), "Unexpected wheel tag")
    record = info + "RECORD"
    remaining = set(files)
    for name, digest, size in csv.reader(files[record].decode("utf-8").splitlines()):
        check(name in remaining, f"Duplicate or unknown RECORD entry: {name}")
        remaining.remove(name)
        if name == record:
            check(not digest and not size, "RECORD must omit its own hash and size")
            continue
        encoded = urlsafe_b64encode(sha256(files[name]).digest()).rstrip(b"=").decode("ascii")
        check(digest == "sha256=" + encoded and size == str(len(files[name])), f"RECORD mismatch: {name}")
    check(not remaining, f"Missing RECORD entries: {sorted(remaining)}")
    return files[info + "METADATA"]


def main() -> None:
    """Verify the candidate under dist/<version> before emitting either checksum."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    version = parser.parse_args().version
    check(len(version.split(".")) == 3 and all(n.isdecimal() for n in version.split(".")), "Invalid version")
    folder = ROOT / "dist" / version
    prefix = "kapfinance-" + version
    wheel = folder / (prefix + "-py3-none-any.whl")
    sdist = folder / (prefix + ".tar.gz")
    package = {f"kapfinance/{p.name}": p for p in (ROOT / "kapfinance").glob("*.py")}
    metadata = verify_wheel(wheel, package, prefix)
    check(metadata == verify_sdist(sdist, package, prefix), "Wheel and sdist metadata differ")
    headers = BytesParser().parsebytes(metadata)
    for key, value in {"Name": "kapfinance", "Version": version, "License-Expression": "MIT",
                       "Requires-Python": ">=3.9", "License-File": "LICENSE"}.items():
        check(headers.get_all(key) == [value], f"Unexpected {key}")
    check(sorted(headers.get_all("Requires-Dist", [])) == ["lxml>=4.9", "numpy>=1.23", "pandas>=1.5"],
          "Unexpected runtime dependencies")
    for path in (wheel, sdist):
        print(f"{sha256(path.read_bytes()).hexdigest()}  {path.name}")


if __name__ == "__main__":
    main()
