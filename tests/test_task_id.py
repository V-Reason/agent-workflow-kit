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
            self.assertIn("core@5.1.0 + generic@5.1.0", brief1)
            self.assertIn("Branch:", brief1)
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

    def test_new_task_l2_and_level_flags_and_delete_task_safety(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "demo"
            created = _run_cli("create", str(project), "--layers", "core,generic", "--yes", "--json")
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)

            # 1. Create L2 task via --l2
            t_l2 = _run_cli("new-task", str(project), "--l2", "--title", "L2 kernel refactor", "--json")
            self.assertEqual(t_l2.returncode, 0, t_l2.stdout + t_l2.stderr)
            p_l2 = json.loads(t_l2.stdout)
            self.assertEqual(p_l2["task_id"], "tsk-01")
            self.assertEqual(p_l2["level"], "L2")
            self.assertEqual(p_l2["risk"], "R2")
            self.assertTrue(p_l2["l2"])
            self.assertFalse(p_l2["l0"])
            brief_l2 = (project / "AgentContext" / "Tasks" / "tsk-01" / "TaskBrief.md").read_text(encoding="utf-8")
            self.assertIn("Task Level: L2 / Risk Level: R2", brief_l2)

            # 2. Create L3 task via --level L3 --risk R2
            t_l3 = _run_cli(
                "new-task", str(project), "--level", "l3", "--risk", "r2", "--title", "L3 release", "--json"
            )
            self.assertEqual(t_l3.returncode, 0, t_l3.stdout + t_l3.stderr)
            p_l3 = json.loads(t_l3.stdout)
            self.assertEqual(p_l3["task_id"], "tsk-02")
            self.assertEqual(p_l3["level"], "L3")
            self.assertEqual(p_l3["risk"], "R2")

            # Conflicting --l0 and --level L2 must fail
            conflict = _run_cli("new-task", str(project), "--l0", "--level", "L2", "--json")
            self.assertNotEqual(conflict.returncode, 0)
            self.assertIn("冲突", json.loads(conflict.stdout)["error"])

            board_path = project / "AgentContext" / "ProjectBoard.md"
            board_before = board_path.read_text(encoding="utf-8")
            self.assertIn("| tsk-01 | L2 | PLANNING |", board_before)
            self.assertIn("| tsk-02 | L3 | PLANNING |", board_before)

            # Seed Attention Queue & Metrics rows for tsk-01 to verify full cleanup
            from workflow_kit.ledger import append_metrics_row, upsert_board_attention

            upsert_board_attention(
                project, item="待审批", task_id="tsk-01", status="PLANNING", prompt="审阅 v01"
            )
            append_metrics_row(
                project,
                task_id="tsk-01",
                level="L2",
                plan_version="v01",
                first_pass_approve="YES",
                attempt="A01",
                first_pass_worker="YES",
                violations=0,
                verification_mode="AI_WATCHDOG",
                decision="ACCEPT",
            )
            append_metrics_row(
                project,
                task_id="tsk-02",
                level="L3",
                plan_version="v01",
                first_pass_approve="YES",
                attempt="A01",
                first_pass_worker="YES",
                violations=0,
                verification_mode="AI_WATCHDOG",
                decision="ACCEPT",
            )

            # Reject deleting Templates/ or non-TTY delete without --yes
            bad_tpl = _run_cli(
                "delete-task", str(project / "AgentContext" / "Tasks" / "Templates"), "--yes", "--json"
            )
            self.assertNotEqual(bad_tpl.returncode, 0)
            self.assertTrue((project / "AgentContext" / "Tasks" / "Templates").is_dir())

            no_yes = _run_cli("delete-task", str(project / "AgentContext" / "Tasks" / "tsk-01"), "--json")
            self.assertEqual(no_yes.returncode, 2)
            self.assertTrue((project / "AgentContext" / "Tasks" / "tsk-01").is_dir())

            # Dry-run previews without deleting
            dry = _run_cli("delete-task", "tsk-01", "--project", str(project), "--dry-run", "--json")
            self.assertEqual(dry.returncode, 0, dry.stdout + dry.stderr)
            dry_payload = json.loads(dry.stdout)
            self.assertTrue(dry_payload["dry_run"])
            self.assertEqual(dry_payload["task_id"], "tsk-01")
            self.assertTrue((project / "AgentContext" / "Tasks" / "tsk-01").is_dir())

            # Delete tsk-01 completely (directory + ProjectBoard Ticket/Attention + Metrics row)
            deleted = _run_cli("delete-task", "tsk-01", "--project", str(project), "--yes", "--json")
            self.assertEqual(deleted.returncode, 0, deleted.stdout + deleted.stderr)
            del_payload = json.loads(deleted.stdout)
            self.assertTrue(del_payload["ok"])
            self.assertTrue(del_payload["board_ticket_removed"])
            self.assertTrue(del_payload["board_attention_removed"])
            self.assertTrue(del_payload["metrics_removed"])
            self.assertFalse((project / "AgentContext" / "Tasks" / "tsk-01").exists())

            board_after = board_path.read_text(encoding="utf-8")
            self.assertNotIn("tsk-01", board_after)
            self.assertIn("| tsk-02 | L3 | PLANNING |", board_after)

            metrics_path = project / "AgentContext" / "Workflow" / "Metrics.md"
            metrics_after = metrics_path.read_text(encoding="utf-8")
            self.assertNotIn("| tsk-01 |", metrics_after)
            self.assertIn("| tsk-02 |", metrics_after)

            # Delete tsk-02 with --keep-metrics via rm-task alias
            deleted2 = _run_cli(
                "rm-task",
                str(project / "AgentContext" / "Tasks" / "tsk-02"),
                "--keep-metrics",
                "--yes",
                "--json",
            )
            self.assertEqual(deleted2.returncode, 0, deleted2.stdout + deleted2.stderr)
            self.assertFalse((project / "AgentContext" / "Tasks" / "tsk-02").exists())
            self.assertIn("| tsk-02 |", metrics_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
