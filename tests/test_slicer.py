"""Comprehensive unit and MCP integration tests for ast-context-slicer."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ast_slicer.mcp_server import MCPServer
from ast_slicer.parsers import parse_file_symbols
from ast_slicer.slicer import SlicerEngine


SAMPLE_PY = '''"""Sample module."""

class VideoEngine:
    """Renders effects."""

    @staticmethod
    def _helper(x: int) -> int:
        return x * 2

    def render_frame(self, idx: int, scale: float = 1.0) -> str:
        """Render one frame."""
        val = self._helper(idx)
        return f"frame-{val}-{scale}"


def loudnorm_pass(src: str, target_lufs: float = -14.0) -> dict[str, str]:
    """Two-pass LUFS normalizer."""
    return {"src": src, "lufs": str(target_lufs)}
'''

SAMPLE_GO = '''package server

type Store struct {
    Dir string
}

// HandleWebhook processes braces in comments: { }
func (s *Store) HandleWebhook(payload string) error {
    msg := "{ok: true}"
    if payload == msg {
        return nil
    }
    return nil
}

func Ping() string {
    return "pong"
}
'''

SAMPLE_TS = '''export interface MissionProps {
  id: string;
}

export async function dispatchAlert(title: string): Promise<boolean> {
  const sample = "{not a closing brace}";
  return title.length > 0 && sample.length > 0;
}
'''


class TestAstContextSlicer(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.py_file = self.root / "engine.py"
        self.go_file = self.root / "bridge.go"
        self.ts_file = self.root / "alert.ts"
        self.md_file = self.root / "GUIDE.md"
        self.py_file.write_text(SAMPLE_PY, encoding="utf-8")
        self.go_file.write_text(SAMPLE_GO, encoding="utf-8")
        self.ts_file.write_text(SAMPLE_TS, encoding="utf-8")
        self.md_file.write_text("# Top\nhello\n## Sub\nworld\n", encoding="utf-8")
        self.engine = SlicerEngine(data_dir=self.root / "state")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_python_ast_signatures_and_decorators(self) -> None:
        spans = parse_file_symbols(self.py_file)
        names = [s.qualname for s in spans]
        self.assertEqual(names, ["VideoEngine", "VideoEngine._helper", "VideoEngine.render_frame", "loudnorm_pass"])
        helper = spans[1]
        self.assertEqual(helper.start_line, 6)  # includes @staticmethod decorator
        self.assertIn("-> int", helper.signature)

    def test_go_and_ts_brace_tracking_ignores_strings_and_comments(self) -> None:
        go_spans = parse_file_symbols(self.go_file)
        go_names = [s.qualname for s in go_spans]
        self.assertEqual(go_names, ["Store", "Store.HandleWebhook", "Ping"])
        self.assertEqual(go_spans[1].end_line, 14)

        ts_spans = parse_file_symbols(self.ts_file)
        self.assertEqual([s.qualname for s in ts_spans], ["MissionProps", "dispatchAlert"])

    def test_outline_read_impact_and_savings(self) -> None:
        outline = self.engine.outline_file(self.py_file)
        self.assertEqual(outline["symbol_count"], 4)

        sliced = self.engine.read_symbol(self.py_file, "VideoEngine.render_frame")
        self.assertIn("def render_frame", sliced["code"])
        self.assertNotIn("loudnorm_pass", sliced["code"])
        self.assertGreater(sliced["savings"]["reduction_pct"], 0)

        batch = self.engine.read_symbols_batch(
            [
                {"path": str(self.py_file), "symbol": "loudnorm_pass"},
                {"path": str(self.go_file), "symbol": "Store.HandleWebhook"},
            ]
        )
        self.assertEqual(batch["count"], 2)
        self.assertEqual(batch["errors"], [])

        impact = self.engine.impact_radius(self.root, "_helper")
        self.assertEqual(impact["definition_count"], 1)
        self.assertGreaterEqual(impact["reference_count"], 2)

        bench = self.engine.benchmark_directory(self.root)
        self.assertEqual(bench["files_analyzed"], 4)
        self.assertGreater(bench["outline_reduction_pct"], 0)

    def test_mcp_json_rpc_lifecycle(self) -> None:
        srv = MCPServer(self.engine)
        init_resp = srv.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertIsNotNone(init_resp)
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], "ast-context-slicer")

        # Notification should return None
        self.assertIsNone(srv.handle_request({"jsonrpc": "2.0", "method": "notifications/initialized"}))

        list_resp = srv.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tool_names = [t["name"] for t in list_resp["result"]["tools"]]
        self.assertIn("outline_file", tool_names)
        self.assertIn("read_symbol", tool_names)
        self.assertIn("impact_radius", tool_names)

        call_resp = srv.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "read_symbol",
                    "arguments": {"path": str(self.go_file), "symbol": "Ping"},
                },
            }
        )
        body = json.loads(call_resp["result"]["content"][0]["text"])
        self.assertEqual(body["symbol"], "Ping")


if __name__ == "__main__":
    unittest.main()
