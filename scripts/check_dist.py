"""Local artifact policy for the release candidate. Never contacts a registry."""

import hashlib
import re
import sys
import tarfile
import tomllib
from email.parser import BytesHeaderParser
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
VERSION = PROJECT["version"]
LICENSE = "GPL-3.0-or-later"
DIST_INFO = f"blender_studio_mcp-{VERSION}.dist-info"
ALLOWED_ROOT = {
    "server.json",
    "CONTRIBUTING.md",
    "README.md",
    "README.en.md",
    "README.ko.md",
    "SECURITY.md",
    "CHANGELOG.md",
    "THIRD_PARTY.md",
    "uv.lock",
    "pyproject.toml",
    "MANIFEST.in",
    "PKG-INFO",
    "setup.cfg",
    "LICENSE",
}
AREAS = {
    "tests": {".py"},
    "benchmarks": {".py", ".md", ".html", ".cs"},
    "examples": {".py"},
    "docs": {".md", ".png", ".json"},
    "scripts": {".py"},
}
BLOCKED_STRINGS = re.compile(
    rb"/Users/[^/]+/|/private/var/folders/|[A-Za-z]:\\Users\\|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|pypi-AgEI[a-zA-Z0-9_-]{20,}|ghp_[A-Za-z0-9]{30,}"
)


def check_license(metadata, license_text):
    headers = BytesHeaderParser().parsebytes(metadata)
    if (
        PROJECT.get("license") != LICENSE
        or headers.get_all("License-Expression") != [LICENSE]
        or headers.get_all("License-File") != ["LICENSE"]
        or license_text != (ROOT / "LICENSE").read_bytes()
    ):
        raise ValueError("Missing or inconsistent GPL-3.0-or-later license")


def validate(path, data, *, wheel):
    p = PurePosixPath(path)
    if p.is_absolute() or ".." in p.parts or "\\" in path:
        raise ValueError(f"Unsafe archive path {path}")
    if BLOCKED_STRINGS.search(data) and path != "scripts/check_dist.py":
        raise ValueError(f"Check local path or sensitive material in {path}")
    prefix = "blender_studio_mcp" if wheel else "src/blender_studio_mcp"
    if path.startswith(prefix + "/") and p.suffix == ".py":
        reference = ROOT / ("src" if wheel else ".") / p
        if reference.read_bytes() != data:
            raise ValueError(f"Stale Python file: {path}")
        return
    if wheel:
        allowed = path.startswith(f"blender_studio_mcp-{VERSION}.dist-info/") and p.name in {
            "METADATA",
            "WHEEL",
            "RECORD",
            "entry_points.txt",
            "top_level.txt",
            "LICENSE",
        }
    else:
        allowed = (
            path in ALLOWED_ROOT
            or (p.parts[0] in AREAS and p.suffix in AREAS[p.parts[0]])
            or (
                path.startswith("src/blender_studio_mcp.egg-info/")
                and p.name
                in {
                    "PKG-INFO",
                    "requires.txt",
                    "dependency_links.txt",
                    "SOURCES.txt",
                    "entry_points.txt",
                    "top_level.txt",
                }
            )
        )
    if not allowed:
        raise ValueError(f"Unexpected member: {path}")


def inspect(folder):
    paths = [*folder.glob("*.whl"), *folder.glob("*.tar.gz")]
    if {p.name for p in paths} != {
        f"blender_studio_mcp-{VERSION}-py3-none-any.whl",
        f"blender_studio_mcp-{VERSION}.tar.gz",
    }:
        raise ValueError("Expected one exact-version wheel and sdist in a clean directory")
    sources = {
        p.relative_to(ROOT / "src").as_posix()
        for p in (ROOT / "src/blender_studio_mcp").rglob("*.py")
    }
    wheel, archive = paths
    with ZipFile(wheel) as z:
        if z.testzip() or not sources.issubset(z.namelist()):
            raise ValueError("Invalid or incomplete wheel")
        check_license(z.read(f"{DIST_INFO}/METADATA"), z.read(f"{DIST_INFO}/licenses/LICENSE"))
        for path in z.namelist():
            validate(path, z.read(path), wheel=True)
    with tarfile.open(archive) as t:
        base = f"blender_studio_mcp-{VERSION}/"
        check_license(
            t.extractfile(base + "PKG-INFO").read(), t.extractfile(base + "LICENSE").read()
        )
        found = set()
        for member in t:
            if member.isdir():
                continue
            if not member.isfile() or not member.name.startswith(f"blender_studio_mcp-{VERSION}/"):
                raise ValueError("Invalid source member")
            path = member.name.split("/", 1)[1]
            validate(path, t.extractfile(member).read(), wheel=False)
            found.add(path)
        required = {"src/" + name for name in sources} | {
            "server.json",
            "README.en.md",
            "README.ko.md",
            "CONTRIBUTING.md",
            "README.md",
            "uv.lock",
            "SECURITY.md",
            "THIRD_PARTY.md",
        }
        if not required <= found:
            raise ValueError(f"Missing files {required - found}")
    sums = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in paths)
    (folder / "SHA256SUMS").write_text(sums)
    print(sums, end="")


if __name__ == "__main__":
    inspect(Path(sys.argv[1] if len(sys.argv) > 1 else "dist"))
