# AST Context Slicer Active Rules

- When opening or exploring unfamiliar source files larger than ~120 lines, call `ast_slicer` (`outline_file` -> `read_symbol` / `read_symbols_batch`) instead of reading entire files sequentially.
- Before refactoring shared helpers or interfaces, run `impact_radius` on the repository root to map exact call sites.
