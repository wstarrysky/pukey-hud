"""Synthetic desktop feed and CLI compatibility tests. No browser or game."""
import io
import shutil
import subprocess
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

from pukey import panel_server as panel


class PanelObserverTests(unittest.TestCase):
    def handler(self, external):
        with patch.object(panel.ThreadingHTTPServer, "__init__", return_value=None):
            server = panel.PanelServer(0, external_live=external)
        handler = object.__new__(panel.Handler)
        handler.server = server
        handler.allowed = lambda: True
        handler.reply = Mock()
        handler.path = "/"
        handler.do_GET()
        self.assertEqual(b"data-desktop-feed" in handler.reply.call_args.args[0], external)
        return handler

    def test_desktop_never_samples_or_records(self):
        with patch.object(panel, "Session", side_effect=AssertionError("extra reader")), \
             patch.object(panel, "emit", side_effect=AssertionError("extra publication")):
            h = self.handler(True)
            h.server.auto_read(None, 0)
            h.headers = Mock()
            h.headers.get_content_type.return_value = "application/json"
            h.headers.get.side_effect = {"Content-Length":"2"}.get
            h.rfile = io.BytesIO(b"{}")
            h.path = "/api/live"
            h.do_POST()
            self.assertEqual(h.reply.call_args.args[1],409)
            h.connection, h.wfile = Mock(), io.BytesIO()
            h.send_response, h.send_header, h.end_headers, h._listen = Mock(), Mock(), Mock(), Mock()
            with patch.object(panel.feed, "subscribe", return_value=nullcontext(("db","signal"))):
                h._stream("after=8&live=1")
            h._listen.assert_called_once_with("db","signal",8,False)

    def test_standalone_panel_keeps_its_sampler(self):
        with (patch.object(panel, "Session") as session, patch.object(panel, "emit") as emit,
              patch.object(panel.feed, "payloads", return_value=[])):
            h = self.handler(False)
            h.server.auto_read(None, 0)
            session.return_value.observe.assert_called_once()
            session.return_value.describe.assert_called_once_with(
                session.return_value.observe.return_value, {"record":True,"follow_strategy":True})
            emit.assert_called_once()

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for the page controller")
    def test_following_manual_advice_and_stale_replay(self):
        subprocess.run(["node",str(Path(__file__).with_name("panel_observer.cjs"))],
                       check=True, timeout=15)
