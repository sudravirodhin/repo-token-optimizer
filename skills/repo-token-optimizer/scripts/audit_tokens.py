#!/usr/bin/env python3
"""Audit workspace/repo token footprint, existing instruction budgets, and duplicate symbols."""

from __future__ import annotations

import argparse
import collections
import os
import re
import sys

DEFAULT_IGNORED_DIRS = {
    ".git", ".hg", ".svn", "node_modules", ".pnpm-store", "bower_components",
    "target", "dist", "build", "out", ".next", ".nuxt", ".turbo", ".cache",
    "venv", ".venv", "env", "__pycache__", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", "coverage", "htmlcov", "vendor", "third_party", "Pods",
    "DerivedData", "Binaries", "Intermediate", "Saved",
}

NOISY_FILE_EXTS = {
    ".log", ".dmp", ".pdb", ".obj", ".o", ".a", ".lib", ".dll", ".exe",
    ".so", ".dylib", ".zip", ".tar", ".gz", ".7z", ".map", ".sqlite", ".db",
    ".wasm", ".pyc", ".pyo",
}

NOISY_FILENAMES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "cargo.lock",
    "poetry.lock", "uv.lock", "composer.lock", "gemfile.lock",
}

SOURCE_EXTS = {
    ".py", ".ts", ".tsx", ".js", ".jsx", ".php", ".lua", ".rs", ".go",
    ".cs", ".ps1", ".c", ".cpp", ".cc", ".h", ".hpp",
}

TRIVIAL_SYMBOLS = {
    "main", "init", "new", "setup", "teardown", "cleanup", "close", "open",
    "run", "start", "stop", "reset", "clear", "update", "render", "draw",
    "tick", "sync", "create", "destroy", "show", "hide", "toggle",
    "isvalid", "isalive", "get", "set", "help", "parse", "encode", "decode",
}

