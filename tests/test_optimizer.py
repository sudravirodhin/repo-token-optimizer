#!/usr/bin/env python3
"""Unit tests for repo-token-optimizer scripts."""

from __future__ import annotations

import contextlib
import io
import os
import sys
import tempfile
import unittest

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


if __name__ == "__main__":
    unittest.main()
