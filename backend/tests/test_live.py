import asyncio
import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch

from tracker_mcp import live, server


class TrackerLiveTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        storage = tempfile.TemporaryDirectory()
        self.addCleanup(storage.cleanup)
        environment = patch.dict(os.environ, {"LOCALAPPDATA": storage.name})
        environment.start()
        self.addCleanup(environment.stop)
        self.session = self.make_session("1")
        self.tab = "a" * 32

    def make_session(self, digit):
        session = live._directory() / (digit * 32)
        session.mkdir(parents=True)
        (session / "ready").touch()
        (session / "active").touch()
        return session

    async def pending(self, count):
        for _ in range(250):
            requests = list(self.session.glob("*.req"))
            if len(requests) == count:
                return requests
            await asyncio.sleep(0.01)
        self.fail("Missing Tracker request")

    def respond(self, request, payload):
        request.unlink()
        draft = request.with_suffix(".part")
        draft.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf8")
        draft.rename(request.with_suffix(".json"))

    async def test_active_window_ignores_stale_and_disabled_sessions(self):
        second = self.make_session("2")
        old = time.time() - 60
        os.utime(self.session / "active", (old, old))
        self.assertEqual(live._active_session(), second)
        os.utime(second / "ready", (old, old))
        self.assertEqual(live._active_session(), self.session)
        (live._directory() / "disabled").touch()
        with self.assertRaisesRegex(ConnectionError, "关闭"):
            await server.get_tracker_live_state()
        (live._directory() / "disabled").unlink()
        (self.session / "ready").unlink()
        with self.assertRaises(ConnectionError):
            await server.get_tracker_live_state()

    async def test_tools_use_distinct_atomic_replies_and_remove_them(self):
        tools = {tool.name for tool in await server.mcp.list_tools()}
        self.assertTrue({"get_tracker_live_state", "read_tracker_live_track", "seek_tracker_live_frame",
                         "select_tracker_live_track"}.issubset(tools))
        calls = asyncio.gather(server.get_tracker_live_state(), server.read_tracker_live_track(self.tab, 7, 2, 50),
                               server.seek_tracker_live_frame(self.tab, 12), server.select_tracker_live_track(self.tab, 7))
        for request in await self.pending(4):
            deadline, command = request.read_text(encoding="ascii").split(" ", 1)
            self.assertGreater(int(deadline), time.time() * 1000)
            self.respond(request, {"command": command, "track": "球"})
        results = await calls
        self.assertEqual([result["command"] for result in results], [
            "state", f"track {self.tab} 7 2 50", f"seek {self.tab} 12", f"select {self.tab} 7"])
        self.assertEqual(results[1]["track"], "球")
        self.assertEqual({path.name for path in self.session.iterdir()}, {"active", "ready"})

    async def test_invalid_requests_and_expired_commands_do_not_leave_work(self):
        for arguments in [("seek", "../", 4), ("track", self.tab, 7, 0, 501), ("select", self.tab, -1),
                          ("seek", self.tab, 2**31), ("unrecognized", self.tab)]:
            with self.assertRaises(ValueError):
                live.request(*arguments)
        with patch.object(live, "_TIMEOUT", 0.1), self.assertRaises(TimeoutError):
            await server.seek_tracker_live_frame(self.tab, 5)
        self.assertEqual({path.name for path in self.session.iterdir()}, {"active", "ready"})

    async def test_stale_tab_error_reaches_caller(self):
        task = asyncio.create_task(server.seek_tracker_live_frame(self.tab, 3))
        request, = await self.pending(1)
        self.respond(request, {"error": "标签页已变化"})
        with self.assertRaisesRegex(ValueError, "标签页已变化"):
            await task