FUNC_PATTERNS = {
    ".py": re.compile(r"^\s*(?:async\s+)?def\s+([A-Za-z_]\w+)\s*\("),
    ".php": re.compile(r"^\s*(?:(?:public|protected|private|static|abstract|final)\s+)*function\s+&?([A-Za-z_]\w*)\s*\("),
    ".lua": re.compile(r"^\s*(?:local\s+)?function\s+(?:[A-Za-z_]\w*[.:])?([A-Za-z_]\w+)\s*\("),
    ".rs": re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+([A-Za-z_]\w+)\s*[<(]"),
    ".go": re.compile(r"^\s*func\s+(?:\([^)]*\)\s+)?([A-Za-z_]\w*)\s*\("),
    ".ps1": re.compile(r"^\s*function\s+([A-Za-z_][\w-]*)\b"),
}

JS_FUNC_RE = re.compile(
    r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\("
    r"|^\s*(?:export\s+)?const\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?\([^)]*\)\s*=>"
)
for _ext in (".ts", ".tsx", ".js", ".jsx"):
    FUNC_PATTERNS[_ext] = JS_FUNC_RE


def est_tokens(num_bytes: int) -> int:
    return max(0, (num_bytes + 3) // 4)


def parse_ignore_lines(ignore_path: str) -> list[str]:
    if not os.path.isfile(ignore_path):
        return []
    out = []
    with open(ignore_path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if s and not s.startswith("#"):
                out.append(s)
    return out


def extract_symbols(path: str, ext: str) -> list[tuple[str, int]]:
    pat = FUNC_PATTERNS.get(ext)
    if not pat:
        return []
    found: list[tuple[str, int]] = []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for lineno, line in enumerate(f, 1):
                m = pat.match(line)
                if not m:
                    continue
                name = next((g for g in m.groups() if g), None)
                if not name or len(name) < 4:
                    continue
                low = name.lower()
                if low in TRIVIAL_SYMBOLS or low.startswith(("test_", "_call_", "call_", "__")):
                    continue
                found.append((name, lineno))
    except OSError:
        return []
    return found


def main() -> int:
    ap = argparse.ArgumentParser(description="Audit workspace token bloat and duplicate helpers.")
    ap.add_argument("--root", default=".", help="Workspace or repository root to inspect")
    ap.add_argument("--top", type=int, default=15, help="Number of top directories/files to display")
    ap.add_argument("--large-kb", type=int, default=80, help="Flag single text/data files >= KB")
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        print(f"Error: directory not found: {root}", file=sys.stderr)
        return 1

    dir_bytes: dict[str, int] = collections.defaultdict(int)
    file_entries: list[tuple[int, str]] = []
    noisy_hits: list[str] = []
    vendor_dirs_seen: set[str] = set()
    dup_map: dict[str, list[tuple[str, int]]] = collections.defaultdict(list)
    total_bytes = 0
    total_files = 0

    for cur_dir, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d != ".git")
        rel_dir = os.path.relpath(cur_dir, root).replace("\\", "/")
        top_part = rel_dir.split("/", 1)[0] if rel_dir != "." else "."

        # Record vendor/build dir hits if encountered at top/second level, then skip symbol scan inside them
        parts = set(rel_dir.split("/")) if rel_dir != "." else set()
        in_ignored_tree = bool(parts & DEFAULT_IGNORED_DIRS)
        for d in list(dirnames):
            if d == ".cache":
                continue
            if d in DEFAULT_IGNORED_DIRS or d.lower().endswith(("backup", "_backup", "bak")):
                r = os.path.relpath(os.path.join(cur_dir, d), root).replace("\\", "/")
                vendor_dirs_seen.add(r + "/")

        for fn in filenames:
            fp = os.path.join(cur_dir, fn)
            try:
                sz = os.path.getsize(fp)
            except OSError:
                continue
            rel = os.path.relpath(fp, root).replace("\\", "/")
            total_files += 1
            total_bytes += sz
            dir_bytes[top_part] += sz
            file_entries.append((sz, rel))

            ext = os.path.splitext(fn)[1].lower()
            low_fn = fn.lower()
            if (
                ext in NOISY_FILE_EXTS
                or low_fn in NOISY_FILENAMES
                or fn.endswith((".min.js", ".min.css"))
                or sz >= args.large_kb * 1024
            ):
                if not in_ignored_tree:
                    noisy_hits.append(f"{rel} ({sz // 1024} KB)")

            if not in_ignored_tree and ext in SOURCE_EXTS and not fn.endswith((".min.js", ".min.css")):
                for sym, ln in extract_symbols(fp, ext):
                    dup_map[sym].append((rel, ln))

    print(f"=== TOKEN AUDIT: {root} ===")
    print(f"Total files (excluding .git): {total_files} | Total size: {total_bytes:,} B (~{est_tokens(total_bytes):,} tok)")

    print("\n--- Instruction / Cache / Ignore Files ---")
    check_files = ["AGENTS.md", "GEMINI.md", "CLAUDE.md", ".ignore"]
    for cf in check_files:
        p = os.path.join(root, cf)
        if os.path.isfile(p):
            sz = os.path.getsize(p)
            print(f"  {cf:<24} {sz:>7,} B (~{est_tokens(sz):>5,} tok)")
    cache_dir = os.path.join(root, ".cache")
    if os.path.isdir(cache_dir):
        csum = 0
        for fn in sorted(os.listdir(cache_dir)):
            p = os.path.join(cache_dir, fn)
            if os.path.isfile(p):
                sz = os.path.getsize(p)
                csum += sz
                print(f"  .cache/{fn:<17} {sz:>7,} B (~{est_tokens(sz):>5,} tok)")
        print(f"  .cache TOTAL             {csum:>7,} B (~{est_tokens(csum):>5,} tok)")

    print(f"\n--- Top {args.top} Top-Level Entries by Size ---")
    for d, b in sorted(dir_bytes.items(), key=lambda kv: kv[1], reverse=True)[: args.top]:
        print(f"  {b:>12,} B (~{est_tokens(b):>9,} tok) | {d}")

    print(f"\n--- Top {args.top} Largest Files ---")
    for sz, rel in sorted(file_entries, reverse=True)[: args.top]:
        print(f"  {sz:>12,} B (~{est_tokens(sz):>9,} tok) | {rel}")

    print("\n--- Suggested .ignore Candidates ---")
    if vendor_dirs_seen:
        for vd in sorted(vendor_dirs_seen)[:20]:
            print(f"  [dir]  {vd}")
    if noisy_hits:
        for nh in noisy_hits[:20]:
            print(f"  [file] {nh}")
    if not vendor_dirs_seen and not noisy_hits:
        print("  (no obvious vendor dirs or oversized files detected)")

    existing_ignores = parse_ignore_lines(os.path.join(root, ".ignore"))
    if existing_ignores:
        print(f"\nExisting .ignore rules ({len(existing_ignores)}): {', '.join(existing_ignores[:12])}")

    print("\n--- Duplicate Symbol Radar (defined in >= 2 source files) ---")
    dups = []
    for sym, locs in dup_map.items():
        distinct_files = {r for r, _ in locs}
        if len(distinct_files) >= 2:
            dups.append((len(distinct_files), sym, locs))
    dups.sort(key=lambda x: (-x[0], x[1].lower()))
    if not dups:
        print("  (no cross-file duplicate symbols detected)")
    else:
        for cnt, sym, locs in dups[:25]:
            preview = ", ".join(f"{r}:{ln}" for r, ln in locs[:4])
            if len(locs) > 4:
                preview += f", +{len(locs) - 4} more"
            print(f"  {sym} ({cnt} files): {preview}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
