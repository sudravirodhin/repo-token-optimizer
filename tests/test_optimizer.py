#!/usr/bin/env python3
"""Unit tests for repo-token-optimizer scripts."""

from __future__ import annotations

import contextlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "skills", "repo-token-optimizer", "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import audit_tokens  # noqa: E402
import generate_cache  # noqa: E402


def _write_text(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


class TestRepoTokenOptimizer(unittest.TestCase):
    def _make_sample_repo(self, root: str) -> None:
        _write_text(os.path.join(root, "AGENTS.md"), "# Sample Agents\nKeep searches scoped.\n")
        _write_text(os.path.join(root, ".ignore"), "ignored_mod/\n")
        _write_text(os.path.join(root, ".cache", "runtime_limits.md"), "# Limits\n- Cap: 100\n")

        _write_text(
            os.path.join(root, "src", "utils", "formatting.py"),
            "def format_banner(title: str) -> str:\n    return title.strip()\n",
        )
        _write_text(
            os.path.join(root, "src", "module_a.py"),
            "def normalize_entry(item: str) -> str:\n    return item.lower()\n",
        )
        _write_text(
            os.path.join(root, "src", "module_b.ts"),
            "export function normalize_entry(item: string): string {\n  return item.toLowerCase();\n}\n",
        )
        _write_text(
            os.path.join(root, "src", "helper.lua"),
            "function M.build_tag(name)\n  return name\nend\n",
        )
        _write_text(
            os.path.join(root, "src", "runner.ps1"),
            "function Invoke-CleanTask {\n  Write-Output 'ok'\n}\n",
        )
        _write_text(
            os.path.join(root, "src", "legacy_service.php"),
            "<?php\nclass LegacyService {\n  public function __construct() {}\n  public static function normalize_entry($item) {\n    return strtolower($item);\n  }\n}\n",
        )
        _write_text(
            os.path.join(root, "src", "ignored_mod", "skip_me.py"),
            "def normalize_entry(x: str) -> str:\n    return x\n",
        )
        _write_text(os.path.join(root, "node_modules", "pkg", "index.js"), "console.log('vendor');\n")
        _write_text(os.path.join(root, "package-lock.json"), "{}\n")

    def test_audit_tokens_detects_bloat_and_duplicates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self._make_sample_repo(tmp)
            buf = io.StringIO()
            old_argv = sys.argv
            try:
                sys.argv = ["audit_tokens.py", "--root", tmp, "--top", "5"]
                with contextlib.redirect_stdout(buf):
                    rc = audit_tokens.main()
            finally:
                sys.argv = old_argv

            self.assertEqual(rc, 0)
            out = buf.getvalue()
            self.assertIn("AGENTS.md", out)
            self.assertIn(".cache/runtime_limits.md", out)
            self.assertIn("node_modules/", out)
            self.assertIn("package-lock.json", out)
            self.assertIn("normalize_entry", out)

    def test_generate_cache_respects_ignore_shared_helpers_and_compaction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self._make_sample_repo(tmp)
            out_md = os.path.join(tmp, ".cache", "codebase_index.md")
            buf = io.StringIO()
            old_argv = sys.argv
            try:
                sys.argv = ["generate_cache.py", "--root", tmp, "--out", out_md]
                with contextlib.redirect_stdout(buf):
                    rc = generate_cache.main()
            finally:
                sys.argv = old_argv

            self.assertEqual(rc, 0)
            self.assertTrue(os.path.isfile(out_md))
            with open(out_md, encoding="utf-8") as f:
                md = f.read()

            self.assertIn("## 1. Shared Helpers & Canonical Utilities", md)
            self.assertIn("src/utils/formatting.py", md)
            self.assertIn("format_banner", md)
            self.assertIn("## 2. Duplicate Symbol Radar", md)
            self.assertIn("`normalize_entry` (3x):", md)
            self.assertIn("src/legacy_service.php", md)
            self.assertIn("LegacyService", md)
            self.assertNotIn("__construct", md)
            self.assertIn("src/helper.lua", md)
            self.assertIn("src/runner.ps1", md)
            self.assertNotIn("skip_me.py", md)
            self.assertNotIn("node_modules", md)

            # Verify --max-bytes compaction kicks in cleanly
            many_funcs = "\n".join(f"def generated_helper_{i}():\n    return {i}\n" for i in range(40))
            _write_text(os.path.join(tmp, "src", "big_mod.py"), many_funcs)
            buf2 = io.StringIO()
            try:
                sys.argv = ["generate_cache.py", "--root", tmp, "--out", out_md, "--max-bytes", "900"]
                with contextlib.redirect_stdout(buf2):
                    rc2 = generate_cache.main()
            finally:
                sys.argv = old_argv
            self.assertEqual(rc2, 0)
            with open(out_md, encoding="utf-8") as f:
                compact_md = f.read()
            self.assertIn("*(+", compact_md)

    def _run_cli(self, fn, argv: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        old_argv = sys.argv
        try:
            sys.argv = argv
            with contextlib.redirect_stdout(buf):
                rc = fn()
        finally:
            sys.argv = old_argv
        return rc, buf.getvalue()

    def test_compile_ignore_rules_and_subtree_pruning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _write_text(
                os.path.join(tmp, ".ignore"),
                "ignored_mod/\n/anchored_dir/\nsrc/gen_*/\n*.gen.py\n/src/exact.py\n",
            )
            _write_text(os.path.join(tmp, "src", "keep.py"), "def keep_func():\n    return 1\n")
            _write_text(os.path.join(tmp, "src", "exact.py"), "def exact_func():\n    return 1\n")
            _write_text(os.path.join(tmp, "src", "sub", "exact.py"), "def nested_exact():\n    return 1\n")
            _write_text(os.path.join(tmp, "src", "sub", "keep_sub.py"), "def keep_sub():\n    return 1\n")
            _write_text(os.path.join(tmp, "src", "gen_a.py"), "def gen_file_keep():\n    return 1\n")
            _write_text(os.path.join(tmp, "src", "gen_1", "deep", "drop.py"), "def drop_gen():\n    return 1\n")
            _write_text(os.path.join(tmp, "src", "ignored_mod", "deep", "skip.py"), "def skip_deep():\n    return 1\n")
            _write_text(os.path.join(tmp, "src", "other", "anchored_dir", "keep_nested.py"), "def keep_anc():\n    return 1\n")
            _write_text(os.path.join(tmp, "src", "auto.gen.py"), "def skip_glob():\n    return 1\n")

            raw = generate_cache.load_ignore_globs(tmp)
            self.assertIn("ignored_mod/", raw)
            rules = generate_cache.compile_ignore_rules(raw)

            self.assertTrue(generate_cache.is_excluded("src/ignored_mod/deep/skip.py", rules))
            self.assertTrue(generate_cache.is_excluded("src/gen_1/deep/drop.py", rules))
            self.assertFalse(generate_cache.is_excluded("src/gen_a.py", rules))
            self.assertTrue(generate_cache.is_excluded("src/exact.py", rules))
            self.assertFalse(generate_cache.is_excluded("src/sub/exact.py", rules))
            self.assertTrue(generate_cache.is_excluded("anchored_dir/bundle.js", rules))
            self.assertFalse(generate_cache.is_excluded("src/other/anchored_dir/keep_nested.py", rules))
            self.assertTrue(generate_cache.is_excluded("src/auto.gen.py", rules))
            self.assertTrue(generate_cache.is_excluded("src/a/b/c.py", ["src*c.py"]))

            visited_dirs: list[str] = []
            real_walk = os.walk

            def spy_walk(top: str, *args, **kwargs):
                for cur_dir, dirnames, filenames in real_walk(top, *args, **kwargs):
                    visited_dirs.append(os.path.relpath(cur_dir, tmp).replace("\\", "/"))
                    yield cur_dir, dirnames, filenames

            out_md = os.path.join(tmp, ".cache", "codebase_index.md")
            with mock.patch("generate_cache.os.walk", side_effect=spy_walk):
                rc, _ = self._run_cli(
                    generate_cache.main,
                    ["generate_cache.py", "--root", tmp, "--out", out_md, "--exclude", "src/sub/exact.py"],
                )
            self.assertEqual(rc, 0)
            self.assertFalse(any("ignored_mod" in d for d in visited_dirs), visited_dirs)
            self.assertFalse(any("gen_1" in d for d in visited_dirs), visited_dirs)

            with open(out_md, encoding="utf-8") as f:
                md = f.read()
            self.assertIn("src/keep.py", md)
            self.assertIn("src/gen_a.py", md)
            self.assertIn("src/other/anchored_dir/keep_nested.py", md)
            self.assertIn("src/sub/keep_sub.py", md)
            self.assertNotIn("src/exact.py", md)
            self.assertNotIn("src/sub/exact.py", md)
            self.assertNotIn("auto.gen.py", md)
            self.assertNotIn("drop.py", md)
            self.assertNotIn("skip.py", md)

            # Direct --src inside an ignored dir is still excluded, while --src .cache remains traversable
            rc_ign, _ = self._run_cli(
                generate_cache.main,
                ["generate_cache.py", "--root", tmp, "--src", "src/ignored_mod", "--out", out_md],
            )
            self.assertEqual(rc_ign, 0)
            with open(out_md, encoding="utf-8") as f:
                self.assertIn("`0` source files", f.read())

            _write_text(os.path.join(tmp, ".cache", "helper.py"), "def cache_probe():\n    return 1\n")
            rc_cache, _ = self._run_cli(
                generate_cache.main,
                ["generate_cache.py", "--root", tmp, "--src", ".cache", "--out", out_md],
            )
            self.assertEqual(rc_cache, 0)
            with open(out_md, encoding="utf-8") as f:
                self.assertIn(".cache/helper.py", f.read())

    def test_audit_tokens_scandir_totals_tiebreak_and_nested_vendor_pruning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            payload = "x" * 100
            for name in ("a.txt", "b.txt", "c.txt", "d.txt", "e.txt"):
                _write_text(os.path.join(tmp, "src", name), payload)
            _write_text(os.path.join(tmp, "src", "big.txt"), "y" * 200)
            _write_text(os.path.join(tmp, "node_modules", "pkg", "node_modules", "nested.js"), "z" * 150)
            _write_text(os.path.join(tmp, "node_modules", "pkg", "old_backup", "dump.bin"), "w" * 50)
            _write_text(os.path.join(tmp, "src", "old_backup", "keep_flag.txt"), "ok")

            rc, out = self._run_cli(
                audit_tokens.main,
                ["audit_tokens.py", "--root", tmp, "--top", "3"],
            )
            self.assertEqual(rc, 0)
            expected_bytes = 5 * 100 + 200 + 150 + 50 + 2
            self.assertIn(f"Total files (excluding .git): 9 | Total size: {expected_bytes:,} B", out)

            # Nested vendor/backup dirs inside node_modules must not be flagged
            candidates_section = out.split("--- Suggested .ignore Candidates ---", 1)[1].split("--- Duplicate", 1)[0]
            self.assertIn("[dir]  node_modules/", candidates_section)
            self.assertIn("[dir]  src/old_backup/", candidates_section)
            self.assertNotIn("node_modules/pkg/node_modules/", candidates_section)
            self.assertNotIn("node_modules/pkg/old_backup/", candidates_section)

            # Top 3 largest files preserve (size, rel) reverse tie-breaking
            top_section = out.split("--- Top 3 Largest Files ---", 1)[1].split("--- Suggested", 1)[0]
            top_lines = [line.strip() for line in top_section.strip().splitlines()]
            self.assertEqual(len(top_lines), 3)
            self.assertTrue(top_lines[0].endswith("| src/big.txt"))
            self.assertTrue(top_lines[1].endswith("| node_modules/pkg/node_modules/nested.js"))
            self.assertTrue(top_lines[2].endswith("| src/e.txt"))

            rc_zero, out_zero = self._run_cli(
                audit_tokens.main,
                ["audit_tokens.py", "--root", tmp, "--top", "0"],
            )
            self.assertEqual(rc_zero, 0)
            self.assertIn("--- Top 0 Largest Files ---", out_zero)

    def test_extract_module_info_streaming_and_summary_parity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            empty_py = os.path.join(tmp, "empty.py")
            no_nl_c = os.path.join(tmp, "no_nl.c")
            _write_text(empty_py, "")
            _write_text(no_nl_c, "/* header */\nint compute_hash(int x)")

            self.assertEqual(generate_cache.extract_module_info(empty_py, ".py"), (0, []))
            self.assertEqual(generate_cache.extract_module_info(no_nl_c, ".c"), (2, [("compute_hash", 2)]))

            modules = [
                ("src/utils/a.py", 10, [("fmt_a", 1), ("shared_op", 5)]),
                ("src/b.py", 20, [("shared_op", 2), ("other_op", 8)]),
            ]
            summary = generate_cache.build_index_summary(modules)
            self.assertEqual(
                generate_cache.render_markdown(tmp, modules, 5, 5),
                generate_cache.render_markdown(tmp, modules, 5, 5, summary=summary),
            )


if __name__ == "__main__":
    unittest.main()
