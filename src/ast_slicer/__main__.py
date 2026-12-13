"""Command-line interface and token-reduction benchmark for ast-context-slicer."""

from __future__ import annotations

import argparse
import json
import sys

from ast_slicer.mcp_server import MCPServer
from ast_slicer.slicer import SlicerEngine


def _print_benchmark(report: dict[str, object]) -> None:
    print("\nAST Context Slicer - Real Repository Benchmark")
    print("=" * 64)
    print(f"Root directory         : {report['root']}")
    print(f"Source files analyzed  : {report['files_analyzed']}")
    print(f"AST symbols extracted  : {report['total_symbols']}")
    print("-" * 64)
    print(f"Raw full-file tokens   : {report['full_tokens']:,}")
    print(
        f"AST outline tokens     : {report['outline_tokens']:,} "
        f"({report['outline_reduction_pct']}% saved)"
    )
    print(
        f"Avg single-symbol read : {report['avg_symbol_slice_tokens']:,} "
        f"({report['avg_symbol_reduction_pct']}% saved)"
    )
    print("-" * 64)
    langs = report.get("languages") or {}
    if isinstance(langs, dict):
        for lang, stats in sorted(langs.items()):
            full_t = stats["full_tokens"]
            out_t = stats["outline_tokens"]
            saved = round((1.0 - out_t / full_t) * 100.0, 1) if full_t > 0 else 0.0
            print(
                f"  {lang:<12} | {stats['files']:>3} files | {stats['symbols']:>4} symbols | "
                f"{full_t:>7,} -> {out_t:>6,} tok ({saved}% saved)"
            )
    print()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ast-slicer", description="Zero-dependency AST code slicer for AI agents")
    parser.add_argument("--data-dir", default="", help="Optional telemetry directory")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_out = sub.add_parser("outline", help="Print AST symbol outline for a file")
    p_out.add_argument("path")

    p_read = sub.add_parser("read", help="Extract one symbol from a file")
    p_read.add_argument("path")
    p_read.add_argument("symbol")
    p_read.add_argument("--context", type=int, default=0)

    p_search = sub.add_parser("search", help="Search symbols across a directory")
    p_search.add_argument("root_dir")
    p_search.add_argument("query")
    p_search.add_argument("--kind", default="")

    p_imp = sub.add_parser("impact", help="Analyze call sites & definitions of a symbol")
    p_imp.add_argument("root_dir")
    p_imp.add_argument("symbol")

    p_bench = sub.add_parser("benchmark", help="Measure real token savings on a repository")
    p_bench.add_argument("root_dir", nargs="?", default=".")
    p_bench.add_argument("--json", action="store_true", dest="as_json")

    sub.add_parser("serve", help="Run JSON-RPC 2.0 MCP stdio server")

    args = parser.parse_args(argv)
    engine = SlicerEngine(data_dir=args.data_dir or None)

    if args.cmd == "serve":
        MCPServer(engine).serve_stdio()
        return 0
    if args.cmd == "outline":
        print(json.dumps(engine.outline_file(args.path), indent=2))
        return 0
    if args.cmd == "read":
        res = engine.read_symbol(args.path, args.symbol, context_lines=args.context)
        print(res["code"])
        sav = res["savings"]
        print(
            f"\n# [ast-slicer] {res['symbol']} ({res['start_line']}-{res['end_line']}/"
            f"{res['total_file_lines']} lines) | saved {sav['reduction_pct']}% tokens",
            file=sys.stderr,
        )
        return 0
    if args.cmd == "search":
        print(json.dumps(engine.search_symbols(args.root_dir, args.query, kind=args.kind), indent=2))
        return 0
    if args.cmd == "impact":
        print(json.dumps(engine.impact_radius(args.root_dir, args.symbol), indent=2))
        return 0
    if args.cmd == "benchmark":
        rep = engine.benchmark_directory(args.root_dir)
        if args.as_json:
            print(json.dumps(rep, indent=2))
        else:
            _print_benchmark(rep)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
