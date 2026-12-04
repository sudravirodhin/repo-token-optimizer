#!/usr/bin/env python3
"""Generate a compact .cache/codebase_index.md map with Shared Helpers & Duplicate Radar."""

from __future__ import annotations

import argparse
import collections
from dataclasses import dataclass
import fnmatch
import os
import re
import sys

SOURCE_EXTS = {
    ".py", ".ts", ".tsx", ".js", ".jsx", ".php", ".lua", ".rs", ".go",
    ".cs", ".ps1", ".c", ".cpp", ".cc", ".h", ".hpp",
}

SKIP_DIRS = {
    ".git", ".hg", ".svn", ".cache", "node_modules", "target", "dist", "build",
    "out", ".next", ".venv", "venv", "__pycache__", "vendor", "third_party",
    "Binaries", "Intermediate", "Saved", "assets",
}

HELPER_PATH_HINT = re.compile(r"(?:^|/)(?:utils?|helpers?|shared|common|lib|core|config)(?:/|_|\.)", re.I)

LIFECYCLE_EXPORTS = {
    "init", "setup", "reset", "clear", "clearcache", "create", "destroy",
    "show", "hide", "toggle", "isvalid", "isalive", "isshowing", "update",
    "tick", "sync", "render", "draw", "ensureui", "main", "new",
}

# Symbol extractors per language returning list[(symbol_name, line_number)]
LUA_EXPORT_RE = re.compile(r"^\s*(?:local\s+)?function\s+((?:[A-Za-z_]\w*[.:])?[A-Za-z_]\w+)\s*\(|^\s*([A-Z]\w*\.[A-Za-z_]\w+)\s*=")
PY_SYM_RE = re.compile(r"^(?:async\s+)?(?:def|class)\s+([A-Za-z_]\w*)\s*[:(]")
JS_SYM_RE = re.compile(
    r"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?(?:function|class|interface|type)\s+([A-Za-z_$][\w$]*)\b"
    r"|^\s*export\s+(?:const|let)\s+([A-Za-z_$][\w$]*)\s*="
)
RS_SYM_RE = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:fn|struct|enum|trait)\s+([A-Za-z_]\w*)\b")
GO_SYM_RE = re.compile(r"^\s*func\s+(?:\([^)]*\)\s+)?([A-Za-z_]\w*)\s*\(|^\s*type\s+([A-Za-z_]\w*)\s+(?:struct|interface)\b")
PHP_SYM_RE = re.compile(
    r"^\s*(?:(?:abstract|final|readonly)\s+)*(?:class|interface|trait|enum)\s+([A-Za-z_]\w*)\b"
    r"|^\s*(?:(?:public|protected|private|static|abstract|final)\s+)*function\s+&?([A-Za-z_]\w*)\s*\("
)
PS_SYM_RE = re.compile(r"^\s*function\s+([A-Za-z_][\w-]*)\b")
C_SYM_RE = re.compile(r"^(?:[\w:*&<>]+\s+)+([A-Za-z_]\w*)\s*\([^;]*$")


_IS_WINDOWS = os.name == "nt"
_RE_FLAGS = re.IGNORECASE if _IS_WINDOWS else 0
_GLOB_META = frozenset("*?[")


_DATACLASS_KW = {"frozen": True, "slots": True} if sys.version_info >= (3, 10) else {"frozen": True}


@dataclass(**_DATACLASS_KW)
class IgnoreRules:
    """Pre-compiled .ignore / --exclude rules for O(1) literal checks and regex matching."""

    literal_names: frozenset[str]
    literal_dir_names: frozenset[str]
    literal_prefix_set: frozenset[str]
    literal_prefix_slashes: tuple[str, ...]
    literal_dir_prefix_set: frozenset[str]
    literal_dir_prefix_slashes: tuple[str, ...]
    segment_globs: tuple[re.Pattern[str], ...]
    segment_dir_globs: tuple[re.Pattern[str], ...]
    full_rel_globs: tuple[re.Pattern[str], ...]
    path_dir_globs: tuple[tuple[re.Pattern[str], re.Pattern[str]], ...]
    active: bool


