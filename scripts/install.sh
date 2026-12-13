#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET="$HOME/.gemini/config/plugins/ast-context-slicer"

PYTHONPATH="$REPO_DIR/src" python3 -m unittest discover -s "$REPO_DIR/tests" -v
mkdir -p "$(dirname "$TARGET")"
ln -sfn "$REPO_DIR" "$TARGET"
echo "Installed ast-context-slicer -> $TARGET"
