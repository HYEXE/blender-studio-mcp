import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from jsonschema import Draft202012Validator
from pydantic import ValidationError

from blender_studio_mcp.jobs import Delivery, Jobs, _decision, _lease, _mark, supervise
from blender_studio_mcp.production import inventory
from blender_studio_mcp.server import Studio


class JobTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.options = {"path": str(self.tmp / "camera.blend")}
        self.root = self.tmp / "private"
        self.jobs = Jobs(self.root, "blender")

    async def snapshot(self, path, _):
        path.write_bytes(b"test snapshot")

    def test_directory_and_ids(self):
        with self.assertRaises(ValueError):
            Jobs("local", "blender")
        for key in ("foo/../../x", "id\n", "", "A", "a" * 49):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.jobs.status(key)

    def test_schema_and_defaults(self):
        for tool in inventory("asset", True, jobs=True):
            Draft202012Validator.check_schema(tool.inputSchema)
        self.assertTrue(Delivery.model_validate(self.options).correct)
        self.assertFalse(Delivery.model_validate({**self.options, "correct": False}).correct)
        for bad in (
            {"hero": "Macro"},
            {"samples": True},
            {"code": "x"},
            {"roi": [0.5, 0, 0.9, 1]},
            {"path": "foo.blend"},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                Delivery.model_validate({**self.options, **bad})

    async def test_trust_and_isolation(self):
        for trusted, task in ((False, "asset"), (True, "motion"), (True, None)):
            session = AsyncMock()
            studio = Studio(session, trusted, task=task, jobs=self.jobs)
            reply = await studio.handle("execute", {"job_id": "a", "delivery": self.options})
            self.assertTrue(reply.isError)
            session.call_tool.assert_not_awaited()
        self.assertFalse(list(self.root.iterdir()))

    async def test_duplicate_and_conflicting_request(self):
        event = asyncio.Event()

        async def pause(path, config):
            await event.wait()
            await self.snapshot(path, config)

        with patch.object(self.jobs, "_launch") as launch:
            task = asyncio.create_task(self.jobs.submit("a", self.options, pause))
            await asyncio.sleep(0)
            other = Jobs(self.root, "blender")
            self.assertEqual(
                (await other.submit("a", self.options, self.snapshot))["state"], "snapshot"
            )
            with self.assertRaises(ValueError):
                await other.submit("a", {**self.options, "width": 500}, self.snapshot)
            event.set()
            self.assertEqual((await task)["state"], "starting")
            launch.assert_called_once()
        with patch.object(self.jobs, "_launch") as relaunch:
            self.assertEqual(
                (await self.jobs.submit("a", self.options, self.snapshot))["state"], "starting"
            )
            relaunch.assert_not_called()

    async def test_queued_worker_lost(self):
        with patch.object(self.jobs, "_launch"):
            await self.jobs.submit("orphan", self.options, self.snapshot)
        job = self.root / "job-orphan"
        with _lease(job / "owner.lock") as holder:
            self.assertTrue(holder)
            _mark(job, "rendering")
            self.assertEqual(self.jobs.status("orphan")["state"], "rendering")
        self.assertEqual(self.jobs.status("orphan")["state"], "interrupted")

    async def test_cancel_before_launch(self):
        with patch.object(self.jobs, "_launch") as launch:

            async def cancel(path, options):
                await self.snapshot(path, options)
                self.assertEqual(self.jobs.cancel("test")["state"], "cancelling")

            self.assertEqual(
                (await self.jobs.submit("test", self.options, cancel))["state"], "cancelled"
            )
            launch.assert_not_called()

    async def test_no_publish_after_cancel(self):
        with patch.object(self.jobs, "_launch") as launch:
            await self.jobs.submit("test", self.options, self.snapshot)
        job = launch.call_args.args[0]
        self.assertTrue(_decision(job, "cancel"))
        self.assertFalse(_decision(job, "publish"))
        supervise(job, "blender", launch.call_args.args[1])
        self.assertEqual(self.jobs.status("test")["state"], "cancelled")

    async def test_changed_snapshot_fails_closed(self):
        with patch.object(self.jobs, "_launch") as launch:
            await self.jobs.submit("test", self.options, self.snapshot)
        job, checksum = launch.call_args.args
        (job / "input.blend").write_bytes(b"changed")
        with patch("subprocess.Popen") as process:
            supervise(job, "blender", checksum)
            process.assert_not_called()
        self.assertEqual(self.jobs.status("test")["state"], "failed")

    async def test_existing_file_retained(self):
        file = self.tmp / "hero.png"
        file.write_bytes(b"kept")
        with self.assertRaises(FileExistsError):
            await self.jobs.submit("test", self.options, self.snapshot)
        self.assertEqual(file.read_bytes(), b"kept")

    async def test_mixed_inputs_rejected(self):
        session = AsyncMock()
        studio = Studio(session, True, task="asset", jobs=self.jobs)
        for tool, params in (
            ("execute", {"delivery": self.options, "job_id": "a", "code": "x"}),
            ("execute", {"cancel_job": "x", "job_id": "a"}),
            ("observe", {"job_id": "a", "target": "object"}),
            ("observe", {"wait_seconds": 999}),
        ):
            self.assertTrue((await studio.handle(tool, params)).isError)
        session.call_tool.assert_not_awaited()
