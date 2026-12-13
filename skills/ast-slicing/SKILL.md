---
name: ast-slicing
description: Slice source files by AST/structural symbol boundaries (outline_file, read_symbol, impact_radius) before reading whole files to reduce token consumption by 70-85%.
---

# AST Context Slicer Workflow

1. When inspecting a source file larger than ~120 lines (`.py`, `.go`, `.ts`, `.tsx`, `.js`, `.rs`, `.sh`, `.md`), call `outline_file` first to see exact symbols, signatures, and line ranges.
2. Call `read_symbol` (or `read_symbols_batch` across multiple files) to extract ONLY the functions/classes/methods you need to inspect or edit.
3. Before modifying shared signatures or structs, run `impact_radius` to locate every definition and call site with its enclosing symbol name.
4. Check `get_savings_report` anytime to measure cumulative context tokens saved.