@dataclass(**_DATACLASS_KW)
class IndexSummary:
    """Invariant aggregates across compaction passes."""

    total_loc: int
    helpers: list[tuple[str, int, list[tuple[str, int]]]]
    dups: list[tuple[int, str, list[tuple[str, int]]]]


def _norm_case(path: str) -> str:
    return path.lower() if _IS_WINDOWS else path


def load_ignore_globs(root: str) -> list[str]:
    p = os.path.join(root, ".ignore")
    if not os.path.isfile(p):
        return []
    globs: list[str] = []
    with open(p, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if s and not s.startswith("#"):
                globs.append(s)
    return globs


def compile_ignore_rules(raw_globs: list[str]) -> IgnoreRules:
    """Compile raw .ignore / --exclude patterns once for fast segment and path pruning."""
    literal_names: set[str] = set()
    literal_dir_names: set[str] = set()
    literal_prefixes: list[str] = []
    literal_dir_prefixes: list[str] = []
    segment_globs: list[re.Pattern[str]] = []
    segment_dir_globs: list[re.Pattern[str]] = []
    full_rel_globs: list[re.Pattern[str]] = []
    path_dir_globs: list[tuple[re.Pattern[str], re.Pattern[str]]] = []

    for raw in raw_globs:
        norm = raw.strip().replace("\\", "/")
        if not norm or norm.startswith("#"):
            continue
        dir_only = norm.endswith("/")
        anchored = norm.startswith("/")
        g = norm.strip("/")
        if not g:
            continue
        g_cmp = _norm_case(g)
        has_glob = any(ch in _GLOB_META for ch in g_cmp)

        if anchored or "/" in g_cmp:
            if not has_glob:
                if dir_only:
                    literal_dir_prefixes.append(g_cmp)
                else:
                    literal_prefixes.append(g_cmp)
            elif dir_only:
                path_dir_globs.append((
                    re.compile(fnmatch.translate(g_cmp), _RE_FLAGS),
                    re.compile(fnmatch.translate(g_cmp + "/*"), _RE_FLAGS),
                ))
            else:
                full_rel_globs.append(re.compile(fnmatch.translate(g_cmp), _RE_FLAGS))
        else:
            if not has_glob:
                (literal_dir_names if dir_only else literal_names).add(g_cmp)
            else:
                pat = re.compile(fnmatch.translate(g_cmp), _RE_FLAGS)
                if dir_only:
                    segment_dir_globs.append(pat)
                else:
                    segment_globs.append(pat)
                    if "*" in g_cmp or "?" in g_cmp:
                        full_rel_globs.append(pat)

    lit_pref_uniq = tuple(dict.fromkeys(literal_prefixes))
    lit_dir_pref_uniq = tuple(dict.fromkeys(literal_dir_prefixes))
    active = bool(
        literal_names
        or literal_dir_names
        or lit_pref_uniq
        or lit_dir_pref_uniq
        or segment_globs
        or segment_dir_globs
        or full_rel_globs
        or path_dir_globs
    )
    return IgnoreRules(
        literal_names=frozenset(literal_names),
        literal_dir_names=frozenset(literal_dir_names),
        literal_prefix_set=frozenset(lit_pref_uniq),
        literal_prefix_slashes=tuple(p + "/" for p in lit_pref_uniq),
        literal_dir_prefix_set=frozenset(lit_dir_pref_uniq),
        literal_dir_prefix_slashes=tuple(p + "/" for p in lit_dir_pref_uniq),
        segment_globs=tuple(segment_globs),
        segment_dir_globs=tuple(segment_dir_globs),
        full_rel_globs=tuple(full_rel_globs),
        path_dir_globs=tuple(path_dir_globs),
        active=active,
    )


def _matches_segment(seg_cmp: str, rules: IgnoreRules, *, is_dir: bool) -> bool:
    if seg_cmp in rules.literal_names or any(p.match(seg_cmp) for p in rules.segment_globs):
        return True
    if is_dir and (
        seg_cmp in rules.literal_dir_names or any(p.match(seg_cmp) for p in rules.segment_dir_globs)
    ):
        return True
    return False


def _matches_path(rel_cmp: str, rules: IgnoreRules, *, is_dir: bool) -> bool:
    if rules.literal_prefix_set and (
        rel_cmp in rules.literal_prefix_set or rel_cmp.startswith(rules.literal_prefix_slashes)
    ):
        return True
    if rules.literal_dir_prefix_set and (
        (is_dir and rel_cmp in rules.literal_dir_prefix_set)
        or rel_cmp.startswith(rules.literal_dir_prefix_slashes)
    ):
        return True
    if is_dir:
        return any(
            dir_pat.match(rel_cmp) or desc_pat.match(rel_cmp)
            for dir_pat, desc_pat in rules.path_dir_globs
        )
    return any(p.match(rel_cmp) for p in rules.full_rel_globs) or any(
        desc_pat.match(rel_cmp) for _, desc_pat in rules.path_dir_globs
    )


def is_excluded(rel: str, globs: IgnoreRules | list[str], *, is_dir: bool = False) -> bool:
    rules = globs if isinstance(globs, IgnoreRules) else compile_ignore_rules(globs)
    if not rules.active:
        return False
    rel_cmp = _norm_case(rel.replace("\\", "/"))
    parts = rel_cmp.split("/")
    if is_dir:
        if any(_matches_segment(part, rules, is_dir=True) for part in parts):
            return True
    else:
        if _matches_segment(parts[-1], rules, is_dir=False):
            return True
        if any(_matches_segment(part, rules, is_dir=True) for part in parts[:-1]):
            return True
    return _matches_path(rel_cmp, rules, is_dir=is_dir)


def extract_module_info(path: str, ext: str) -> tuple[int, list[tuple[str, int]]]:
    syms: list[tuple[str, int]] = []
    seen: set[str] = set()
    loc = 0
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for loc, raw in enumerate(f, 1):
                s = raw.lstrip()
                if not s or s.startswith(("--", "//", "#", "/*")):
                    continue

                name: str | None = None
                if ext == ".lua":
                    m = LUA_EXPORT_RE.match(raw)
                    if m:
                        cand = m.group(1) or m.group(2)
                        if cand and (not s.startswith("local ") or "." in cand or ":" in cand):
                            name = cand
                elif ext == ".py":
                    m = PY_SYM_RE.match(raw)
                    if m and not m.group(1).startswith("_"):
                        name = m.group(1)
                elif ext in (".ts", ".tsx", ".js", ".jsx"):
                    m = JS_SYM_RE.match(raw)
                    if m:
                        name = m.group(1) or m.group(2)
                elif ext == ".rs":
                    m = RS_SYM_RE.match(raw)
                    if m:
                        name = m.group(1)
                elif ext == ".go":
                    m = GO_SYM_RE.match(raw)
                    if m:
                        name = m.group(1) or m.group(2)
                elif ext == ".php":
                    m = PHP_SYM_RE.match(raw)
                    if m:
                        cand = m.group(1) or m.group(2)
                        if cand and not cand.startswith("__"):
                            name = cand
                elif ext == ".ps1":
                    m = PS_SYM_RE.match(raw)
                    if m:
                        name = m.group(1)
                elif ext in (".c", ".cpp", ".cc", ".h", ".hpp", ".cs"):
                    m = C_SYM_RE.match(raw.rstrip("\r\n"))
                    if m and m.group(1) not in ("if", "for", "while", "switch", "catch"):
                        name = m.group(1)

                if name and name not in seen:
                    seen.add(name)
                    syms.append((name, loc))
    except OSError:
        return 0, []

    return loc, syms


def detect_src_dirs(root: str, src_arg: str) -> list[str]:
    if src_arg:
        dirs = []
        for s in src_arg.split(","):
            p = os.path.abspath(os.path.join(root, s.strip()))
            if os.path.isdir(p):
                dirs.append(p)
        return dirs or [root]

    candidates = ["src", "app", "lib", "pkg", "cmd", "Scripts"]
    found = [os.path.join(root, c) for c in candidates if os.path.isdir(os.path.join(root, c))]
    return found or [root]


def build_index_summary(modules: list[tuple[str, int, list[tuple[str, int]]]]) -> IndexSummary:
    """Compute compaction-invariant LOC, helper list, and duplicate-symbol aggregates."""
    total_loc = sum(loc for _, loc, _ in modules)
    helpers = [m for m in modules if HELPER_PATH_HINT.search(m[0]) and m[2]]

    bare_map: dict[str, list[tuple[str, int]]] = collections.defaultdict(list)
    for rel, _, syms in modules:
        for sym, ln in syms:
            bare = sym.split(".")[-1].split(":")[-1]
            if len(bare) >= 4 and bare.lower() not in LIFECYCLE_EXPORTS and not bare.startswith(("call_", "_call_")):
                bare_map[bare].append((rel, ln))

    dups: list[tuple[int, str, list[tuple[str, int]]]] = []
    for sym, locs in bare_map.items():
        distinct_count = len({r for r, _ in locs})
        if distinct_count >= 2:
            dups.append((distinct_count, sym, locs))
    dups.sort(key=lambda x: (-x[0], x[1].lower()))
    return IndexSummary(total_loc=total_loc, helpers=helpers, dups=dups)


def _format_module_line(rel: str, loc: int, syms: list[tuple[str, int]], max_per_mod: int) -> str:
    if not syms:
        return f"- `{rel}` ({loc}L)"
    fmt = ", ".join(f"`{s}:{ln}`" for s, ln in syms[:max_per_mod])
    if len(syms) > max_per_mod:
        fmt += f" *(+{len(syms) - max_per_mod})*"
    return f"- `{rel}` ({loc}L): {fmt}"


def render_markdown(
    root: str,
    modules: list[tuple[str, int, list[tuple[str, int]]]],
    max_per_mod: int,
    max_dups: int,
    summary: IndexSummary | None = None,
) -> str:
    if summary is None:
        summary = build_index_summary(modules)

    lines = [
        "# Codebase Index",
        f"Auto-generated map of `{len(modules)}` source files ({summary.total_loc:,} LOC). Read target `sym:Line` slices instead of whole files; reuse **Shared Helpers** before adding new utilities.",
        "",
        "## 1. Shared Helpers & Canonical Utilities",
    ]

    if not summary.helpers:
        lines.append("- *(none matched utils/helpers/shared/common/lib/core paths)*")
    else:
        for rel, loc, syms in summary.helpers:
            lines.append(_format_module_line(rel, loc, syms, max_per_mod))

    lines.append("")
    lines.append("## 2. Duplicate Symbol Radar (Consolidation Candidates)")
    if not summary.dups:
        lines.append("- *(no non-lifecycle cross-module symbol duplicates detected)*")
    else:
        for cnt, sym, locs in summary.dups[:max_dups]:
            loc_str = ", ".join(f"`{r}:{ln}`" for r, ln in locs[:4])
            if len(locs) > 4:
                loc_str += f" (+{len(locs) - 4})"
            lines.append(f"- `{sym}` ({cnt}x): {loc_str}")

    lines.append("")
    lines.append("## 3. Module Map")
    for rel, loc, syms in modules:
        lines.append(_format_module_line(rel, loc, syms, max_per_mod))

    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate a compact .cache/codebase_index.md.")
    ap.add_argument("--root", default=".", help="Repository root")
    ap.add_argument("--src", default="", help="Comma-separated source subdirs (auto-detected if omitted)")
    ap.add_argument("--out", default="", help="Output markdown path (default <root>/.cache/codebase_index.md)")
    ap.add_argument("--max-bytes", type=int, default=12000, help="Target byte cap (auto-compacts export count)")
    ap.add_argument("--exclude", default="", help="Extra comma-separated fnmatch exclusions")
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        print(f"Error: root not found: {root}", file=sys.stderr)
        return 1

    out_path = os.path.abspath(args.out) if args.out else os.path.join(root, ".cache", "codebase_index.md")
    ignores = load_ignore_globs(root)
    if args.exclude:
        ignores.extend(e.strip() for e in args.exclude.split(",") if e.strip())
    rules = compile_ignore_rules(ignores)

    scan_dirs = detect_src_dirs(root, args.src)
    modules: list[tuple[str, int, list[tuple[str, int]]]] = []
    seen_paths: set[str] = set()

    for sdir in scan_dirs:
        sdir_norm = os.path.normpath(sdir)
        rel_sdir = os.path.relpath(sdir_norm, root).replace("\\", "/")
        if rules.active and rel_sdir != "." and is_excluded(rel_sdir, rules, is_dir=True):
            continue
        base_rel = "" if rel_sdir == "." else rel_sdir
        prefix_len = len(sdir_norm) if sdir_norm.endswith(os.sep) else len(sdir_norm) + 1

        for cur_dir, dirnames, filenames in os.walk(sdir_norm):
            if cur_dir == sdir_norm:
                rel_dir = base_rel
            else:
                sub = cur_dir[prefix_len:].replace("\\", "/")
                rel_dir = f"{base_rel}/{sub}" if base_rel else sub

            if rules.active:
                rel_dir_cmp = _norm_case(rel_dir) if rel_dir else ""
                kept_dirs = []
                for d in dirnames:
                    if d in SKIP_DIRS or d.startswith("."):
                        continue
                    d_cmp = _norm_case(d)
                    rel_sub_cmp = f"{rel_dir_cmp}/{d_cmp}" if rel_dir_cmp else d_cmp
                    if _matches_segment(d_cmp, rules, is_dir=True) or _matches_path(rel_sub_cmp, rules, is_dir=True):
                        continue
                    kept_dirs.append(d)
                kept_dirs.sort()
                dirnames[:] = kept_dirs
            else:
                dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))

            for fn in sorted(filenames):
                ext = os.path.splitext(fn)[1].lower()
                if ext not in SOURCE_EXTS or fn.lower().endswith((".min.js", ".min.css")):
                    continue
                fp = os.path.join(cur_dir, fn)
                if fp in seen_paths:
                    continue
                rel = f"{rel_dir}/{fn}" if rel_dir else fn
                if rules.active:
                    fn_cmp = _norm_case(fn)
                    rel_cmp = _norm_case(rel)
                    if _matches_segment(fn_cmp, rules, is_dir=False) or _matches_path(rel_cmp, rules, is_dir=False):
                        continue
                seen_paths.add(fp)
                loc, syms = extract_module_info(fp, ext)
                modules.append((rel, loc, syms))

    modules.sort(key=lambda m: m[0])

    summary = build_index_summary(modules)
    encoded = b""
    for cap_syms, cap_dups in ((20, 15), (12, 12), (8, 10), (5, 8), (3, 6)):
        md = render_markdown(root, modules, cap_syms, cap_dups, summary=summary)
        encoded = md.encode("utf-8")
        if len(encoded) <= args.max_bytes:
            break

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(encoded)

    b = len(encoded)
    print(f"Wrote {out_path} ({b} bytes / ~{(b + 3) // 4} tok, {len(modules)} modules)")
    if b > args.max_bytes:
        print(f"Warning: {b} bytes exceeds --max-bytes={args.max_bytes}; split or narrow --src.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
