"""End-to-end v5.0 rehearsals: L1 (2-session MACHINE_GATE), L2 (AI_WATCHDOG), L0, and Unity2D."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent


def _run(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        command,
        cwd=cwd,
        text=True,
        encoding="utf-8",
        capture_output=True,
        env=environment,
        check=False,
    )


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _profile_identity(project: Path) -> tuple[str, str]:
    lock = tomllib.loads(
        (project / "AgentContext" / "Workflow" / "WorkflowLock.toml").read_text(encoding="utf-8")
    )
    return " + ".join(lock["layer_versions"]), lock["profile_hash"]


def _plan(
    task_id: str,
    base_commit: str,
    project: Path,
    *,
    write_scope: str = "MODIFY `src/app/**`",
    forbidden: str = "`pyproject.toml`",
    gate_cmd: str | None = None,
    task_level: str = "L1",
    verification_mode: str = "MACHINE_GATE",
) -> str:
    profile, profile_hash = _profile_identity(project)
    cmd = gate_cmd or f'{sys.executable} -c "print(\'gate-ok\')"'
    return (
        f"# PLAN — {task_id} (v01)\n\n"
        f"## 0. Metadata\n"
        f"- Task ID: {task_id} / Plan Version: v01 / Status: DRAFT\n"
        f"- Workflow Version: v5.0\n"
        f"- Project Profile: {profile}\n"
        f"- Profile Hash: {profile_hash}\n"
        f"- Task Level: {task_level} / Risk Level: R1\n"
        f"- Branch / Base Commit: main / {base_commit}\n"
        f"- Verification Mode: {verification_mode}\n"
        f"- Computer-Use Authorization: NONE\n"
        f"- Core Code Blueprint: CONTRACT_ONLY\n"
        f"- Execution Attempt Cap: A01-A03\n"
        f"- Created At: 2026-12-08 20:00 +08:00\n\n"
        f"## 1. Objective & Non-goals\n### Objective\n- 验证 v5.0 闭环。\n### Non-goals\n- 不扩范围。\n\n"
        f"## 2. Proposed Design\n- VERIFIED：按最小边界修改。\n\n"
        f"## 3. File Scope\n"
        f"### Write Boundaries\n- {write_scope}\n"
        f"### Forbidden\n- {forbidden}\n"
        f"### Protected Changes\n- 依赖与配置须升版\n\n"
        f"## 4. Execution Steps\n| # | Target | Action | Check |\n| --- | --- | --- | --- |\n| 1 | `target` | 修改 | exit 0 |\n\n"
        f"## 5. Acceptance & Gate Matrix\n"
        f"| AC | Class | Executor | Gate Command / Criterion | Expected |\n"
        f"| --- | --- | --- | --- | --- |\n"
        f"| AC-01 | WORKER_AUTOMATABLE | WORKER | `{cmd}` | exit 0 |\n\n"
        f"## 6. Risks & Rollback\n- 回滚：git checkout -- .\n"
    )


def _report(task_id: str, planned_write: str) -> str:
    return (
        f"# EXECUTION REPORT — {task_id} (A01)\n\n"
        f"Task ID: {task_id} / Plan Version: v01 / Attempt: A01\n"
        f"Workflow Version: v5.0\n"
        f"Conclusion: PASS\n\n"
        f"## 1. Preflight & Actual Changes\n"
        f"- Preflight: APPROVED v01 已核对\n"
        f"- Planned Writes:\n  - {planned_write}\n"
        f"- Actual Changes:\n  - Modified: `{planned_write}`\n"
        f"- Computer-Use Used: NO\n"
        f"- Computer-Use Authorization: NONE\n\n"
        f"## 2. Gate & AC Evidence\n"
        f"| AC | Command | Exit Code | Result | Key Output / Evidence |\n"
        f"| --- | --- | --- | --- | --- |\n"
        f"| AC-01 | `python` | 0 | PASS | gate-ok |\n\n"
        f"## 3. Deviations & Remaining Issues\n- none\n\n"
        f"## 4. Rollback\n- git checkout -- .\n"
    )


class TemplateIntegrationTests(unittest.TestCase):
    def test_python_template_l1_two_session_and_l2_and_l0_rehearsal(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "software-py"
            create = _run(
                [
                    sys.executable,
                    str(_ROOT / "scripts" / "workflow-cli.py"),
                    "create",
                    str(project),
                    "--layers",
                    "core,generic,python,python-starter",
                    "--name",
                    "Python Rehearsal",
                    "--yes",
                    "--json",
                ],
                _ROOT,
            )
            self.assertEqual(create.returncode, 0, create.stdout + create.stderr)
            self.assertEqual(_run(["git", "init", "-b", "main"], project).returncode, 0)
            _run(["git", "config", "user.name", "Temp CEO"], project)
            _run(["git", "config", "user.email", "temp-ceo@example.invalid"], project)
            self.assertEqual(_run(["git", "add", "-A"], project).returncode, 0)
            self.assertEqual(_run(["git", "commit", "-m", "test: baseline"], project).returncode, 0)
            base_commit = _run(["git", "rev-parse", "HEAD"], project).stdout.strip()

            # --- L1 Standard 2-session (Agent-First zero-copy, NO stage, NO AI Watchdog) ---
            nt1 = _run([sys.executable, "scripts/workflow-cli.py", "new-task", ".", "--title", "L1 feature", "--json"], project)
            self.assertEqual(nt1.returncode, 0, nt1.stdout + nt1.stderr)
            task1 = Path(json.loads(nt1.stdout)["task_dir"])

            _write(task1 / "Plan-v01.md", _plan("tsk-01", base_commit, project))
            self.assertEqual(
                _run([sys.executable, "scripts/workflow-cli.py", "validate", str(task1), "--for", "planner"], project).returncode,
                0,
            )
            self.assertEqual(
                _run([sys.executable, "scripts/workflow-cli.py", "approve", str(task1), "--yes"], project).returncode,
                0,
            )
            # Worker modifies inside boundary
            models = project / "src" / "app" / "domain" / "models.py"
            models.write_text(models.read_text(encoding="utf-8") + "\n# L1 change\n", encoding="utf-8")
            _write(task1 / "ExecutionReport-A01.md", _report("tsk-01", "MODIFY `src/app/domain/models.py`"))

            # Zero-token verify
            ver1 = _run([sys.executable, "scripts/workflow-cli.py", "verify", str(task1), "--json"], project)
            self.assertEqual(ver1.returncode, 0, ver1.stdout + ver1.stderr)
            self.assertEqual(json.loads(ver1.stdout)["verdict"], "PASS")

            # CEO accept directly (no AI Watchdog needed)
            acc1 = _run(
                [sys.executable, "scripts/workflow-cli.py", "accept", str(task1), "--decision", "ACCEPT", "--note", "L1 ok", "--yes"],
                project,
            )
            self.assertEqual(acc1.returncode, 0, acc1.stdout + acc1.stderr)
            self.assertFalse((task1 / "FeedDrop").exists())

            board = (project / "AgentContext" / "ProjectBoard.md").read_text(encoding="utf-8")
            self.assertIn("| tsk-01 | L1 | ARCHIVED |", board)
            metrics = (project / "AgentContext" / "Workflow" / "Metrics.md").read_text(encoding="utf-8")
            self.assertIn("| tsk-01 | L1 | v01 | YES | A01 | YES | 0 | MACHINE_GATE | ACCEPT |", metrics)

            # Commit L1 before L2
            _run(["git", "add", "-A"], project)
            _run(["git", "commit", "-m", "feat: l1"], project)
            base2 = _run(["git", "rev-parse", "HEAD"], project).stdout.strip()

            # --- L2 AI_WATCHDOG loop ---
            nt2 = _run([sys.executable, "scripts/workflow-cli.py", "new-task", ".", "--title", "L2 kernel", "--json"], project)
            task2 = Path(json.loads(nt2.stdout)["task_dir"])
            _write(
                task2 / "Plan-v01.md",
                _plan("tsk-02", base2, project, task_level="L2", verification_mode="AI_WATCHDOG"),
            )
            self.assertEqual(
                _run([sys.executable, "scripts/workflow-cli.py", "approve", str(task2), "--yes"], project).returncode,
                0,
            )
            _write(task2 / "ExecutionReport-A01.md", _report("tsk-02", "MODIFY `src/app/`"))
            self.assertEqual(
                _run([sys.executable, "scripts/workflow-cli.py", "verify", str(task2)], project).returncode,
                0,
            )
            # Blocked until Watchdog finishes Semantic Audit
            self.assertEqual(
                _run([sys.executable, "scripts/workflow-cli.py", "accept", str(task2), "--decision", "ACCEPT", "--yes"], project).returncode,
                1,
            )
            acc2_file = task2 / "Acceptance.md"
            acc2_file.write_text(
                acc2_file.read_text(encoding="utf-8").replace("- Status: PENDING_WATCHDOG", "- Status: PASS"),
                encoding="utf-8",
            )
            self.assertEqual(
                _run([sys.executable, "scripts/workflow-cli.py", "accept", str(task2), "--decision", "ACCEPT", "--yes"], project).returncode,
                0,
            )

            # --- Optional stage --chat export ---
            chat_exp = _run(
                [sys.executable, "scripts/workflow-cli.py", "stage", str(task2), "--chat", "--files", "src/app/domain/models.py", "--json"],
                project,
            )
            self.assertEqual(chat_exp.returncode, 0, chat_exp.stdout + chat_exp.stderr)
            self.assertTrue((task2 / "FeedDrop" / "L0-AGENTS.md").is_file())
            self.assertTrue((task2 / "FeedDrop" / "L3-src-app-domain-models.py").is_file())
            status = _run(["git", "status", "--short"], project)
            self.assertNotIn("FeedDrop", status.stdout)

    def test_unity_template_v50_handover_structure(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "unity2d"
            (project / "Assets").mkdir(parents=True)
            (project / "ProjectSettings").mkdir()
            (project / "Packages").mkdir()
            (project / "ProjectSettings" / "ProjectVersion.txt").write_text(
                "m_EditorVersion: 2022.3.60f1\n", encoding="utf-8"
            )
            (project / "Packages" / "manifest.json").write_text(
                '{\n  "dependencies": {}\n}\n', encoding="utf-8"
            )
            create = _run(
                [
                    sys.executable,
                    str(_ROOT / "scripts" / "workflow-cli.py"),
                    "create",
                    str(project),
                    "--layers",
                    "core,generic,unity2d,unity2d-starter",
                    "--name",
                    "Unity Rehearsal",
                    "--yes",
                    "--accept-protected",
                    "--json",
                ],
                _ROOT,
            )
            self.assertEqual(create.returncode, 0, create.stdout + create.stderr)
            self.assertEqual(_run(["git", "init", "-b", "main"], project).returncode, 0)
            _run(["git", "config", "user.name", "Temp CEO"], project)
            _run(["git", "config", "user.email", "temp-ceo@example.invalid"], project)
            self.assertEqual(_run(["git", "add", "-A"], project).returncode, 0)
            self.assertEqual(_run(["git", "commit", "-m", "test: unity baseline"], project).returncode, 0)
            base_commit = _run(["git", "rev-parse", "HEAD"], project).stdout.strip()

            nt = _run([sys.executable, "scripts/workflow-cli.py", "new-task", ".", "--title", "Clock tweak", "--json"], project)
            task = Path(json.loads(nt.stdout)["task_dir"])
            _write(
                task / "Plan-v01.md",
                _plan(
                    "tsk-01",
                    base_commit,
                    project,
                    write_scope="MODIFY `Assets/Scripts/**`",
                    forbidden="`Packages/manifest.json`",
                ),
            )
            self.assertEqual(
                _run([sys.executable, "scripts/workflow-cli.py", "approve", str(task), "--yes"], project).returncode,
                0,
            )
            _write(task / "ExecutionReport-A01.md", _report("tsk-01", "MODIFY `Assets/Scripts/Core/GameClock.cs`"))
            self.assertEqual(
                _run([sys.executable, "scripts/workflow-cli.py", "verify", str(task)], project).returncode,
                0,
            )
            self.assertEqual(
                _run([sys.executable, "scripts/workflow-cli.py", "accept", str(task), "--decision", "ACCEPT", "--yes"], project).returncode,
                0,
            )


if __name__ == "__main__":
    unittest.main()
