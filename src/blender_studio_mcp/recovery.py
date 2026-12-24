# SPDX-License-Identifier: GPL-3.0-or-later

"""Opt-in rolling snapshots for trusted local edits. Never replay a request."""

import argparse
import hashlib
import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

from .catalog import sdk_script

_LABEL = re.compile(r"^restore-([0-9]{8})\.json$")


def _hash(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _records(root):
    return sorted((p for p in root.iterdir() if _LABEL.fullmatch(p.name)), reverse=True)


def inspect_record(record):
    if not _LABEL.fullmatch(record.name) or record.is_symlink() or not record.is_file():
        raise ValueError("Invalid recovery record")
    meta = json.loads(record.read_text(encoding="utf-8"))
    path = record.with_suffix(".blend")
    if (
        not isinstance(meta, dict)
        or meta.get("file") != path.name
        or path.is_symlink()
        or not path.is_file()
        or path.stat().st_size != meta.get("bytes")
        or _hash(path) != meta.get("sha256")
    ):
        raise ValueError("Incomplete or changed recovery file")
    return meta


def recover(directory, output=None):
    """Choose the newest intact snapshot. Copy to a new standalone file only."""
    root = Path(directory)
    if not root.is_dir() or root.is_symlink():
        raise ValueError("Choose one recovery session directory")
    skipped = []
    for record in _records(root):
        try:
            meta = inspect_record(record)
        except (ValueError, OSError):
            skipped.append(record.name)
            continue
        if output is not None:
            dest = Path(output)
            if dest.suffix.lower() != ".blend" or dest.parent.resolve() == root.resolve():
                raise ValueError("Choose a new .blend outside the session directory")
            with tempfile.TemporaryDirectory(dir=dest.parent) as folder:
                staged = Path(folder) / "checked.blend"
                shutil.copyfile(record.with_suffix(".blend"), staged)
                if _hash(staged) != meta["sha256"]:
                    raise ValueError("Source changed during recovery")
                os.link(staged, dest)
        return {"checkpoint": meta, "skipped": skipped, "copied": output is not None}
    raise ValueError("No intact recovery checkpoint")


class Journal:
    def __init__(self, directory, keep=3):
        path = Path(directory)
        if not path.is_absolute() or path.is_symlink() or not 2 <= keep <= 20:
            raise ValueError("Use an absolute recovery directory and retain 2 to 20 snapshots")
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.root = Path(tempfile.mkdtemp(prefix="session-", dir=path))
        self.keep = keep
        self.sequence = 0
        self.latest = None
        self.owned = []

    async def capture(self, send):
        self.sequence += 1
        name = f"restore-{self.sequence:08d}"
        dest = self.root / (name + ".blend")
        code = sdk_script(f"result=studio.assembly.checkpoint({str(dest)!r})")
        info = await send(code)
        if (
            info.get("file") != dest.name
            or dest.is_symlink()
            or not dest.is_file()
            or not dest.stat().st_size
            or dest.stat().st_size != info.get("bytes")
        ):
            raise ValueError("Snapshot acknowledgement mismatch")
        meta = {
            "file": dest.name,
            "bytes": dest.stat().st_size,
            "sha256": _hash(dest),
            "created_ns": time.time_ns(),
        }
        record = dest.with_suffix(".json")
        with tempfile.TemporaryDirectory(dir=self.root) as folder:
            staged = Path(folder) / "manifest"
            with staged.open("x", encoding="utf-8") as handle:
                json.dump(meta, handle)
                handle.flush()
                os.fsync(handle.fileno())
            os.link(staged, record)
        self.latest = name
        self.owned.append((record, meta))
        while len(self.owned) > self.keep:
            old, expected = self.owned.pop(0)
            try:
                if inspect_record(old) == expected:
                    old.unlink()
                    old.with_suffix(".blend").unlink()
            except (ValueError, OSError):
                # Never remove a changed file, even when it is outside the rolling window.
                continue

    def hint(self):
        return (
            f"Last checkpoint: {self.root.name}/{self.latest}. Use blender-studio-recover on the session folder."
            if self.latest
            else "No confirmed checkpoint."
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(recover(args.session, args.output), indent=2))
    except (ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
