# Repo Token Optimizer Templates

Compact templates to keep root instructions and `.cache/` files strictly within token budgets.

---

## 1. `.ignore` Templates

Place at **both** a multi-project workspace root (to exclude sibling backups, SDKs, or upstream clones) and inside each repository root (to keep `rg` / search tools focused on active source and `.cache/`). Excluded files remain readable by direct path.

### General / Multi-Stack
```gitignore
# Build, cache, and dependencies
node_modules/
dist/
build/
out/
target/
venv/
.venv/
__pycache__/
vendor/
third_party/

# Lockfiles, minified bundles, source maps
package-lock.json
yarn.lock
pnpm-lock.yaml
Cargo.lock
poetry.lock
*.min.js
*.min.css
*.map

# Logs, dumps, binaries, volatile history
*.log
*.dmp
*.pdb
*.zip
*.dll
*.exe
*.sqlite
*.db
CHANGELOG.md
```

---

## 2. Lean `AGENTS.md` Template (`<= 6 KB` / ~1.5k tok)

```markdown
# AGENTS.md — <Project Name>

<1-line architecture summary + runtime/stack.>

---

## 1. Token-Efficiency & Reuse Rules (PRIORITY #1)

1. **Read `.cache/` FIRST**: Open `.cache/codebase_index.md` before scanning source directories.
2. **Scope searches strictly**: Search only inside active source directories and `.cache/`. Never search workspace root blindly; `.ignore` excludes vendor/build/log trees.
3. **Read targeted line ranges**: Use exact `StartLine`/`EndLine` ranges from `.cache/codebase_index.md` or search hits. Avoid reading whole files unless small (`< 200` lines).
4. **Reuse Before Creating**: Before writing a new helper, wrapper, or module, check **Shared Helpers** in `.cache/codebase_index.md`. Reuse or cleanly extend existing utilities first; unify cross-cutting concerns (formatting, I/O, caching, validation, error guards) without over-coupling unrelated domain flows.
5. **Batch parallel calls**: Group independent searches, reads, and edits in the same turn; never repeat unchanged reads.
6. **Refresh cache after source edits**: Run `python tools/refresh_cache.py`. Update `.cache/runtime_limits.md` only when dependencies, runtime config, or engine behavior change.

## 2. Cache Index

| Cache File | Purpose | Open When |
|---|---|---|
| `.cache/codebase_index.md` | Module map, exports (`sym:Line`), **Shared Helpers**, **Duplicate Radar** | **Start of every code/audit task** |
| `.cache/runtime_limits.md` | Hard limits, concurrency/locking rules, crash/leak hazards | Before editing hot paths, concurrency, I/O, or native/SDK boundaries |
| `.cache/api_index.md` | Dense endpoint/schema lookup with line pointers into raw specs | Adding or modifying API/telemetry integrations |

## 3. Build, Verify & Constraints

- **Verify**: `<test / lint / typecheck command>`
- **Hard Constraints**: <3–5 bullet project invariants>
```

---

## 3. `.cache/runtime_limits.md` Skeleton (`<= 7 KB`)

Use dense bullet points and compact tables instead of narrative prose. Only record **non-obvious facts**:

```markdown
# Runtime Limits & Concurrency Hazards
Sources: `<runtime version / config files audited>`

## 1. Runtime & Config Invariants
- **Runtime**: `<lang/engine/OS baseline + critical flags that MUST NOT flip>`

## 2. Hard Limits
| Domain | Floor | Cap / Hazard | Source Ref |
|---|---|---|---|
| `<Buffer / Queue / Concurrency>` | `<min>` | `<max / unchecked trap>` | `<file:line>` |

## 3. Concurrency, Leaks & Crash Triggers
- `<Thread-safety constraint / off-thread callback rule>`
- `<Resource leak or invalid-handle hazard + required guard>`

## 4. Boundary Cost & Hot-Path Rules
1. `<No O(N) scans / disk writes / uncached lookups inside hot ticks>`
2. `<Dirty-check or pre-allocate across high-frequency UI/serialization boundaries>`
```

---

## 4. `.cache/api_index.md` Skeleton (`<= 3 KB`)

Summarize bulky schemas, generated SDK headers, or external dumps by mapping topic → line range in the raw file so agents never load a 500+ line dump whole:

```markdown
# API & Schema Index
Raw spec: `<docs/LARGE_SPEC.md>` (`<lines>`)

- **Core Services**: `ClassA` (`L10-L85`), `ClassB` (`L86-L140`)
- **Schemas / Tables**: `PayloadX` (`L210-L260`), `ConfigY` (`L261-L310`)
- **Line Directory**: `L1-85` Auth | `L86-209` Transport | `L210-350` Schemas
```
