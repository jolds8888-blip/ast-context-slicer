"""Multi-language structural symbol parsers with stdlib Python AST + brace-depth fallback."""

from __future__ import annotations

import ast
from dataclasses import asdict, dataclass
from pathlib import Path
import re
from typing import Callable


@dataclass(frozen=True)
class SymbolSpan:
    """Represents one extractable symbol or structural block in a source file."""

    name: str
    qualname: str
    kind: str  # class, function, method, struct, interface, type, section
    signature: str
    start_line: int
    end_line: int
    docstring: str = ""

    @property
    def line_count(self) -> int:
        return max(1, self.end_line - self.start_line + 1)

    def to_dict(self) -> dict[str, object]:
        data = asdict(self)
        data["line_count"] = self.line_count
        return data


EXTENSION_LANGUAGE_MAP: dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".go": "go",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".rs": "rust",
    ".sh": "shell",
    ".bash": "shell",
    ".md": "markdown",
}


def detect_language(path: str | Path) -> str:
    """Returns normalized language identifier for a file path."""
    return EXTENSION_LANGUAGE_MAP.get(Path(path).suffix.lower(), "text")


def parse_file_symbols(path: str | Path, source: str | None = None) -> list[SymbolSpan]:
    """Parses symbols from source code using exact AST (Python) or structural scanning."""
    p = Path(path)
    text = source if source is not None else p.read_text(encoding="utf-8", errors="replace")
    lang = detect_language(p)
    parser_fn = _PARSERS.get(lang)
    if parser_fn is None:
        return []
    return parser_fn(text)


def _format_py_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """Formats a compact single-line Python function signature without the body."""
    prefix = "async def " if isinstance(node, ast.AsyncFunctionDef) else "def "
    args_parts: list[str] = []

    all_args = list(node.args.posonlyargs) + list(node.args.args)
    defaults_offset = len(all_args) - len(node.args.defaults)
    for idx, arg in enumerate(all_args):
        piece = arg.arg
        if arg.annotation is not None:
            piece += f": {ast.unparse(arg.annotation)}"
        default_idx = idx - defaults_offset
        if default_idx >= 0:
            piece += f" = {ast.unparse(node.args.defaults[default_idx])}"
        args_parts.append(piece)

    if node.args.vararg is not None:
        var = f"*{node.args.vararg.arg}"
        if node.args.vararg.annotation is not None:
            var += f": {ast.unparse(node.args.vararg.annotation)}"
        args_parts.append(var)
    elif node.args.kwonlyargs:
        args_parts.append("*")

    for kw, default in zip(node.args.kwonlyargs, node.args.kw_defaults):
        piece = kw.arg
        if kw.annotation is not None:
            piece += f": {ast.unparse(kw.annotation)}"
        if default is not None:
            piece += f" = {ast.unparse(default)}"
        args_parts.append(piece)

    if node.args.kwarg is not None:
        kw = f"**{node.args.kwarg.arg}"
        if node.args.kwarg.annotation is not None:
            kw += f": {ast.unparse(node.args.kwarg.annotation)}"
        args_parts.append(kw)

    ret = f" -> {ast.unparse(node.returns)}" if node.returns is not None else ""
    return f"{prefix}{node.name}({', '.join(args_parts)}){ret}"


def _py_start_line(node: ast.AST) -> int:
    decorators = getattr(node, "decorator_list", [])
    if decorators:
        return int(decorators[0].lineno)
    return int(getattr(node, "lineno", 1))


def _first_doc_line(node: ast.AST) -> str:
    doc = ast.get_docstring(node, clean=True) or ""
    if not doc:
        return ""
    return doc.splitlines()[0].strip()


