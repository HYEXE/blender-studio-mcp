# SPDX-License-Identifier: GPL-3.0-or-later
"""Durable, explicitly requested still deliveries in an owner-private spool."""

import asyncio
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

ID = "^[a-z][a-z0-9_-]{0,47}$"
TERMINAL = {"completed", "cancelled", "failed", "interrupted"}
FILES = ("hero.png", "macro.png")


class Delivery(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    path: str = Field(min_length=1, max_length=4096)
    hero: str = Field(default="Hero", min_length=1, max_length=128)
    macro: str = Field(default="Macro", min_length=1, max_length=128)
    width: int = Field(default=960, ge=64, le=8192)
    height: int = Field(default=640, ge=64, le=8192)
    samples: int = Field(default=24, ge=1, le=1024)
    correct: bool = True
    roi: list[float] = Field(
        default_factory=lambda: [0.2, 0.2, 0.6, 0.6], min_length=4, max_length=4
    )

    @model_validator(mode="after")
    def valid(self):
        path = Path(self.path)
        if not path.is_absolute() or path.suffix != ".blend" or not path.parent.is_dir():
            raise ValueError("Use a new absolute .blend path in an existing private folder")
        x, y, w, h = self.roi
        if self.hero == self.macro or not (
            x >= 0 and y >= 0 and w > 0 and h > 0 and x + w <= 1 and y + h <= 1
        ):
            raise ValueError("Use distinct cameras and a normalized xywh region")
        self.path = str(path.parent.resolve() / path.name)
        return self


def _write(path, data):
    # Only the job owner writes state. Readers never see partial JSON.
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        temp = Path(folder) / "new"
        with temp.open("x", encoding="utf-8") as f:
            json.dump(data, f, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)


def _read(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing or unsafe job record")
    return json.loads(path.read_text(encoding="utf-8"))


def _mark(job, state, **meta):
    _write(
        job / "status.json",
        {"job_id": job.name[4:], "state": state, "updated": time.time(), **meta},
    )


def _hash(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _outputs(dest):
    return [dest, *(dest.with_name(n) for n in FILES)]


def _unused(paths):
    if any(p.exists() or p.is_symlink() for p in paths):
        raise FileExistsError("Use three new output names")


@contextmanager
def _lease(path):
    """OS releases the lock if a supervisor exits abnormally."""
    with path.open("a+b") as f:
        if os.name == "nt":
            import msvcrt

            if not f.tell():
                f.write(b"0")
                f.flush()
            f.seek(0)
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as e:
                if e.errno != 13:
                    raise
                yield False
                return
        else:
            import fcntl

            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                yield False
                return
        yield True


def _decision(job, choice):
    """Cancellation and publication compete for one atomic decision."""
    with tempfile.TemporaryDirectory(dir=job) as tmp:
        proposed = Path(tmp) / choice
        proposed.write_text(choice, encoding="ascii")
        try:
            os.link(proposed, job / "decision")
            return True
        except FileExistsError:
            return False


def _cancelled(job):
    f = job / "decision"
    return f.exists() and f.read_text(encoding="ascii") == "cancel"


class Jobs:
    def __init__(self, root, blender):
        root = Path(root)
        if not root.is_absolute() or root.is_symlink():
            raise ValueError("STUDIO_JOB_DIR must be an absolute private directory")
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.root = root.resolve()
        self.blender = blender

    def _job(self, key):
        if not isinstance(key, str) or not re.fullmatch(ID, key):
            raise ValueError("Use a short lowercase job ID")
        job = self.root / ("job-" + key)
        if job.is_symlink():
            raise ValueError("Invalid job folder")
        return job

    def status(self, key):
        job = self._job(key)
        if not job.is_dir():
            raise ValueError("Unknown job ID")
        if not (job / "status.json").exists():
            return {
                "job_id": key,
                "state": "interrupted" if time.time() - job.stat().st_mtime > 180 else "submitting",
            }
        state = _read(job / "status.json")
        if state["state"] in ("queued", "rendering", "publishing"):
            with _lease(job / "owner.lock") as free:
                if free:
                    state = _read(job / "status.json")
                    if state["state"] not in TERMINAL:
                        _mark(
                            job,
                            "interrupted",
                            error="Worker stopped. Inspect outputs before any new job.",
                        )
                        return _read(job / "status.json")
            if (job / "progress.json").exists():
                state["progress"] = _read(job / "progress.json")
        elif state["state"] in ("starting", "snapshot") and time.time() - state["updated"] > 420:
            state["state"] = "interrupted"
        if state["state"] not in TERMINAL and _cancelled(job):
            state["state"] = "cancelling"
        return state

    async def wait(self, key, seconds):
        until = time.monotonic() + seconds
        while True:
            state = self.status(key)
            left = until - time.monotonic()
            if state["state"] in TERMINAL or left <= 0:
                return state
            await asyncio.sleep(min(0.25, left))

    def cancel(self, key):
        state = self.status(key)
        if state["state"] not in TERMINAL:
            _decision(self._job(key), "cancel")
        return self.status(key)

    def _launch(self, job, checksum):
        worker = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "blender_studio_mcp.jobs",
                str(job),
                self.blender,
                checksum,
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )
        threading.Thread(target=worker.wait, daemon=True).start()

    async def submit(self, key, options, snapshot):
        job = self._job(key)
        config = Delivery.model_validate(options).model_dump()
        if job.exists():
            if _read(job / "request.json") != config:
                raise ValueError("Job ID is bound to different delivery settings")
            return self.status(key)
        dest = Path(config["path"])
        _unused(_outputs(dest))
        # Atomic reservation includes the request. Concurrent callers can only observe it.
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            stage = Path(tmp) / "reservation"
            stage.mkdir(mode=0o700)
            _write(stage / "request.json", config)
            try:
                stage.rename(job)
            except OSError:
                if not job.is_dir() or job.is_symlink() or _read(job / "request.json") != config:
                    raise
                return self.status(key)
        _mark(job, "snapshot")
        try:
            source = job / "input.blend"
            await snapshot(source, config)
            if _cancelled(job):
                _mark(job, "cancelled")
            else:
                checksum = await asyncio.to_thread(_hash, source)
                _mark(job, "starting")
                self._launch(job, checksum)
        except asyncio.CancelledError:
            _mark(job, "interrupted", error="Snapshot interrupted. Do not replay.")
            raise
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            _mark(job, "failed", error=str(exc)[:300])
            raise
        return self.status(key)


def _render(job, blender, checksum, options):
    dest = Path(options.path)
    outputs = _outputs(dest)
    _unused(outputs)
    source = job / "input.blend"
    if source.is_symlink() or _hash(source) != checksum:
        raise ValueError("Snapshot changed")
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        folder = Path(tmp)
        _mark(job, "rendering")
        script = Path(__file__).with_name("_job_render.py")
        with (
            (job / "worker.log").open("xb") as log,
            subprocess.Popen(
                [
                    blender,
                    "--background",
                    "--factory-startup",
                    "--disable-autoexec",
                    str(source),
                    "--python-exit-code",
                    "1",
                    "--python",
                    str(script),
                    "--",
                    str(job),
                    str(folder),
                ],
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
            ) as proc,
        ):
            deadline = time.monotonic() + 3600
            try:
                while proc.poll() is None:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("Background render exceeded one hour")
                    if _cancelled(job):
                        return _mark(job, "cancelled")
                    time.sleep(0.15)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
        if proc.returncode:
            raise RuntimeError("Background Blender failed. Check private worker.log")
        staged = _outputs(folder / dest.name)
        result = _read(folder / "receipt.json")
        if any(
            p.is_symlink() or not p.is_file() or p.stat().st_size != result["files"][p.name]
            for p in staged
        ):
            raise ValueError("Incomplete output")
        if not _decision(job, "publish"):
            return _mark(job, "cancelled")
        _mark(job, "publishing")
        # A job cannot overwrite files created after the snapshot.
        created = []
        try:
            for src, target in zip(staged, outputs, strict=True):
                os.link(src, target)
                created.append((src, target))
        except OSError:
            for src, target in reversed(created):
                if not target.is_symlink() and target.exists() and src.samefile(target):
                    target.unlink()
            raise
        _mark(job, "completed", result=result)


def supervise(job, blender, checksum):
    with _lease(job / "owner.lock") as owner:
        if not owner or _read(job / "status.json")["state"] != "starting":
            return
        try:
            options = Delivery.model_validate(_read(job / "request.json"))
            _mark(job, "queued")
            while not _cancelled(job):
                with _lease(job.parent / "render.lock") as available:
                    if available:
                        _render(job, blender, checksum, options)
                        return
                time.sleep(0.2)
            _mark(job, "cancelled")
        except (OSError, RuntimeError, KeyError, ValueError, TypeError) as exc:
            _mark(job, "failed", error=str(exc)[:300])


if __name__ == "__main__":
    supervise(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
