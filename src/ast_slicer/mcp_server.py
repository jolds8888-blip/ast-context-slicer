"""Zero-dependency newline-delimited JSON-RPC 2.0 MCP stdio server for AST slicing."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from ast_slicer import __version__
from ast_slicer.slicer import SlicerEngine


def tool_definitions() -> list[dict[str, Any]]:
    """Returns MCP tool schemas advertised during tools/list."""
    return [
        {
            "name": "outline_file",
            "description": (
                "Parse a source file with AST/structural parsing and return ONLY symbol names, "
                "signatures, docstrings, and line ranges - cutting initial read tokens by ~80%."
            ),
            "inputSchema": {
                "type": "object",
                "required": ["path"],
                "properties": {
                    "path": {"type": "string", "description": "Absolute or relative file path."},
                    "include_docstrings": {"type": "boolean", "default": True},
                },
            },
        },
        {
            "name": "read_symbol",
            "description": (
                "Extract the exact source lines of one function, class, struct, or method "
                "(e.g. 'SlicerEngine.read_symbol' or 'HandleBotCommand') instead of reading the whole file."
            ),
            "inputSchema": {
                "type": "object",
                "required": ["path", "symbol"],
                "properties": {
                    "path": {"type": "string"},
                    "symbol": {"type": "string"},
                    "context_lines": {"type": "integer", "default": 0},
                },
            },
        },
        {
            "name": "read_symbols_batch",
            "description": "Slice up to 20 symbols across multiple files in a single MCP round-trip.",
            "inputSchema": {
                "type": "object",
                "required": ["items"],
                "properties": {
                    "items": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": ["path", "symbol"],
                            "properties": {
                                "path": {"type": "string"},
                                "symbol": {"type": "string"},
                                "context_lines": {"type": "integer", "default": 0},
                            },
                        },
                    }
                },
            },
        },
        {
            "name": "search_symbols",
            "description": "Search AST symbol names and signatures across a project tree.",
            "inputSchema": {
                "type": "object",
                "required": ["root_dir", "query"],
                "properties": {
                    "root_dir": {"type": "string"},
                    "query": {"type": "string"},
                    "kind": {"type": "string", "description": "Optional filter: class, function, method, struct, interface."},
                    "max_results": {"type": "integer", "default": 40},
                },
            },
        },
        {
            "name": "impact_radius",
            "description": (
                "Map every definition and call-site/reference of a symbol across a repository "
                "with enclosing function names before making edits."
            ),
            "inputSchema": {
                "type": "object",
                "required": ["root_dir", "symbol"],
                "properties": {
                    "root_dir": {"type": "string"},
                    "symbol": {"type": "string"},
                    "max_files": {"type": "integer", "default": 400},
                },
            },
        },
        {
            "name": "get_savings_report",
            "description": "Report cumulative context tokens saved across outline_file, read_symbol, and impact_radius calls.",
            "inputSchema": {"type": "object", "properties": {}},
        },
    ]


class MCPServer:
    """Dispatches MCP JSON-RPC 2.0 requests against a SlicerEngine instance."""

    def __init__(self, engine: SlicerEngine) -> None:
        self.engine = engine

    def handle_request(self, req: dict[str, Any]) -> dict[str, Any] | None:
        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        # Notifications carry no id and expect no reply
        if req_id is None:
            return None

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "ast-context-slicer", "version": __version__},
                },
            }

        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}

        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tool_definitions()}}

        if method == "tools/call":
            name = str(params.get("name", ""))
            args = params.get("arguments") or {}
            try:
                payload = self._call_tool(name, args)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(payload, indent=2)}],
                        "structuredContent": payload,
                    },
                }
            except Exception as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "isError": True,
                        "content": [{"type": "text", "text": str(exc)}],
                    },
                }

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    def _call_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "outline_file":
            return self.engine.outline_file(
                path=str(args["path"]),
                include_docstrings=bool(args.get("include_docstrings", True)),
            )
        if name == "read_symbol":
            return self.engine.read_symbol(
                path=str(args["path"]),
                symbol=str(args["symbol"]),
                context_lines=int(args.get("context_lines", 0) or 0),
            )
        if name == "read_symbols_batch":
            items = args.get("items") or []
            return self.engine.read_symbols_batch(list(items))
        if name == "search_symbols":
            return self.engine.search_symbols(
                root_dir=str(args["root_dir"]),
                query=str(args.get("query", "")),
                kind=str(args.get("kind", "")),
                max_results=int(args.get("max_results", 40) or 40),
            )
        if name == "impact_radius":
            return self.engine.impact_radius(
                root_dir=str(args["root_dir"]),
                symbol=str(args["symbol"]),
                max_files=int(args.get("max_files", 400) or 400),
            )
        if name == "get_savings_report":
            return self.engine.get_savings_report()
        raise ValueError(f"Unknown tool: {name}")

    def serve_stdio(self) -> None:
        """Runs blocking JSON-RPC 2.0 loop over stdin/stdout."""
        for raw_line in sys.stdin:
            line = raw_line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
            except json.JSONDecodeError:
                err_resp = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": "Parse error"},
                }
                sys.stdout.write(json.dumps(err_resp) + "\n")
                sys.stdout.flush()
                continue
            resp = self.handle_request(req)
            if resp is not None:
                sys.stdout.write(json.dumps(resp) + "\n")
                sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AST Context Slicer MCP Stdio Server")
    parser.add_argument("--data-dir", default="", help="Persistent plugin data directory for stats")
    args = parser.parse_args(argv)
    server = MCPServer(SlicerEngine(data_dir=args.data_dir or None))
    server.serve_stdio()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
