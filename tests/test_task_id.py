"""Tests for Task ID rules, legacy GD compatibility warnings, and v5.0 new-task command."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_CLI = _ROOT / "scripts" / "workflow-cli.py"
_SCRIPTS = _ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from workflow_kit.task_id import (  # noqa: E402
    classify_task_id,
    is_valid_task_id,
    next_task_id,
    task_id_in_text,
)


def _run_cli(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(_CLI), *args],
        cwd=cwd or _ROOT,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )


class TaskIdUnitTests(unittest.TestCase):
    def test_classify_task_id_variants(self) -> None:
        self.assertEqual(classify_task_id("tsk-01"), "current")
        self.assertEqual(classify_task_id("tsk-99"), "current")
        self.assertEqual(classify_task_id("tsk-100"), "current")
        self.assertEqual(classify_task_id("GD-2026-0001"), "legacy")

        for invalid in ("TSK-01", "tsk-1", "tsk_01", "tsk-01-extra", "gd-2026-0001", "Templates"):
            self.assertIsNone(classify_task_id(invalid), invalid)
            self.assertFalse(is_valid_task_id(invalid), invalid)

    def test_next_task_id_ignores_legacy_and_handles_gaps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tasks_dir = Path(tmp) / "Tasks"
            tasks_dir.mkdir()
            self.assertEqual(next_task_id(tasks_dir), "tsk-01")

            (tasks_dir / "Templates").mkdir()
            (tasks_dir / "GD-2026-0099").mkdir()
            self.assertEqual(next_task_id(tasks_dir), "tsk-01")

            (tasks_dir / "tsk-01").mkdir()
            (tasks_dir / "tsk-04").mkdir()
            self.assertEqual(next_task_id(tasks_dir), "tsk-05")

            (tasks_dir / "tsk-99").mkdir()
            self.assertEqual(next_task_id(tasks_dir), "tsk-100")

    def test_task_id_in_text_respects_boundaries(self) -> None:
        self.assertTrue(task_id_in_text("tsk-01", "Task ID: tsk-01 / Plan Version: v01"))
        self.assertFalse(task_id_in_text("tsk-01", "Task ID: tsk-012 / Plan Version: v01"))
        self.assertFalse(task_id_in_text("tsk-01", "Task ID: tsk-01-foo"))


class NewTaskAndLegacyCompatibilityTests(unittest.TestCase):
    def test_new_task_standard_l0_auto_board_and_legacy_warn(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "demo"
            created = _run_cli("create", str(project), "--layers", "core,generic", "--yes", "--json")
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)

            first = _run_cli("new-task", str(project), "--title", "Add core kernel", "--json")
            self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
            payload1 = json.loads(first.stdout)
            self.assertEqual(payload1["task_id"], "tsk-01")
            self.assertTrue(payload1["base_commit"])
            brief1 = (project / "AgentContext" / "Tasks" / "tsk-01" / "TaskBrief.md").read_text(
                encoding="utf-8"
            )
            self.assertIn("Task ID: tsk-01", brief1)
            self.assertIn("Workflow Version: v5.0", brief1)
            self.assertIn("core@5.0.0 + generic@5.0.0", brief1)
            self.assertIn("Base Commit:", brief1)
            self.assertIn("Created At:", brief1)
            self.assertIn("Add core kernel", brief1)
            self.assertLessEqual(len(brief1.splitlines()), 40)

            second = _run_cli("new-task", str(project), "--l0", "--title", "Fix typo", "--json")
            self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
            payload2 = json.loads(second.stdout)
            self.assertEqual(payload2["task_id"], "tsk-02")
            brief2 = (project / "AgentContext" / "Tasks" / "tsk-02" / "TaskBrief.md").read_text(
                encoding="utf-8"
            )
            self.assertIn("Task ID: tsk-02 / Task Level: L0 / Workflow Version: v5.0", brief2)

            board = (project / "AgentContext" / "ProjectBoard.md").read_text(encoding="utf-8")
            self.assertIn("| tsk-01 | L1 | PLANNING |", board)
            self.assertIn("| tsk-02 | L0 | EXECUTING |", board)

            # Legacy GD-YYYY-NNNN directory stays compatible with stage --chat & validate, emitting WARN.
            legacy_dir = project / "AgentContext" / "Tasks" / "GD-2026-0001"
            legacy_dir.mkdir(parents=True)
            stage_res = _run_cli("stage", str(legacy_dir), "--chat", "--json")
            self.assertEqual(stage_res.returncode, 0, stage_res.stdout + stage_res.stderr)
            stage_payload = json.loads(stage_res.stdout)
            self.assertTrue(any("旧格式" in w for w in stage_payload["warnings"]))

            val_res = _run_cli("validate", str(legacy_dir), "--for", "planner", "--json")
            val_payload = json.loads(val_res.stdout)
            naming = next(c for c in val_payload["checks"] if c["item"] == "任务目录命名")
            self.assertEqual(naming["status"], "WARN")
            self.assertIn("旧格式", naming["detail"])


if __name__ == "__main__":
    unittest.main()
