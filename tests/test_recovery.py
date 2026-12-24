import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from blender_studio_mcp.recovery import Journal, recover
from blender_studio_mcp.server import Studio, output

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from independent import command
from multidomain import DOMAINS, brief


class RecoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.journal = Journal(self.root, keep=2)

    async def save(self, code):
        path = self.journal.root / f"restore-{self.journal.sequence:08d}.blend"
        self.assertIn(path.name, code)
        data = f"scene {self.journal.sequence}".encode()
        path.write_bytes(data)
        return {"file": path.name, "bytes": len(data)}

    async def test_retention_and_torn_latest(self):
        j = self.journal
        for _ in range(4):
            await j.capture(self.save)
        self.assertEqual(len(list(j.root.glob("*.blend"))), 2)
        (j.root / "restore-00000004.blend").write_bytes(b"corrupt")
        (j.root / "restore-00000005.json").write_text("{")
        result = recover(j.root, self.root / "copy.blend")
        self.assertEqual(len(result["skipped"]), 2)
        self.assertEqual((self.root / "copy.blend").read_bytes(), b"scene 3")
        with self.assertRaises(FileExistsError):
            recover(j.root, self.root / "copy.blend")

    async def test_session_isolation(self):
        j = self.journal
        await j.capture(self.save)
        other = Journal(self.root)
        self.assertNotEqual(other.root, j.root)
        with self.assertRaises(ValueError):
            recover(other.root)
        with self.assertRaises(ValueError):
            recover(j.root, j.root / "restored.blend")

    async def test_refuse_substitution(self):
        j = self.journal
        await j.capture(self.save)
        original = j.root / "restore-00000001.blend"
        copy = self.root / "source"
        original.rename(copy)
        original.symlink_to(copy)
        with self.assertRaises(ValueError):
            recover(j.root)
        for _ in range(2):
            await j.capture(self.save)
        self.assertTrue(original.is_symlink())
        self.assertEqual(copy.read_bytes(), b"scene 1")

    async def test_no_record_without_ack(self):
        j = self.journal
        with self.assertRaises(ValueError):
            await j.capture(AsyncMock(return_value={"file": "wrong", "bytes": 1}))
        self.assertIsNone(j.latest)
        self.assertFalse(list(j.root.glob("*.json")))

    async def test_first_save_failure_blocks_edit(self):
        backend = AsyncMock()
        backend.call_tool.side_effect = ConnectionError()
        result = await Studio(backend, True, journal=self.journal).handle(
            "execute", {"code": "result={}"}
        )
        self.assertTrue(result.isError)
        self.assertIn("No edit sent", result.content[0].text)
        backend.call_tool.assert_awaited_once()
        self.assertIn("checkpoint", backend.call_tool.await_args.args[1]["code"])

    async def test_uncertain_reply_never_replays(self):
        backend = AsyncMock()
        j = self.journal
        await j.capture(self.save)
        backend.call_tool.side_effect = TimeoutError()
        result = await Studio(backend, True, journal=j).handle("execute", {"code": "result={}"})
        self.assertIn(j.latest, result.content[0].text)
        backend.call_tool.assert_awaited_once()

    async def test_post_save_error_is_distinct(self):
        j = self.journal
        await j.capture(self.save)
        backend = AsyncMock()
        backend.call_tool.side_effect = [
            output({"status": "ok", "result": {"done": True}}),
            OSError("disk"),
        ]
        result = await Studio(backend, True, journal=j).handle("execute", {"code": "result={}"})
        self.assertTrue(result.isError)
        self.assertIn("Edit succeeded", result.content[0].text)
        self.assertEqual(backend.call_tool.await_count, 2)
        self.assertEqual(j.latest, "restore-00000001")

    async def test_budget_and_read_only(self):
        with self.assertRaises(ValueError):
            Studio(AsyncMock(), False, journal=self.journal)
        backend = AsyncMock()
        backend.call_tool.return_value = output({"status": "ok", "result": {}})
        studio = Studio(backend, True, max_executions=1)
        self.assertFalse((await studio.handle("execute", {"code": "result={}"})).isError)
        self.assertTrue((await studio.handle("execute", {"code": "result={}"})).isError)
        self.assertFalse((await studio.handle("observe", {})).isError)
        self.assertEqual(backend.call_tool.await_count, 2)

    def test_invalid_config(self):
        for keep in (1, 21):
            with self.assertRaises(ValueError):
                Journal(self.root, keep)
        with self.assertRaises(ValueError):
            Journal("relative")


class TrialTests(unittest.TestCase):
    def test_same_briefs_per_domain(self):
        self.assertEqual(len(set(map(brief, DOMAINS))), 4)
        for domain in DOMAINS:
            self.assertIn(b"preview.png", brief(domain))
        with self.assertRaises(ValueError):
            brief("../private")

    def test_pinned_model_and_separate_backend(self):
        with patch.dict(os.environ, {"BLENDER_PATH": "blender", "BLENDER_MCP_PORT": "5757"}):
            cmd = command(
                "RC2",
                Path.cwd(),
                "gpt-6.3-astra",
                "high",
                executable="installed",
                task="asset",
                recovery="/tmp/example",
            )
            self.assertIn('mcp_servers.blender.command="installed"', cmd)
            self.assertIn('mcp_servers.blender.env.STUDIO_RECOVERY_DIR="/tmp/example"', cmd)
            self.assertIn("gpt-6.3-astra", cmd)