def _parse_python(source: str) -> list[SymbolSpan]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []

    spans: list[SymbolSpan] = []

    def visit_body(body: list[ast.stmt], parent_qual: str = "") -> None:
        for stmt in body:
            if isinstance(stmt, ast.ClassDef):
                qual = f"{parent_qual}.{stmt.name}" if parent_qual else stmt.name
                bases = [ast.unparse(b) for b in stmt.bases]
                sig = f"class {stmt.name}({', '.join(bases)})" if bases else f"class {stmt.name}"
                spans.append(
                    SymbolSpan(
                        name=stmt.name,
                        qualname=qual,
                        kind="class",
                        signature=sig,
                        start_line=_py_start_line(stmt),
                        end_line=int(stmt.end_lineno or stmt.lineno),
                        docstring=_first_doc_line(stmt),
                    )
                )
                visit_body(stmt.body, qual)
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qual = f"{parent_qual}.{stmt.name}" if parent_qual else stmt.name
                kind = "method" if parent_qual else "function"
                spans.append(
                    SymbolSpan(
                        name=stmt.name,
                        qualname=qual,
                        kind=kind,
                        signature=_format_py_signature(stmt),
                        start_line=_py_start_line(stmt),
                        end_line=int(stmt.end_lineno or stmt.lineno),
                        docstring=_first_doc_line(stmt),
                    )
                )

    visit_body(tree.body)
    return spans


_GO_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "method",
        re.compile(r"^func\s+\((?P<recv>[^)]+)\)\s+(?P<name>[A-Za-z_]\w*)\s*\("),
    ),
    (
        "function",
        re.compile(r"^func\s+(?P<name>[A-Za-z_]\w*)(?:\[[^\]]+\])?\s*\("),
    ),
    (
        "struct",
        re.compile(r"^type\s+(?P<name>[A-Za-z_]\w*)\s+struct\b"),
    ),
    (
        "interface",
        re.compile(r"^type\s+(?P<name>[A-Za-z_]\w*)\s+interface\b"),
    ),
]

_TS_JS_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "class",
        re.compile(r"^(?:export\s+(?:default\s+)?)?(?:abstract\s+)?class\s+(?P<name>[A-Za-z_$][\w$]*)"),
    ),
    (
        "interface",
        re.compile(r"^(?:export\s+)?interface\s+(?P<name>[A-Za-z_$][\w$]*)"),
    ),
    (
        "type",
        re.compile(r"^(?:export\s+)?type\s+(?P<name>[A-Za-z_$][\w$]*)\s*="),
    ),
    (
        "function",
        re.compile(r"^(?:export\s+(?:default\s+)?)?(?:async\s+)?function\*?\s+(?P<name>[A-Za-z_$][\w$]*)\s*(?:<[^>]+>)?\("),
    ),
    (
        "function",
        re.compile(r"^(?:export\s+)?const\s+(?P<name>[A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?\([^)]*\)\s*(?::[^=]+)?=>"),
    ),
]

_RUST_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "function",
        re.compile(r"^(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+(?P<name>[A-Za-z_]\w*)"),
    ),
    (
        "struct",
        re.compile(r"^(?:pub(?:\([^)]*\))?\s+)?struct\s+(?P<name>[A-Za-z_]\w*)"),
    ),
    (
        "type",
        re.compile(r"^(?:pub(?:\([^)]*\))?\s+)?enum\s+(?P<name>[A-Za-z_]\w*)"),
    ),
    (
        "interface",
        re.compile(r"^(?:pub(?:\([^)]*\))?\s+)?trait\s+(?P<name>[A-Za-z_]\w*)"),
    ),
    (
        "class",
        re.compile(r"^impl(?:<[^>]+>)?\s+(?:[A-Za-z_]\w*\s+for\s+)?(?P<name>[A-Za-z_]\w*)"),
    ),
]


def _scan_brace_delta(line: str, in_block_comment: bool) -> tuple[int, int, bool]:
    """Counts '{' and '}' on a line while ignoring strings and C-style comments."""
    opens = 0
    closes = 0
    i = 0
    n = len(line)
    quote = ""
    while i < n:
        ch = line[i]
        nxt = line[i + 1] if i + 1 < n else ""
        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
                continue
            i += 1
            continue
        if quote:
            if ch == "\\" and quote != "`":
                i += 2
                continue
            if ch == quote:
                quote = ""
            i += 1
            continue
        if ch == "/" and nxt == "/":
            break
        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue
        if ch in ("'", '"', "`"):
            quote = ch
            i += 1
            continue
        if ch == "{":
            opens += 1
        elif ch == "}":
            closes += 1
        i += 1
    return opens, closes, in_block_comment


