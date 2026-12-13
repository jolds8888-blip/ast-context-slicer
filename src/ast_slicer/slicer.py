"""Core AST slicing, cross-file impact radius, and token-savings telemetry."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
import time
from typing import Iterable

from ast_slicer.parsers import EXTENSION_LANGUAGE_MAP, SymbolSpan, detect_language, parse_file_symbols

IGNORED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        "dist",
        "build",
        "__pycache__",
        ".pytest_cache",
        ".venv",
        "venv",
        ".mypy_cache",
        ".next",
        "target",
        ".agy_sentinel",
    }
)


def estimate_tokens(text: str) -> int:
    """Fast deterministic token estimate calibrated for code (~3.8 chars/token)."""
    if not text:
        return 0
    return max(1, round(len(text) / 3.8))


@dataclass
class SavingsStats:
    """Cumulative context savings across tool invocations."""

    slices_served: int = 0
    full_file_tokens_avoided: int = 0
    sliced_tokens_returned: int = 0
    updated_at: str = ""

    @property
    def tokens_saved(self) -> int:
        return max(0, self.full_file_tokens_avoided - self.sliced_tokens_returned)

    @property
    def reduction_pct(self) -> float:
        if self.full_file_tokens_avoided <= 0:
            return 0.0
        return round((self.tokens_saved / self.full_file_tokens_avoided) * 100.0, 1)

    def to_dict(self) -> dict[str, object]:
        d = asdict(self)
        d["tokens_saved"] = self.tokens_saved
        d["reduction_pct"] = self.reduction_pct
        return d


def _iter_source_files(root: Path, max_files: int = 500) -> Iterable[Path]:
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS and not d.startswith("."))
        for fname in sorted(filenames):
            p = Path(dirpath) / fname
            if p.suffix.lower() not in EXTENSION_LANGUAGE_MAP:
                continue
            yield p
            count += 1
            if count >= max_files:
                return


class SlicerEngine:
    """Executes AST outlines, targeted symbol reads, impact lookups, and token accounting."""

    def __init__(self, data_dir: str | Path | None = None) -> None:
        base = Path(data_dir) if data_dir else (Path.home() / ".cache" / "ast-context-slicer")
        self.data_dir = base
        self.stats_path = self.data_dir / "savings_stats.json"
        self.stats = self._load_stats()

    def _load_stats(self) -> SavingsStats:
        try:
            raw = json.loads(self.stats_path.read_text(encoding="utf-8"))
            return SavingsStats(
                slices_served=int(raw.get("slices_served", 0)),
                full_file_tokens_avoided=int(raw.get("full_file_tokens_avoided", 0)),
                sliced_tokens_returned=int(raw.get("sliced_tokens_returned", 0)),
                updated_at=str(raw.get("updated_at", "")),
            )
        except Exception:
            return SavingsStats()

    def _save_stats(self) -> None:
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            self.stats.updated_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            tmp = self.stats_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.stats.to_dict(), indent=2), encoding="utf-8")
            os.replace(tmp, self.stats_path)
        except OSError:
            pass

    def _record_slice(self, full_tokens: int, returned_tokens: int) -> dict[str, object]:
        self.stats.slices_served += 1
        self.stats.full_file_tokens_avoided += full_tokens
        self.stats.sliced_tokens_returned += returned_tokens
        self._save_stats()
        saved = max(0, full_tokens - returned_tokens)
        pct = round((saved / full_tokens) * 100.0, 1) if full_tokens > 0 else 0.0
        return {
            "full_file_tokens": full_tokens,
            "sliced_tokens": returned_tokens,
            "tokens_saved": saved,
            "reduction_pct": pct,
        }

    def outline_file(self, path: str | Path, include_docstrings: bool = True) -> dict[str, object]:
        """Returns compact symbol outline + line ranges for a file without dumping full body."""
        p = Path(path).expanduser().resolve()
        if not p.is_file():
            raise FileNotFoundError(f"File not found: {p}")

        text = p.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        spans = parse_file_symbols(p, source=text)
        symbols_out: list[dict[str, object]] = []
        for s in spans:
            entry: dict[str, object] = {
                "symbol": s.qualname,
                "kind": s.kind,
                "signature": s.signature,
                "start_line": s.start_line,
                "end_line": s.end_line,
                "lines": s.line_count,
            }
            if include_docstrings and s.docstring:
                entry["doc"] = s.docstring
            symbols_out.append(entry)

        payload = {
            "file": str(p),
            "language": detect_language(p),
            "total_lines": len(lines),
            "symbol_count": len(symbols_out),
            "symbols": symbols_out,
        }
        full_tokens = estimate_tokens(text)
        returned_tokens = estimate_tokens(json.dumps(payload))
        payload["savings"] = self._record_slice(full_tokens, returned_tokens)
        return payload

    def _resolve_symbol(self, spans: list[SymbolSpan], symbol: str) -> SymbolSpan | None:
        target = symbol.strip()
        for s in spans:
            if s.qualname == target:
                return s
        for s in spans:
            if s.name == target:
                return s
        low = target.lower()
        for s in spans:
            if s.qualname.lower() == low or s.name.lower() == low:
                return s
        return None

    def read_symbol(
        self,
        path: str | Path,
        symbol: str,
        context_lines: int = 0,
        with_line_numbers: bool = True,
    ) -> dict[str, object]:
        """Slices only the requested function/class/method from path with exact line numbers."""
        p = Path(path).expanduser().resolve()
        if not p.is_file():
            raise FileNotFoundError(f"File not found: {p}")

        text = p.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        spans = parse_file_symbols(p, source=text)
        match = self._resolve_symbol(spans, symbol)
        if match is None:
            available = [s.qualname for s in spans[:25]]
            raise KeyError(f"Symbol '{symbol}' not found in {p.name}. Available: {available}")

        pad = max(0, min(context_lines, 30))
        start = max(1, match.start_line - pad)
        end = min(len(lines), match.end_line + pad)
        selected = lines[start - 1 : end]
        if with_line_numbers:
            rendered = "\n".join(f"{ln}: {code}" for ln, code in enumerate(selected, start=start))
        else:
            rendered = "\n".join(selected)

        full_tokens = estimate_tokens(text)
        returned_tokens = estimate_tokens(rendered)
        return {
            "file": str(p),
            "symbol": match.qualname,
            "kind": match.kind,
            "start_line": start,
            "end_line": end,
            "total_file_lines": len(lines),
            "code": rendered,
            "savings": self._record_slice(full_tokens, returned_tokens),
        }

    def read_symbols_batch(self, requests: list[dict[str, object]]) -> dict[str, object]:
        """Reads multiple symbols across files in one call to minimize tool-turn latency."""
        results: list[dict[str, object]] = []
        errors: list[dict[str, str]] = []
        for item in requests[:20]:
            fpath = str(item.get("path", ""))
            sym = str(item.get("symbol", ""))
            ctx = int(item.get("context_lines", 0) or 0)
            try:
                results.append(self.read_symbol(fpath, sym, context_lines=ctx))
            except Exception as exc:
                errors.append({"path": fpath, "symbol": sym, "error": str(exc)})
        return {"count": len(results), "slices": results, "errors": errors}

    def search_symbols(
        self,
        root_dir: str | Path,
        query: str,
        kind: str = "",
        max_results: int = 40,
    ) -> dict[str, object]:
        """Searches symbol names & signatures across a directory tree."""
        root = Path(root_dir).expanduser().resolve()
        if not root.is_dir():
            raise NotADirectoryError(f"Directory not found: {root}")

        q = query.strip().lower()
        kind_filter = kind.strip().lower()
        matches: list[dict[str, object]] = []
        files_scanned = 0

        for fpath in _iter_source_files(root):
            files_scanned += 1
            for s in parse_file_symbols(fpath):
                if kind_filter and s.kind != kind_filter:
                    continue
                if q and q not in s.qualname.lower() and q not in s.signature.lower():
                    continue
                matches.append(
                    {
                        "file": str(fpath.relative_to(root)),
                        "symbol": s.qualname,
                        "kind": s.kind,
                        "signature": s.signature,
                        "start_line": s.start_line,
                        "end_line": s.end_line,
                    }
                )
                if len(matches) >= max_results:
                    return {
                        "root": str(root),
                        "query": query,
                        "files_scanned": files_scanned,
                        "truncated": True,
                        "matches": matches,
                    }

        return {
            "root": str(root),
            "query": query,
            "files_scanned": files_scanned,
            "truncated": False,
            "matches": matches,
        }

    def impact_radius(
        self,
        root_dir: str | Path,
        symbol: str,
        max_files: int = 400,
    ) -> dict[str, object]:
        """Finds all files, lines, and enclosing symbols referencing a target symbol."""
        root = Path(root_dir).expanduser().resolve()
        if not root.is_dir():
            raise NotADirectoryError(f"Directory not found: {root}")

        target = symbol.strip().split(".")[-1]
        if not target:
            raise ValueError("symbol must not be empty")
        word_pat = re.compile(rf"\b{re.escape(target)}\b")

        definitions: list[dict[str, object]] = []
        references: list[dict[str, object]] = []
        files_scanned = 0
        raw_tokens_scanned = 0

        for fpath in _iter_source_files(root, max_files=max_files):
            files_scanned += 1
            text = fpath.read_text(encoding="utf-8", errors="replace")
            raw_tokens_scanned += estimate_tokens(text)
            if target not in text:
                continue

            rel = str(fpath.relative_to(root))
            spans = parse_file_symbols(fpath, source=text)
            for s in spans:
                if s.name == target or s.qualname == symbol:
                    definitions.append(
                        {
                            "file": rel,
                            "symbol": s.qualname,
                            "kind": s.kind,
                            "start_line": s.start_line,
                            "end_line": s.end_line,
                        }
                    )

            for idx, line in enumerate(text.splitlines(), start=1):
                if not word_pat.search(line):
                    continue
                enclosing = ""
                for s in spans:
                    if s.start_line <= idx <= s.end_line:
                        enclosing = s.qualname
                references.append(
                    {
                        "file": rel,
                        "line": idx,
                        "enclosing_symbol": enclosing or "<module>",
                        "snippet": line.strip()[:140],
                    }
                )

        payload = {
            "root": str(root),
            "target": symbol,
            "files_scanned": files_scanned,
            "definition_count": len(definitions),
            "reference_count": len(references),
            "definitions": definitions,
            "references": references[:120],
        }
        returned_tokens = estimate_tokens(json.dumps(payload))
        payload["savings"] = self._record_slice(raw_tokens_scanned, returned_tokens)
        return payload

    def benchmark_directory(self, root_dir: str | Path, max_files: int = 80) -> dict[str, object]:
        """Measures full-file vs AST-outline/average-slice token reduction across a codebase."""
        root = Path(root_dir).expanduser().resolve()
        if not root.is_dir():
            raise NotADirectoryError(f"Directory not found: {root}")

        files_analyzed = 0
        total_symbols = 0
        full_tokens_total = 0
        outline_tokens_total = 0
        single_slice_tokens_total = 0
        per_language: dict[str, dict[str, int]] = {}

        for fpath in _iter_source_files(root, max_files=max_files):
            text = fpath.read_text(encoding="utf-8", errors="replace")
            lines = text.splitlines()
            spans = parse_file_symbols(fpath, source=text)
            if not spans:
                continue

            files_analyzed += 1
            lang = detect_language(fpath)
            full_tok = estimate_tokens(text)
            full_tokens_total += full_tok

            compact_outline = [
                f"{s.kind} {s.qualname} [{s.start_line}-{s.end_line}] {s.signature}" for s in spans
            ]
            outline_tok = estimate_tokens("\n".join(compact_outline))
            outline_tokens_total += outline_tok

            # Average top-level symbol read cost vs reading entire file
            top_spans = [s for s in spans if "." not in s.qualname] or spans
            avg_lines = sum(s.line_count for s in top_spans) / len(top_spans)
            ratio = min(1.0, avg_lines / max(1, len(lines)))
            slice_tok = max(1, round(full_tok * ratio))
            single_slice_tokens_total += slice_tok
            total_symbols += len(spans)

            bucket = per_language.setdefault(lang, {"files": 0, "symbols": 0, "full_tokens": 0, "outline_tokens": 0})
            bucket["files"] += 1
            bucket["symbols"] += len(spans)
            bucket["full_tokens"] += full_tok
            bucket["outline_tokens"] += outline_tok

        outline_savings = (
            round((1.0 - (outline_tokens_total / full_tokens_total)) * 100.0, 1)
            if full_tokens_total > 0
            else 0.0
        )
        slice_savings = (
            round((1.0 - (single_slice_tokens_total / full_tokens_total)) * 100.0, 1)
            if full_tokens_total > 0
            else 0.0
        )

        return {
            "root": str(root),
            "files_analyzed": files_analyzed,
            "total_symbols": total_symbols,
            "full_tokens": full_tokens_total,
            "outline_tokens": outline_tokens_total,
            "outline_reduction_pct": outline_savings,
            "avg_symbol_slice_tokens": single_slice_tokens_total,
            "avg_symbol_reduction_pct": slice_savings,
            "languages": per_language,
        }

    def get_savings_report(self) -> dict[str, object]:
        """Returns persistent cumulative token savings across sessions."""
        return self.stats.to_dict()
