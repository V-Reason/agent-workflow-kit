"""Regression tests for v5.0 validate_handover.py."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_SCRIPTS = _ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from workflow_kit import validate_handover as vh  # noqa: E402

_PROFILE_LABEL = "core@5.0.0 + generic@5.0.0"
_PROFILE_HASH = "sha256:" + ("a" * 64)
_BASE_COMMIT = "1234567890abcdef"


def _write_profile_lock(root: Path) -> None:
    wf = root / "AgentContext" / "Workflow"
    wf.mkdir(parents=True, exist_ok=True)
    (wf / "WorkflowProfile.toml").write_text(
        'schema_version = 1\nworkflow_version = "v5.0"\nname = "Demo"\nlayers = ["core", "generic"]\n',
        encoding="utf-8",
    )
    (wf / "WorkflowLock.toml").write_text(
        'schema_version = 1\nkit_version = "5.0.0"\nworkflow_version = "v5.0"\n'
        f'project_name = "Demo"\nprofile_hash = "{_PROFILE_HASH}"\n'
        'layers = ["core", "generic"]\nlayer_versions = ["core@5.0.0", "generic@5.0.0"]\n',
        encoding="utf-8",
    )


def _brief(task_id: str = "tsk-01", base_commit: str = _BASE_COMMIT, extra_lines: int = 0) -> str:
    pad = "\n" + "\n".join(f"- note {i}" for i in range(extra_lines)) if extra_lines else ""
    return (
        f"# TASK BRIEF — {task_id}\n\n"
        f"Task ID: {task_id}\n"
        f"Workflow Version: v5.0\n"
        f"Project Profile: {_PROFILE_LABEL}\n"
        f"Profile Hash: {_PROFILE_HASH}\n"
        f"Base Commit: {base_commit}\n"
        f"Task Level: L1 / Risk Level: R1\n"
        f"Created At: 2026-12-08T10:00:00+08:00\n\n"
        f"## 1. Objective & Background\n- 目标：完成功能。\n\n"
        f"## 2. Current State & Problem\n- 现状：待实现。\n\n"
        f"## 3. Non-goals\n- 不重构旧模块。\n\n"
        f"## 4. Constraints & References\n- 约束：保持兼容。{pad}\n"
    )


def _plan(
    task_id: str = "tsk-01",
    *,
    version: str = "01",
    status: str = "DRAFT",
    base_commit: str = _BASE_COMMIT,
    verification_mode: str = "MACHINE_GATE",
    blueprint_mode: str = "CONTRACT_ONLY",
    computer_use: str = "NONE",
    write_boundaries: list[str] | None = None,
    forbidden: list[str] | None = None,
) -> str:
    writes = write_boundaries or ["MODIFY `src/app/**`", "CREATE `tests/**`"]
    forb = forbidden or ["`pyproject.toml`"]
    write_block = "\n".join(f"- {w}" for w in writes)
    forb_block = "\n".join(f"- {f}" for f in forb)
    return (
        f"# PLAN — {task_id} (v{version})\n\n"
        f"## 0. Metadata\n"
        f"- Task ID: {task_id} / Plan Version: v{version} / Status: {status}\n"
        f"- Workflow Version: v5.0\n"
        f"- Project Profile: {_PROFILE_LABEL}\n"
        f"- Profile Hash: {_PROFILE_HASH}\n"
        f"- Task Level: L1 / Risk Level: R1\n"
        f"- Branch / Base Commit: main / {base_commit}\n"
        f"- Verification Mode: {verification_mode}\n"
        f"- Computer-Use Authorization: {computer_use}\n"
        f"- Core Code Blueprint: {blueprint_mode}\n"
        f"- Execution Attempt Cap: A01-A03\n"
        f"- Created At: 2026-12-08 10:00 +08:00\n\n"
        f"## 1. Objective & Non-goals\n### Objective\n- 实现功能。\n### Non-goals\n- 不改依赖。\n\n"
        f"## 2. Proposed Design\n- VERIFIED：方案明确。\n\n"
        f"## 3. File Scope\n"
        f"### Write Boundaries\n{write_block}\n"
        f"### Forbidden\n{forb_block}\n"
        f"### Protected Changes\n- 禁止未授权依赖变更\n\n"
        f"## 4. Execution Steps\n| # | Target | Action | Check |\n| --- | --- | --- | --- |\n| 1 | `src/app/x.py` | 修改 | exit 0 |\n\n"
        f"## 5. Acceptance & Gate Matrix\n"
        f"| AC | Class | Executor | Gate Command / Criterion | Expected |\n"
        f"| --- | --- | --- | --- | --- |\n"
        f"| AC-01 | WORKER_AUTOMATABLE | WORKER | `python -m unittest` | exit 0 |\n\n"
        f"## 6. Risks & Rollback\n- 回滚：git checkout -- src/app/\n"
    )


def _approval(
    task_id: str = "tsk-01",
    *,
    plan_ver: str = "01",
    base_commit: str = _BASE_COMMIT,
    verification_mode: str = "MACHINE_GATE",
    writes: list[str] | None = None,
    forbidden: list[str] | None = None,
) -> str:
    w_lines = "\n".join(f"- {w}" for w in (writes or ["MODIFY src/app/**", "CREATE tests/**"]))
    f_lines = "\n".join(f"- {f}" for f in (forbidden or ["pyproject.toml"]))
    return (
        f"# APPROVAL RECORD — {task_id}\n\n"
        f"Task ID / Approved Plan: {task_id} / v{plan_ver}\n"
        f"Workflow Version: v5.0\n"
        f"Decision: APPROVED\n"
        f"Verification Mode: {verification_mode}\n"
        f"Approved Write Boundaries:\n{w_lines}\n"
        f"Explicitly Forbidden:\n{f_lines}\n"
        f"Computer-Use Authorization: NONE\n"
        f"Conditions: 无\n"
        f"Branch / Base Commit: main / {base_commit}\n"
        f"Approver: CEO\n"
        f"Approval Time: 2026-12-08 10:10 (UTC+8)\n"
    )


def _exec_report(
    task_id: str = "tsk-01",
    *,
    plan_ver: str = "v01",
    planned_writes: list[str] | None = None,
) -> str:
    pw = "\n".join(f"  - {p}" for p in (planned_writes or ["MODIFY `src/app/`", "CREATE `tests/**/*.py`"]))
    return (
        f"# EXECUTION REPORT — {task_id} (A01)\n\n"
        f"Task ID: {task_id} / Plan Version: {plan_ver} / Attempt: A01\n"
        f"Workflow Version: v5.0\n"
        f"Conclusion: PASS\n\n"
        f"## 1. Preflight & Actual Changes\n"
        f"- Preflight: APPROVED {plan_ver} 已核对\n"
        f"- Planned Writes:\n{pw}\n"
        f"- Actual Changes:\n  - Modified: `src/app/a.py`\n"
        f"- Computer-Use Used: NO\n"
        f"- Computer-Use Authorization: NONE\n\n"
        f"## 2. Gate & AC Evidence\n"
        f"| AC | Command | Exit Code | Result | Key Output / Evidence |\n"
        f"| --- | --- | --- | --- | --- |\n"
        f"| AC-01 | `python -m unittest` | 0 | PASS | ok |\n\n"
        f"## 3. Deviations & Remaining Issues\n- none\n\n"
        f"## 4. Rollback\n- git checkout -- src/app/\n"
    )


def _acceptance(
    task_id: str = "tsk-01",
    *,
    decision: str = "ACCEPT",
    verification_mode: str = "MACHINE_GATE",
    semantic_status: str = "NOT REQUIRED (MACHINE_GATE)",
    unplanned_rows: list[str] | None = None,
) -> str:
    ur = "\n".join(unplanned_rows or ["| none | NOT APPLICABLE | 无边界内未计划改动 |"])
    return (
        f"# ACCEPTANCE — {task_id}\n\n"
        f"Task ID: {task_id} / Plan Version: v01 / Workflow Version: v5.0\n"
        f"Verification Mode: {verification_mode}\n"
        f"Verified At: 2026-12-08T10:30:00+08:00\n"
        f"Base Commit: {_BASE_COMMIT}\n\n"
        f"## Machine Gate Results\n\n"
        f"| AC | Class | Executor | Command | Exit Code | Result | Output Summary |\n"
        f"| --- | --- | --- | --- | --- | --- | --- |\n"
        f"| AC-01 | WORKER_AUTOMATABLE | WORKER | `python -m unittest` | 0 | PASS | ok |\n\n"
        f"## Diff & Boundary Audit\n\n"
        f"- Base Commit: {_BASE_COMMIT}\n"
        f"- Changed Business Files: 1\n"
        f"- Boundary Violations: 0\n"
        f"- Forbidden Hits: 0\n\n"
        f"### Unplanned Change Review\n\n"
        f"| Path | Decision | Reason |\n"
        f"| --- | --- | --- |\n"
        f"{ur}\n\n"
        f"Machine Gate Verdict: PASS\n\n"
        f"## Semantic Audit (L2 Watchdog)\n\n"
        f"- Status: {semantic_status}\n"
        f"- Auditor: N/A\n\n"
        f"## CEO Final Sign-off\n\n"
        f"- Decision: {decision}\n"
        f"- Signed At: 2026-12-08 10:35 (UTC+8)\n"
        f"- Signer: CEO\n"
        f"- Note: 通过\n"
    )


class ValidateHandoverV5Tests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _write_profile_lock(self.root)
        self.task_dir = self.root / "AgentContext" / "Tasks" / "tsk-01"
        self.task_dir.mkdir(parents=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_zero_copy_planner_worker_watchdog_archive_pass_without_feeddrop(self) -> None:
        (self.task_dir / "TaskBrief.md").write_text(_brief(), encoding="utf-8")
        (self.task_dir / "Plan-v01.md").write_text(_plan(status="DRAFT"), encoding="utf-8")
        r_plan = vh.validate(self.task_dir, "planner")
        self.assertTrue(r_plan.ok, r_plan.render())
        self.assertFalse((self.task_dir / "FeedDrop").exists())

        (self.task_dir / "Plan-v01.md").write_text(_plan(status="APPROVED"), encoding="utf-8")
        (self.task_dir / "ApprovalRecord.md").write_text(_approval(), encoding="utf-8")
        r_work = vh.validate(self.task_dir, "worker")
        self.assertTrue(r_work.ok, r_work.render())

        (self.task_dir / "ExecutionReport-A01.md").write_text(_exec_report(), encoding="utf-8")
        r_wd = vh.validate(self.task_dir, "watchdog")
        self.assertTrue(r_wd.ok, r_wd.render())

        (self.task_dir / "Acceptance.md").write_text(_acceptance(), encoding="utf-8")
        r_arch = vh.validate(self.task_dir, "archive")
        self.assertTrue(r_arch.ok, r_arch.render())

    def test_task_brief_over_40_lines_warns_non_blocking(self) -> None:
        (self.task_dir / "TaskBrief.md").write_text(_brief(extra_lines=35), encoding="utf-8")
        (self.task_dir / "Plan-v01.md").write_text(_plan(), encoding="utf-8")
        report = vh.validate(self.task_dir, "planner")
        self.assertTrue(report.ok, report.render())
        check = next(c for c in report.checks if c.item == "1. TaskBrief.md")
        self.assertEqual(check.status, "WARN")
        self.assertIn("40", check.detail)

    def test_optional_chat_manifest_tamper_is_caught(self) -> None:
        (self.task_dir / "TaskBrief.md").write_text(_brief(), encoding="utf-8")
        (self.task_dir / "Plan-v01.md").write_text(_plan(), encoding="utf-8")
        feed = self.task_dir / "FeedDrop"
        feed.mkdir()
        for name in ("L0-AGENTS.md", "L1-Architecture.md", "L1-BuildAndTest.md", "L2-ModuleMap.md"):
            (feed / name).write_text("content\n", encoding="utf-8")
        good_sha = hashlib.sha256(b"content\n").hexdigest()
        bad_sha = "0" * 64
        (self.task_dir / "00-ContextManifest.md").write_text(
            f"# 00-ContextManifest — tsk-01\n\n"
            f"- Workflow Version: v5.0\n"
            f"- Project Profile: {_PROFILE_LABEL}\n"
            f"- Profile Hash: {_PROFILE_HASH}\n"
            f"- Task ID: tsk-01\n"
            f"- Base Commit: {_BASE_COMMIT}\n"
            f"- Need Files Rounds: 0\n\n"
            f"| 暂存名 | 层级 | 原路径 | 估算 Token | SHA-256 |\n"
            f"| --- | --- | --- | ---: | --- |\n"
            f"| `L0-AGENTS.md` | L0 | `AGENTS.md` | 1 | {bad_sha} |\n"
            f"| `L1-Architecture.md` | L1 | `AgentContext/Knowledge/Architecture.md` | 1 | {good_sha} |\n"
            f"| `L1-BuildAndTest.md` | L1 | `AgentContext/Knowledge/BuildAndTest.md` | 1 | {good_sha} |\n"
            f"| `L2-ModuleMap.md` | L2 | `AgentContext/Knowledge/ModuleMap.md` | 1 | {good_sha} |\n\n"
            f"## NeedFiles Round Index\n",
            encoding="utf-8",
        )
        report = vh.validate(self.task_dir, "planner")
        self.assertFalse(report.ok)
        self.assertTrue(any("SHA-256" in f.detail for f in report.fails))

    def test_planned_writes_glob_directory_and_brace_matching_in_git_diff(self) -> None:
        subprocess.run(["git", "init", "-b", "main"], cwd=self.root, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "CEO"], cwd=self.root, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "ceo@example.invalid"], cwd=self.root, check=True, capture_output=True)
        (self.root / "src" / "app").mkdir(parents=True)
        (self.root / "src" / "app" / "one.py").write_text("a = 1\n", encoding="utf-8")
        (self.root / "src" / "app" / "two.py").write_text("b = 2\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=self.root, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "base"], cwd=self.root, check=True, capture_output=True)
        base = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=self.root, text=True, capture_output=True, check=True
        ).stdout.strip()

        (self.task_dir / "TaskBrief.md").write_text(_brief(base_commit=base), encoding="utf-8")
        (self.task_dir / "Plan-v01.md").write_text(_plan(status="APPROVED", base_commit=base), encoding="utf-8")
        (self.task_dir / "ApprovalRecord.md").write_text(_approval(base_commit=base), encoding="utf-8")

        # Modify both files & create a nested test file
        (self.root / "src" / "app" / "one.py").write_text("a = 10\n", encoding="utf-8")
        (self.root / "src" / "app" / "two.py").write_text("b = 20\n", encoding="utf-8")
        (self.root / "tests" / "unit").mkdir(parents=True)
        (self.root / "tests" / "unit" / "test_x.py").write_text("assert True\n", encoding="utf-8")

        # Worker uses brace + glob patterns in Planned Writes -> zero unplanned warnings!
        (self.task_dir / "ExecutionReport-A01.md").write_text(
            _exec_report(planned_writes=["MODIFY `src/app/{one,two}.py`", "CREATE `tests/**/*.py`"]),
            encoding="utf-8",
        )
        r_wd = vh.validate(self.task_dir, "watchdog")
        self.assertTrue(r_wd.ok, r_wd.render())
        diff_check = next(c for c in r_wd.checks if c.item == "8. Git Diff Scope")
        self.assertEqual(diff_check.status, "PASS", diff_check.detail)

        # Workflow artifacts (ProjectBoard.md & Workflow/Metrics.md) do not trigger scope violation!
        (self.root / "AgentContext" / "ProjectBoard.md").write_text("# Board updated\n", encoding="utf-8")
        (self.root / "AgentContext" / "Workflow" / "Metrics.md").write_text("# Metrics updated\n", encoding="utf-8")
        r_wd2 = vh.validate(self.task_dir, "watchdog")
        self.assertEqual(next(c for c in r_wd2.checks if c.item == "8. Git Diff Scope").status, "PASS")

    def test_cli_list_and_legacy_mode_hint(self) -> None:
        listed = subprocess.run(
            [sys.executable, str(_ROOT / "scripts" / "workflow-cli.py"), "validate", "--for", "planner", "--list"],
            cwd=_ROOT,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertIn("v5.0", listed.stdout)
        self.assertNotIn("00-ContextManifest.md（Workflow Version: v4.0）", listed.stdout)

        bad_mode = subprocess.run(
            [sys.executable, str(_ROOT / "scripts" / "workflow-cli.py"), "validate", "--for", "exec" + "utor"],
            cwd=_ROOT,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        self.assertNotEqual(bad_mode.returncode, 0)
        self.assertIn("--role worker", bad_mode.stderr)
        self.assertIn("task validate", bad_mode.stderr)

    def test_governance_advisory_and_planned_writes_inherit_shorthand(self) -> None:
        import shutil

        if shutil.which("git") is None:
            self.skipTest("git not available")
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=self.root, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=self.root, check=True)
        (self.root / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")
        (self.root / "src" / "app").mkdir(parents=True)
        (self.root / "src" / "app" / "one.py").write_text("a = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=self.root, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=self.root, check=True)
        base = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.root, text=True).strip()

        plan_with_manifest = _plan(
            status="DRAFT",
            base_commit=base,
            write_boundaries=["MODIFY `pyproject.toml`", "MODIFY `src/app/**`"],
            forbidden=["`AGENTS.md`"],
        )
        (self.task_dir / "TaskBrief.md").write_text(_brief(base_commit=base), encoding="utf-8")
        (self.task_dir / "Plan-v01.md").write_text(plan_with_manifest, encoding="utf-8")
        r_plan = vh.validate(self.task_dir, "planner")
        self.assertTrue(r_plan.ok, r_plan.render())
        advisory = next(c for c in r_plan.checks if c.item == "4n. Governance Advisory")
        self.assertEqual(advisory.status, "WARN", advisory.detail)
        self.assertIn("pyproject.toml", advisory.detail)

        # Worker uses `- 同批准边界` shorthand in Planned Writes -> zero unplanned warnings
        (self.task_dir / "Plan-v01.md").write_text(
            plan_with_manifest.replace("Status: DRAFT", "Status: APPROVED"), encoding="utf-8"
        )
        (self.task_dir / "ApprovalRecord.md").write_text(
            _approval(
                base_commit=base,
                writes=["MODIFY pyproject.toml", "MODIFY src/app/**"],
                forbidden=["AGENTS.md"],
            ),
            encoding="utf-8",
        )
        (self.root / "src" / "app" / "one.py").write_text("a = 2\n", encoding="utf-8")
        (self.task_dir / "ExecutionReport-A01.md").write_text(
            _exec_report(planned_writes=["同批准边界"]),
            encoding="utf-8",
        )
        r_wd = vh.validate(self.task_dir, "watchdog")
        self.assertTrue(r_wd.ok, r_wd.render())
        diff_check = next(c for c in r_wd.checks if c.item == "8. Git Diff Scope")
        self.assertEqual(diff_check.status, "PASS", diff_check.detail)


if __name__ == "__main__":
    unittest.main()
