<div align="center">

<p align="center">
  <img src="assets/hero-banner.png" alt="AST Context Slicer Hero Banner" width="100%" />
</p>

<h1>🔬 AST Context Slicer</h1>

<p>
  <strong>Zero-Dependency AST &amp; Multi-Language Structural Code Slicer MCP Server that Cuts LLM Context Burn by 70-89%</strong>
</p>

<p>
  <a href="#-live-benchmark"><img src="https://img.shields.io/badge/Benchmark-89.3%25_Saved-10b981?style=for-the-badge" alt="Benchmark"></a>
  <a href="#-60-second-quickstart"><img src="https://img.shields.io/badge/Quickstart-Zero_Deps-06b6d4?style=for-the-badge" alt="Quickstart"></a>
  <a href="https://github.com/jolds8888-blip/ast-context-slicer/actions"><img src="https://img.shields.io/badge/CI-Python_3.10--3.12-0284c7?style=for-the-badge&logo=githubactions&logoColor=white" alt="CI Status"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-f59e0b?style=for-the-badge" alt="MIT License"></a>
</p>

<p>
  <img src="https://img.shields.io/badge/Runtime-Pure_Python_3.10+_Stdlib-0f172a?style=flat-square" alt="Pure Python">
  <img src="https://img.shields.io/badge/Protocol-MCP_JSON--RPC_2.0-0d9488?style=flat-square" alt="MCP">
  <img src="https://img.shields.io/badge/Languages-Python_Go_TS_JS_Rust_Bash_MD-0284c7?style=flat-square" alt="Languages">
</p>

</div>

---

## 🎯 Why This Project Exists

AI coding agents burn half their context window dumping 400-line files just to inspect one 25-line function - triggering premature compaction, higher API costs, and degraded reasoning.

**`ast-context-slicer`** gives Antigravity 2.0 (and any MCP client like Claude Code, Cursor, or Gemini CLI) surgical symbol navigation with **zero third-party dependencies**:

1. **Exact Python AST + Comment-Safe Multi-Language Parser** - uses Python's native `ast.parse()` for exact signatures, decorators, nested class methods, and docstrings, plus a string/comment-aware brace-depth scanner for **Go**, **TypeScript/JavaScript**, **Rust**, **Bash**, and **Markdown**.
2. **6 Surgical MCP Tools (`outline_file`, `read_symbol`, `read_symbols_batch`, `search_symbols`, `impact_radius`, `get_savings_report`)** - outline a file in ~10% of the tokens, slice exact methods, and trace every caller before refactoring.
3. **Real Token-Reduction Telemetry &amp; CLI Benchmark** - tracks tokens saved across sessions (`${PLUGIN_DATA}/savings_stats.json`) and includes a built-in repository benchmark.

---

## 📊 Live Benchmark

<p align="center">
  <img src="assets/benchmark-preview.png" alt="Real CLI Benchmark Output" width="92%" />
</p>

