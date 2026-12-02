#!/usr/bin/env python3
"""Audit workspace/repo token footprint, existing instruction budgets, and duplicate symbols."""

from __future__ import annotations

import argparse
import collections
import heapq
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
    top_heap: list[tuple[int, str]] = []
    noisy_hits: list[str] = []
    vendor_dirs_seen: set[str] = set()
    dup_map: dict[str, list[tuple[str, int]]] = collections.defaultdict(list)
    total_bytes = 0
    total_files = 0
    top_n = args.top
    large_bytes = args.large_kb * 1024

    # Iterative DFS stack: (cur_dir, rel_dir, top_part, in_ignored_tree)
    stack: list[tuple[str, str, str, bool]] = [(root, ".", ".", False)]
    while stack:
        cur_dir, rel_dir, top_part, in_ignored_tree = stack.pop()
        subdirs: list[tuple[str, str, str, bool]] = []
        try:
            with os.scandir(cur_dir) as it:
                for entry in it:
                    name = entry.name
                    try:
                        is_sym = entry.is_symlink()
                        is_dir = entry.is_dir(follow_symlinks=is_sym)
                    except OSError:
                        continue

                    if is_dir:
                        if name == ".git":
                            continue
                        if not in_ignored_tree and name != ".cache":
                            if name in DEFAULT_IGNORED_DIRS or name.lower().endswith(("backup", "_backup", "bak")):
                                r = name if rel_dir == "." else f"{rel_dir}/{name}"
                                vendor_dirs_seen.add(r + "/")
                        if is_sym:
                            continue
                        child_rel = name if rel_dir == "." else f"{rel_dir}/{name}"
                        child_top = name if rel_dir == "." else top_part
                        child_ignored = in_ignored_tree or (name in DEFAULT_IGNORED_DIRS)
                        subdirs.append((entry.path, child_rel, child_top, child_ignored))
                        continue

                    try:
                        if not entry.is_file(follow_symlinks=is_sym):
                            continue
                        sz = entry.stat(follow_symlinks=is_sym).st_size
                    except OSError:
                        continue

                    total_files += 1
                    total_bytes += sz
                    dir_bytes[top_part] += sz

                    rel: str | None = None
                    if top_n > 0 and (len(top_heap) < top_n or sz >= top_heap[0][0]):
                        rel = name if rel_dir == "." else f"{rel_dir}/{name}"
                        item = (sz, rel)
                        if len(top_heap) < top_n:
                            heapq.heappush(top_heap, item)
                        elif item > top_heap[0]:
                            heapq.heapreplace(top_heap, item)

                    if in_ignored_tree:
                        continue

                    ext = os.path.splitext(name)[1].lower()
                    low_fn = name.lower()
                    is_minified = low_fn.endswith((".min.js", ".min.css"))
                    if (
                        ext in NOISY_FILE_EXTS
                        or low_fn in NOISY_FILENAMES
                        or is_minified
                        or sz >= large_bytes
                    ):
                        if rel is None:
                            rel = name if rel_dir == "." else f"{rel_dir}/{name}"
                        noisy_hits.append(f"{rel} ({sz // 1024} KB)")

                    if ext in SOURCE_EXTS and not is_minified:
                        syms = extract_symbols(entry.path, ext)
                        if syms:
                            if rel is None:
                                rel = name if rel_dir == "." else f"{rel_dir}/{name}"
                            for sym, ln in syms:
                                dup_map[sym].append((rel, ln))
        except OSError:
            continue

        if subdirs:
            if not in_ignored_tree and len(subdirs) > 1:
                subdirs.sort(key=lambda item: item[1], reverse=True)
            stack.extend(subdirs)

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

    print(f"\n--- Top {top_n} Top-Level Entries by Size ---")
    top_dirs = heapq.nlargest(top_n, dir_bytes.items(), key=lambda kv: kv[1]) if top_n > 0 else []
    for d, b in top_dirs:
        print(f"  {b:>12,} B (~{est_tokens(b):>9,} tok) | {d}")

    print(f"\n--- Top {top_n} Largest Files ---")
    top_files = heapq.nlargest(top_n, top_heap) if top_n > 0 else []
    for sz, rel in top_files:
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
