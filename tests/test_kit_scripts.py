"""Standard-library regression tests for v5.0 stage --chat exporter."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_CLI = _ROOT / "scripts" / "workflow-cli.py"
_TASK_ID = "tsk-01"


class StageContextTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.root = Path(self._temp.name)
        self.context = self.root / "AgentContext"
        self.tasks = self.context / "Tasks"
        self.task_dir = self.tasks / _TASK_ID
        self.task_dir.mkdir(parents=True)
        self._write_default_context()

    def tearDown(self) -> None:
        self._temp.cleanup()

    def _write(self, relative: str, content: str | bytes) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        return path

    def _write_default_context(self) -> None:
        self._write("AGENTS.md", "# AGENTS v5.0\n宪法红线。\n")
        self._write(".agents/skills/planner-orchestrator/SKILL.md", "# Planner Skill\n")
        self._write(".agents/skills/worker-engine/SKILL.md", "# Worker Skill\n")
        self._write("AgentContext/ProjectBoard.md", "# Board\n")
        self._write("AgentContext/Knowledge/Architecture.md", "# Architecture\nLayered.\n")
        self._write("AgentContext/Knowledge/BuildAndTest.md", "# Build\npython -m unittest\n")
        self._write("AgentContext/Knowledge/ModuleMap.md", "# Modules\n- app\n")
        self._write("AgentContext/Knowledge/Dependencies.md", "# Dependencies\n")
        self._write(
            "AgentContext/Workflow/WorkflowProfile.toml",
            "\n".join(
                [
                    "schema_version = 1",
                    'workflow_version = "v5.0"',
                    'name = "Test Project"',
                    'layers = ["core", "generic"]',
                    "",
                    "[parameters]",
                    "",
                ]
            ),
        )
        self._write(
            "AgentContext/Workflow/WorkflowLock.toml",
            "\n".join(
                [
                    "schema_version = 1",
                    'kit_version = "5.0.0"',
                    'workflow_version = "v5.0"',
                    'project_name = "Test Project"',
                    'profile_hash = "sha256:' + ("a" * 64) + '"',
                    'layers = ["core", "generic"]',
                    'layer_versions = ["core@5.0.0", "generic@5.0.0"]',
                    "",
                ]
            ),
        )

    def run_stage(self, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(_CLI), "stage", str(self.task_dir), *args],
            cwd=cwd or self.root,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )

    def run_stage_json(self, *args: str) -> tuple[subprocess.CompletedProcess[str], dict[str, object]]:
        result = self.run_stage(*args, "--json")
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            self.fail(f"stdout 不是 JSON：{exc}\nstdout={result.stdout}\nstderr={result.stderr}")
        self.assertIsInstance(payload, dict)
        return result, payload


class StageContextTests(StageContextTestBase):
    def test_stage_requires_chat_flag_for_baseline(self) -> None:
        result, payload = self.run_stage_json()
        self.assertEqual(result.returncode, 1)
        self.assertFalse(payload["ok"])
        self.assertIn("--chat", str(payload["error"]))
        self.assertFalse((self.task_dir / "FeedDrop").exists())

    def test_chat_export_bundles_agents_skill_knowledge_and_chat_safe(self) -> None:
        self._write("Assets/Scripts/GameClock.cs", "public class GameClock {}\n")
        self._write("Assets/UI/Hud.uxml", "<ui />\n")

        result, payload = self.run_stage_json(
            "--chat",
            "--role",
            "planner",
            "--files",
            "Assets/Scripts/GameClock.cs",
            "Assets/UI/Hud.uxml",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["mode"], "chat-export")
        feed = self.task_dir / "FeedDrop"
        expected = {
            "L0-AGENTS.md",
            "L0-SKILL-planner-orchestrator.md",
            "L1-Architecture.md",
            "L1-BuildAndTest.md",
            "L2-ProjectBoard.md",
            "L2-ModuleMap.md",
            "L2-Dependencies.md",
            "L3-Assets-Scripts-GameClock.cs",
            "L3-Assets-UI-Hud.uxml.txt",
            "L3-git-recent-context.txt",
        }
        self.assertEqual({path.name for path in feed.iterdir()}, expected)
        manifest = (self.task_dir / "00-ContextManifest.md").read_text(encoding="utf-8")
        self.assertIn("- Workflow Version: v5.0", manifest)
        self.assertIn("- Project Profile: core@5.0.0 + generic@5.0.0", manifest)
        self.assertIn("- Target Chat Role: planner", manifest)
        self.assertIn("`L3-Assets-UI-Hud.uxml.txt` | L3 | `Assets/UI/Hud.uxml`", manifest)

    def test_no_chat_safe_keeps_cold_extension(self) -> None:
        self._write("Assets/UI/Hud.uxml", "<ui />\n")
        result, payload = self.run_stage_json(
            "--chat", "--no-chat-safe", "--files", "Assets/UI/Hud.uxml"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(payload["ok"])
        feed = self.task_dir / "FeedDrop"
        self.assertTrue((feed / "L3-Assets-UI-Hud.uxml").is_file())
        self.assertFalse((feed / "L3-Assets-UI-Hud.uxml.txt").exists())

    def test_incremental_append_creates_round_and_preserves_baseline(self) -> None:
        self._write("src/one.py", "print('one')\n")
        source = self._write("src/two.py", "print('two')\n")
        first = self.run_stage("--chat", "--files", "src/one.py")
        self.assertEqual(first.returncode, 0, first.stderr)

        second, payload = self.run_stage_json(
            "--append", "--reason", "确认调用契约", "--files", "src/two.py"
        )
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["mode"], "need-files")
        self.assertEqual(payload["round"], 1)
        round_dir = self.task_dir / "NeedFiles" / "Round01"
        self.assertTrue((round_dir / "L3-src-two.py").is_file())
        round_manifest = (round_dir / "RoundManifest.md").read_text(encoding="utf-8")
        self.assertIn(hashlib.sha256(source.read_bytes()).hexdigest(), round_manifest)
        manifest = (self.task_dir / "00-ContextManifest.md").read_text(encoding="utf-8")
        self.assertIn("Workflow Version: v5.0", manifest)
        self.assertIn("Need Files Rounds: 1", manifest)
        self.assertIn("### Round01", manifest)

    def test_append_requires_reason_and_rejects_drift_and_duplicates(self) -> None:
        self._write("src/one.py", "print('one')\n")
        self._write("src/two.py", "print('two')\n")
        self.assertEqual(self.run_stage("--chat", "--files", "src/one.py").returncode, 0)

        no_reason = self.run_stage("--append", "--files", "src/two.py", "--json")
        self.assertEqual(no_reason.returncode, 1)
        self.assertIn("reason", json.loads(no_reason.stdout)["error"].lower())

        dup = self.run_stage("--append", "--reason", "重复", "--files", "src/one.py", "--json")
        self.assertEqual(dup.returncode, 1)
        self.assertIn("没有新文件", json.loads(dup.stdout)["error"])

        lock_path = self.root / "AgentContext" / "Workflow" / "WorkflowLock.toml"
        lock_path.write_text(
            lock_path.read_text(encoding="utf-8").replace("a" * 64, "b" * 64),
            encoding="utf-8",
        )
        drift = self.run_stage("--append", "--reason", "drift", "--files", "src/two.py", "--json")
        self.assertEqual(drift.returncode, 1)
        self.assertIn("Profile", json.loads(drift.stdout)["error"])

    def test_rejects_traversal_sensitive_collision_and_v4_flat_layout(self) -> None:
        outside = self.root.parent / "outside.txt"
        outside.write_text("outside", encoding="utf-8")
        self._write("private/.env", "TOKEN=secret\n")
        self._write(".env.example", "TOKEN=\n")
        self._write("a/b.py", "1\n")
        self._write("a-b.py", "2\n")
        try:
            self.assertEqual(
                self.run_stage("--chat", "--files", "../outside.txt", "--json").returncode, 1
            )
            self.assertEqual(
                self.run_stage("--chat", "--files", str(outside), "--json").returncode, 1
            )
            self.assertEqual(
                self.run_stage("--chat", "--files", "private/.env", "--json").returncode, 1
            )
            self.assertEqual(
                self.run_stage("--chat", "--files", ".env.example", "--json").returncode, 0
            )
            self.assertEqual(
                self.run_stage("--chat", "--files", "a/b.py", "a-b.py", "--json").returncode, 1
            )
        finally:
            outside.unlink(missing_ok=True)

        # Simulate legacy v4 flat lock layout
        shutil.rmtree(self.context / "Workflow")
        self._write(
            "AgentContext/WorkflowProfile.toml",
            'schema_version = 1\nworkflow_version = "v4.0"\nname = "Old"\nlayers = ["core"]\n',
        )
        legacy = self.run_stage("--chat", "--json")
        self.assertEqual(legacy.returncode, 1)
        self.assertIn("reinstall", json.loads(legacy.stdout)["error"])

    def test_token_estimate_and_budget_warning(self) -> None:
        self._write("src/mixed.txt", "abcd中文")
        result, payload = self.run_stage_json("--chat", "--files", "src/mixed.txt", "--budget-limit", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        staged = {e["staged"]: e for e in payload["files"] if isinstance(e, dict)}
        self.assertEqual(staged["L3-src-mixed.txt"]["tokens"], 3)
        tokens = payload["tokens"]
        self.assertEqual(tokens["total"], tokens["l0"] + tokens["l1"] + tokens["l2"] + tokens["l3"])
        self.assertTrue(any("预算" in w for w in payload["warnings"]))

    @unittest.skipUnless(hasattr(os, "symlink"), "platform does not support symlinks")
    def test_rejects_symlink_escape(self) -> None:
        outside = self.root.parent / f"outside-{self.root.name}.txt"
        outside.write_text("outside", encoding="utf-8")
        link = self.root / "src" / "escape.txt"
        link.parent.mkdir(parents=True)
        try:
            try:
                link.symlink_to(outside)
            except OSError as exc:
                self.skipTest(f"symlink unavailable: {exc}")
            result = self.run_stage("--chat", "--files", "src/escape.txt", "--json")
            self.assertEqual(result.returncode, 1)
            self.assertFalse(json.loads(result.stdout)["ok"])
        finally:
            outside.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