Measured directly with `python3 -m ast_slicer benchmark` on the [`agy-mission-control`](https://github.com/jolds8888-blip/agy-mission-control) Go + TypeScript repository (8 files, 67 extracted symbols):

| Strategy | Tokens Loaded | Savings vs Full-File Reads |
| :--- | :---: | :---: |
| Raw full-file reads (8 files) | `13,782` | Baseline |
| **AST Outline (`outline_file`)** | **`1,481`** | **`89.3% saved`** |
| **Average single-symbol slice (`read_symbol`)** | **`1,978`** | **`85.6% saved`** |

---

## 🧬 How It Works Under the Hood

<p align="center">
  <img src="assets/code-card-preview.png" alt="AST Context Slicer Python Implementation" width="92%" />
</p>

```mermaid
flowchart LR
    A["🤖 Coding Agent\nAntigravity / Cursor / Claude"] -->|"1. outline_file(path)\n~10% tokens"| B["🔬 ast-context-slicer\nPython Stdlib MCP"]
    B -->|"2. read_symbol(path, Class.fn)\nExact lines + savings"| A
    A -->|"3. impact_radius(root, fn)\nAll definitions + callers"| B
    B -->|"Atomic JSON"| C["💾 ${PLUGIN_DATA}\nsavings_stats.json"]
```

---

## ⚡ 60-Second Quickstart

### 1. Install as an Antigravity 2.0 Plugin (Zero Dependencies)
Requirements: **Python 3.10+** (no `pip install` or C compilers needed).

```bash
git clone git@github.com:jolds8888-blip/ast-context-slicer.git
cd ast-context-slicer

# Runs the unittest suite and symlinks ~/.gemini/config/plugins/ast-context-slicer
./scripts/install.sh
```

Reload Antigravity (or start a new conversation) to activate:
- MCP server `ast_slicer` (`mcp_config.json`)
- Skill `ast-slicing` (`skills/ast-slicing/SKILL.md`)
- Workspace nudge rule (`rules/AGENTS.md`)

### 2. Use From Your Terminal (Standalone CLI)

```bash
# Measure real token savings on any repository
PYTHONPATH=src python3 -m ast_slicer benchmark /path/to/your/project

# Inspect symbol skeleton without dumping bodies
PYTHONPATH=src python3 -m ast_slicer outline src/ast_slicer/slicer.py

# Slice one exact method with line numbers
PYTHONPATH=src python3 -m ast_slicer read src/ast_slicer/slicer.py SlicerEngine.read_symbol

# Trace every definition & call site before editing
PYTHONPATH=src python3 -m ast_slicer impact . _record_slice
```

### 3. Available MCP Tools
| Tool | Purpose | Key Parameters |
| :--- | :--- | :--- |
| `outline_file` | Compact AST map of signatures &amp; line spans | `path`, `include_docstrings` |
| `read_symbol` | Exact code slice for one function/class/method | `path`, `symbol`, `context_lines` |
| `read_symbols_batch` | Slice up to 20 symbols across files in 1 call | `items: [{path, symbol, context_lines}]` |
| `search_symbols` | Index search across codebases by name/kind | `root_dir`, `query`, `kind` |
| `impact_radius` | Cross-file caller &amp; definition impact mapper | `root_dir`, `symbol` |
| `get_savings_report` | Cumulative tokens avoided across sessions | *(none)* |

---

## 🔗 Part of the Antigravity &amp; AI Automation Suite

| Repository | Focus | Status |
| :--- | :--- | :--- |
| [`hybrid-vfx-skills`](https://github.com/jolds8888-blip/hybrid-vfx-skills) | Zero-GPU Beat-Synced Video FX Engine &amp; Two-Strike Playbook | **Live** |
| [`agy-sentinel-plugin`](https://github.com/jolds8888-blip/agy-sentinel-plugin) | Antigravity 2.0 Lifecycle Hooks, Log Compressor &amp; `agy-doctor` | **Live** |
| [`agy-mission-control`](https://github.com/jolds8888-blip/agy-mission-control) | MCP App Side-Pane Dashboard + Go Telegram Notification Server | **Live** |
| [`ast-context-slicer`](https://github.com/jolds8888-blip/ast-context-slicer) | Zero-Dependency AST &amp; Multi-Language Code Slicer MCP Server | **Live** |

---

## 🤝 Custom Engineering &amp; Bespoke Automation

> Need custom **MCP servers, static analysis pipelines, AI token optimization engines, or production developer tooling**?
> Explore more projects on [@jolds8888-blip](https://github.com/jolds8888-blip) or reach out via the contact links on my GitHub profile for bespoke development.

<div align="center">
  <sub>Built with Pure Python 3.10+ by <a href="https://github.com/jolds8888-blip"><strong>jolds8888-blip</strong></a> • MIT License</sub>
</div>
