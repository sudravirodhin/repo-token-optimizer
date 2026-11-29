# repo-token-optimizer

Antigravity skill/plugin and zero-dependency Python 3 toolkit to audit repository token bloat, add scoped `.ignore` search exclusions, generate compact `.cache/` codebase and API indexes with duplicate-symbol detection, distill `AGENTS.md` within strict context budgets, and enforce a **Reuse-Before-Creating** workflow.

## Agent & Platform Compatibility

- **Google Antigravity (`agy` CLI / IDE / Web UI):** **Primary target — designed, tested, and verified.** Built specifically around Antigravity's `.ignore` search behavior, `.cache/` progressive reading pattern, and `AGENTS.md` context caps.
- **Other Coding Agents (Claude Code, OpenAI Codex, Cursor, Aider, etc.) — Untested (YMMV):** Uses the open `SKILL.md` format, ripgrep-standard `.ignore`, plain Markdown `.cache/` indexes, and stdlib Python 3 scripts, so it should work in other repositories and agent harnesses (your mileage may vary; e.g., swap or mirror `AGENTS.md` / `CLAUDE.md` where needed).
- **Standalone CLI:** Runs independently in any repository with Python 3.10+ across **Linux, macOS, WSL, and Windows** (parses Python, TypeScript/JavaScript, PHP, Rust, Go, C/C++, C#, Lua, and PowerShell).

## Target Context Budgets

| File / Directory | Target Budget | Hard Cap | Purpose |
|---|---|---|---|
| Root `AGENTS.md` | `<= 6 KB` (`~1.5k` tok) | `12 KB` | Lean rules, scan protocol, shared-helper pointer, build/verify commands |
| `.cache/codebase_index.md` | `<= 8 KB` (`~2k` tok) | `12 KB` (configurable via `--max-bytes`) | Module map (`sym:Line`), **Shared Helpers**, **Duplicate Symbol Radar** |
| Total `.cache/` directory | `<= 18 KB` (`~4.5k` tok) | — | `codebase_index.md` + optional `runtime_limits.md` + `api_index.md` |

## Included Tools & References

- **`skills/repo-token-optimizer/SKILL.md`** — 5-step optimization & Reuse-Before-Creating workflow
- **`skills/repo-token-optimizer/references/templates.md`** — Drop-in `.ignore`, lean `AGENTS.md`, `.cache/runtime_limits.md`, and `.cache/api_index.md` skeletons
- **`skills/repo-token-optimizer/scripts/audit_tokens.py`** — Read-only footprint scanner, oversized file/vendor detector, and cross-file duplicate symbol radar
- **`skills/repo-token-optimizer/scripts/generate_cache.py`** — Multi-language `.cache/codebase_index.md` generator respecting `.ignore` with automatic `--max-bytes` compaction

## Installation

### Option 1 — Antigravity Plugin

```bash
agy plugin install https://github.com/sudravirodhin/repo-token-optimizer
```

> On older `agy` CLI versions that only accept a local directory or marketplace target, clone the repo and run `agy plugin install .` inside it (or use Option 2).

### Option 2 — Global Skill or Project Skill Directory

**Linux / macOS / WSL:**
```bash
git clone https://github.com/sudravirodhin/repo-token-optimizer.git
cd repo-token-optimizer
./install.sh                     # installs to ~/.gemini/config/skills/repo-token-optimizer
# Or into another harness/project skills folder:
# ./install.sh --target-dir /path/to/repo/.agents/skills
```

**Windows (PowerShell):**
```powershell
git clone https://github.com/sudravirodhin/repo-token-optimizer.git
cd repo-token-optimizer
.\install.ps1                    # installs to ~\.gemini\config\skills\repo-token-optimizer
# Or into another harness/project skills folder:
# .\install.ps1 -TargetDir C:\path\to\repo\.agents\skills
```

Both installers also accept `--install-plugin` / `-InstallPlugin` and `--dry-run` / `-DryRun`.

## Standalone CLI Usage

> On Windows, invoke scripts with `python` instead of `python3`.

```bash
# 1. Audit token footprint, vendor dirs, oversized files, and duplicate symbols
python3 skills/repo-token-optimizer/scripts/audit_tokens.py --root /path/to/repo

# 2. Generate .cache/codebase_index.md (respects .ignore; auto-compacts within --max-bytes)
python3 skills/repo-token-optimizer/scripts/generate_cache.py \
  --root /path/to/repo \
  --out /path/to/repo/.cache/codebase_index.md \
  --max-bytes 8000
```

## Running Tests

```bash
python -m unittest discover -s tests -v
```

---

## Development Methodology & AI Disclosure

> **Disclosure — AI-Assisted Development:**  
> AI / LLMs were used in the development of this tool. I'm a developer by trade and worked on this with an LLM in my free time alongside testing and polish. Included here for transparency — the full skill definition, templates, scripts, and tests are open to inspect.
