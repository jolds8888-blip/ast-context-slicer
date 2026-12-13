"""Zero-dependency AST & structural code slicer for AI coding agents."""

__version__ = "1.0.0"

from ast_slicer.parsers import SymbolSpan, parse_file_symbols
from ast_slicer.slicer import SlicerEngine

__all__ = ["__version__", "SymbolSpan", "parse_file_symbols", "SlicerEngine"]
