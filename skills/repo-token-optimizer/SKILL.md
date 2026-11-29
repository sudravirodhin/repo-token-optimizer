---
name: repo-token-optimizer
description: >-
  Audit workspace token hogs, add scoped .ignore search exclusions, generate
  compact .cache/ codebase and API indexes with an auto-refresh script, distill
  AGENTS.md within strict context budgets, and enforce Reuse-Before-Creating
  anti-duplication workflows. Use whenever the user asks to optimize a repository
  for agent token usage, cache codebase or external docs context, clean up
  AGENTS.md or search bloat, or detect duplicate helpers before refactoring.
---

# Repo Token Optimizer

Minimize agent token waste, eliminate redundant file reads and blind vendor scans, and expose canonical shared helpers so agents **reuse existing code before creating anything new**.

Helper tools & templates:
- Token & duplicate-symbol scanner: [scripts/audit_tokens.py](./scripts/audit_tokens.py)
- Multi-language index generator: [scripts/generate_cache.py](./scripts/generate_cache.py)
- Config & cache templates: [references/templates.md](./references/templates.md)

## Context Budgets & Hard Guardrails

- **Target budgets**:
  - Root `AGENTS.md`: `<= 6 KB` (~1.5k tok; hard cap `12 KB`).
  - `.cache/codebase_index.md`: `<= 8 KB` (~2k tok; configurable cap `12 KB`).
  - Total `.cache/` directory: `<= 18 KB` (~4.5k tok).
- **Never delete repo files** to save tokens — exclude heavy directories and generated artifacts via `.ignore` so tools skip them in searches while keeping them readable by explicit path.
- **Keep Phase 1 non-invasive** when the user asks to optimize token usage / scan first: create `.ignore`, `.cache/`, `AGENTS.md`, and cache tooling cleanly, then present findings (duplicate helpers + runtime optimization opportunities) before editing application source code unless code edits are already approved.
- **Reuse Before Creating (with judgment)**: check `.cache/codebase_index.md` Shared Helpers first. Unify duplicated cross-cutting responsibilities (formatting, handle caching, serialization/I/O, validation, platform/runtime guards), while avoiding brittle abstractions for coincidental 2–3 line similarity across unrelated flows.
- **Windows commands**: invoke Python scripts with `python` (or explicit `python.exe` path), not `python3`, and inspect repositories with `rg` / PowerShell without modifying `git` remotes unless requested.

## Workflow

### 1. Audit Workspace & Repo Token Footprint
Run the read-only token & duplicate-symbol auditor on the workspace root (and/or target repository):

```bash
python "<skill_dir>/scripts/audit_tokens.py" --root "<workspace_or_repo>"
```

Inspect:
- Oversized `AGENTS.md` / `GEMINI.md` / `CLAUDE.md` files consuming every session turn.
- Largest directories and files inflating blind `rg` / `find_by_name` scans (vendor deps, SDK/engine trees, build outputs, lockfiles, crash dumps, logs, minified bundles, huge data dumps).
- Duplicate function/symbol names appearing across multiple source modules.

### 2. Add Scoped `.ignore` Exclusions
Using the audit output and [references/templates.md](./references/templates.md):
- Create a workspace-root `.ignore` if the root wraps submodules, vendored engines, backups, or sibling scratch directories.
- Create a repo-level `.ignore` excluding vendored deps, `build/` / `dist/` / `target/`, lockfiles, `*.log`, `*.dmp`, large data dumps, and bulky generated changelogs/assets (they stay readable by direct path).
- Keep `.cache/` **searchable** (do not ignore `.cache/`).

### 3. Build `.cache/` & Local Refresh Tooling
1. Generate `.cache/codebase_index.md`:
   ```bash
   python "<skill_dir>/scripts/generate_cache.py" --root "<repo>" --out "<repo>/.cache/codebase_index.md"
   ```
   Copy or adapt `generate_cache.py` into `<repo>/tools/refresh_cache.py` (or wire an existing build/script hook) so any agent editing source files can refresh the index cleanly in one command.
2. When the project relies on heavy external frameworks, game engines, large specs, or oversized API dumps (`> 50 KB`), distill them once into compact lookup tables using [references/templates.md](./references/templates.md):
   - `.cache/runtime_limits.md` — hard limits, threading/locking rules, crash/leak triggers, required config flags.
   - `.cache/api_index.md` — compact class/endpoint index pointing to exact line ranges in raw docs (`file:Lstart-Lend`).

### 4. Distill `AGENTS.md`
Keep `AGENTS.md` tight (`<= 6 KB`) using the lean template in [references/templates.md](./references/templates.md). Include:
- **Priority #1 Scan Protocol**: `.cache/` first -> scoped searches only -> targeted `StartLine`/`EndLine` reads -> parallel batching -> refresh cache after source edits.
- **Reuse Before Creating**: consult Shared Helpers in `.cache/codebase_index.md` before writing any new helper or module; reuse/extend existing utilities first; unify shared responsibilities without over-coupling unrelated domain flows.
- Hard safety constraints, build/test command, and concise runtime baseline.

### 5. Cache-Backed Scan for Deduplication & Optimizations
With `.ignore` and `.cache/` in place:
- Read `.cache/codebase_index.md` (especially **Shared Helpers** and **Duplicate Symbol Radar**) and `.cache/runtime_limits.md` to spot:
  - Duplicate helpers/wrappers across modules.
  - Hot-loop allocations, repeated I/O or uncached scans, missing dirty-checks, or off-thread races.
- Propose concrete deduplication + performance improvements before changing application source code (unless the user pre-approved code changes).

## Verification Checklist
1. Confirm `AGENTS.md` <= `6 KB`, `.cache/codebase_index.md` <= `8 KB` (or chosen `--max-bytes`), and total `.cache/` <= `18 KB`.
2. Re-run `python "<skill_dir>/scripts/audit_tokens.py" --root "<repo>"` or `rg --files "<repo>"` and confirm excluded vendor/build/dump trees no longer appear in default searches.
3. Re-run the repo's local `refresh_cache.py` and confirm clean exit code `0`.