def _find_brace_end(lines: list[str], start_idx: int) -> int:
    """Finds 1-based closing line of a brace-delimited block starting at 0-based start_idx."""
    depth = 0
    seen_open = False
    in_comment = False
    for idx in range(start_idx, len(lines)):
        opens, closes, in_comment = _scan_brace_delta(lines[idx], in_comment)
        if opens > 0:
            seen_open = True
        depth += opens - closes
        if seen_open and depth <= 0:
            return idx + 1
        # One-line type aliases without braces end on semicolon or declaration line
        if not seen_open and idx > start_idx + 3:
            return start_idx + 1
    return len(lines)


def _clean_signature(raw_line: str) -> str:
    sig = raw_line.strip()
    if sig.endswith("{"):
        sig = sig[:-1].strip()
    return sig


def _receiver_name(recv: str) -> str:
    parts = recv.strip().split()
    if not parts:
        return ""
    return parts[-1].lstrip("*")


def _parse_brace_language(
    source: str,
    patterns: list[tuple[str, re.Pattern[str]]],
    is_go: bool = False,
) -> list[SymbolSpan]:
    lines = source.splitlines()
    spans: list[SymbolSpan] = []
    in_comment = False
    depth = 0

    for idx, line in enumerate(lines):
        stripped = line.lstrip()
        was_top_level = depth == 0 and not in_comment
        opens, closes, in_comment = _scan_brace_delta(line, in_comment)

        if was_top_level and stripped and not stripped.startswith(("//", "/*", "*")):
            for kind, pat in patterns:
                m = pat.match(stripped)
                if not m:
                    continue
                name = m.group("name")
                qualname = name
                if is_go and kind == "method" and "recv" in m.groupdict():
                    recv = _receiver_name(m.group("recv"))
                    if recv:
                        qualname = f"{recv}.{name}"
                end_line = _find_brace_end(lines, idx)
                spans.append(
                    SymbolSpan(
                        name=name,
                        qualname=qualname,
                        kind=kind,
                        signature=_clean_signature(stripped),
                        start_line=idx + 1,
                        end_line=end_line,
                    )
                )
                break

        depth = max(0, depth + opens - closes)
    return spans


def _parse_shell(source: str) -> list[SymbolSpan]:
    lines = source.splitlines()
    spans: list[SymbolSpan] = []
    fn_pat = re.compile(r"^(?:function\s+)?(?P<name>[A-Za-z_]\w*)\s*\(\s*\)\s*\{?")
    for idx, line in enumerate(lines):
        if line.startswith((" ", "\t", "#")):
            continue
        m = fn_pat.match(line.strip())
        if not m:
            continue
        name = m.group("name")
        end_line = _find_brace_end(lines, idx)
        spans.append(
            SymbolSpan(
                name=name,
                qualname=name,
                kind="function",
                signature=_clean_signature(line),
                start_line=idx + 1,
                end_line=end_line,
            )
        )
    return spans


def _parse_markdown(source: str) -> list[SymbolSpan]:
    lines = source.splitlines()
    headings: list[tuple[int, int, str]] = []
    in_fence = False
    for idx, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = re.match(r"^(#{1,4})\s+(.+?)\s*$", line)
        if m:
            headings.append((idx + 1, len(m.group(1)), m.group(2)))

    spans: list[SymbolSpan] = []
    for i, (start, _lvl, title) in enumerate(headings):
        end = headings[i + 1][0] - 1 if i + 1 < len(headings) else len(lines)
        spans.append(
            SymbolSpan(
                name=title,
                qualname=title,
                kind="section",
                signature=title,
                start_line=start,
                end_line=max(start, end),
            )
        )
    return spans


_PARSERS: dict[str, Callable[[str], list[SymbolSpan]]] = {
    "python": _parse_python,
    "go": lambda src: _parse_brace_language(src, _GO_PATTERNS, is_go=True),
    "typescript": lambda src: _parse_brace_language(src, _TS_JS_PATTERNS),
    "javascript": lambda src: _parse_brace_language(src, _TS_JS_PATTERNS),
    "rust": lambda src: _parse_brace_language(src, _RUST_PATTERNS),
    "shell": _parse_shell,
    "markdown": _parse_markdown,
}
