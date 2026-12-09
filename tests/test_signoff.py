"""Tests for v5.0 approve/accept signoff, watchdog override, auto-ledger, and Core Code Blueprint."""

from __future__ import annotations

import hashlib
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

from workflow_kit import validate_handover as vh  # noqa: E402


def _run_cli(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(_CLI), *args],
        cwd=cwd or _ROOT,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=cwd,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=True,
    )
    return proc.stdout.strip()


def _plan_text(
    task_id: str,
    *,
    profile: str,
    profile_hash: str,
    base_commit: str,
    version: str = "01",
    status: str = "DRAFT",
    task_level: str = "L1",
    verification_mode: str = "MACHINE_GATE",
    blueprint: str = "CONTRACT_ONLY",
    include_blueprint_section: bool = False,
    blueprint_target: str = "src/core/kernel.py",
    blueprint_extra_lines: int = 0,
    include_ceo_ac: bool = True,
    include_gui_ac: bool = False,
) -> str:
    rows = [
        f"| AC-01 | WORKER_AUTOMATABLE | WORKER | `{sys.executable} -c \"print('ok')\"` | exit 0 |",
    ]
    if include_ceo_ac:
        rows.append("| AC-02 | CEO_MANUAL_ACCEPTANCE | CEO | MANUAL: 人工确认输出 | 符合预期 |")
    if include_gui_ac:
        rows.append("| AC-03 | UNITY_GUI_REQUIRED | CEO | MANUAL: 场景检查 | 正常 |")

    bp_section = ""
    if include_blueprint_section:
        pad = "\n".join(f"# line {i}" for i in range(blueprint_extra_lines))
        pad_block = f"\n{pad}" if pad else ""
        bp_section = (
            "\n### Core Code Blueprint\n"
            "| Unit | Target Path | Locked Elements |\n"
            "| --- | --- | --- |\n"
            f"| BP-01 | `{blueprint_target}` | 核心数学内核函数 |\n\n"
            f"#### BP-01 `{blueprint_target}`\n"
            "```python\n"
            "def kernel(x: float) -> float:\n"
            f"    return x * 2.0{pad_block}\n"
            "```\n"
        )

    return (
        f"# PLAN — {task_id} (v{version})\n\n"
        f"## 0. Metadata\n"
        f"- Task ID: {task_id} / Plan Version: v{version} / Status: {status}\n"
        f"- Workflow Version: v5.0\n"
        f"- Project Profile: {profile}\n"
        f"- Profile Hash: {profile_hash}\n"
        f"- Task Level: {task_level} / Risk Level: R1\n"
        f"- Branch / Base Commit: main / {base_commit}\n"
        f"- Verification Mode: {verification_mode}\n"
        f"- Computer-Use Authorization: NONE\n"
        f"- Core Code Blueprint: {blueprint}\n"
        f"- Execution Attempt Cap: A01-A03\n"
        f"- Created At: 2026-12-08 15:00 +08:00\n\n"
        f"## 1. Objective & Non-goals\n"
        f"### Objective\n- 实现核心计算模块。\n"
        f"### Non-goals\n- 不重构旧 CLI。\n\n"
        f"## 2. Proposed Design\n- VERIFIED：已有目录；接口契约独立封装。\n{bp_section}\n"
        f"## 3. File Scope\n"
        f"### Write Boundaries\n"
        f"- CREATE `src/core/**`\n"
        f"- MODIFY `src/app/**`\n"
        f"### Forbidden\n"
        f"- `pyproject.toml`\n"
        f"### Protected Changes\n"
        f"- 禁止未授权修改依赖与公共接口\n\n"
        f"## 4. Execution Steps\n"
        f"| # | Target | Action | Check |\n| --- | --- | --- | --- |\n"
        f"| 1 | `src/core/kernel.py` | 落盘并测试 | exit 0 |\n\n"
        f"## 5. Acceptance & Gate Matrix\n"
        f"| AC | Class | Executor | Gate Command / Criterion | Expected |\n"
        f"| --- | --- | --- | --- | --- |\n"
        + "\n".join(rows)
        + "\n\n## 6. Risks & Rollback\n- 回滚：基于 Base Commit 撤销。\n"
    )


def _exec_report_text(
    task_id: str,
    *,
    plan_ver: str = "v01",
    include_blueprint: bool = False,
    fidelity: str = "VERBATIM",
    include_ceo_ac: bool = True,
    include_gui_ac: bool = False,
) -> str:
    rows = ["| AC-01 | `python -c \"print('ok')\"` | 0 | PASS | ok |"]
    if include_ceo_ac:
        rows.append("| AC-02 | MANUAL | - | MANUAL | 待 CEO 确认 |")
    if include_gui_ac:
        rows.append("| AC-03 | MANUAL | - | MANUAL | 待 CEO 检查 |")
    bp = ""
    if include_blueprint:
        bp = (
            "\n### Blueprint Fidelity\n"
            "| Unit | Target Path | Fidelity | Notes |\n"
            "| --- | --- | --- | --- |\n"
            f"| BP-01 | `src/core/kernel.py` | {fidelity} | 原样落盘 |\n"
        )
    return (
        f"# EXECUTION REPORT — {task_id} (A01)\n\n"
        f"Task ID: {task_id} / Plan Version: {plan_ver} / Attempt: A01\n"
        f"Workflow Version: v5.0\n"
        f"Conclusion: PASS\n\n"
        f"## 1. Preflight & Actual Changes\n"
        f"- Preflight: APPROVED {plan_ver} 已核对\n"
        f"- Planned Writes:\n  - CREATE `src/core/kernel.py`\n"
        f"- Actual Changes:\n  - Created: `src/core/kernel.py`\n"
        f"- Computer-Use Used: NO\n"
        f"- Computer-Use Authorization: NONE\n\n"
        f"## 2. Gate & AC Evidence\n"
        f"| AC | Command | Exit Code | Result | Key Output / Evidence |\n"
        f"| --- | --- | --- | --- | --- |\n"
        + "\n".join(rows)
        + f"\n{bp}\n"
        f"## 3. Deviations & Remaining Issues\n- none\n\n"
        f"## 4. Rollback\n- rm src/core/kernel.py\n"
    )


def _acceptance_text(
    task_id: str,
    *,
    verification_mode: str = "MACHINE_GATE",
    semantic_status: str = "NOT REQUIRED (MACHINE_GATE)",
    include_blueprint_review: bool = False,
    bp_decision: str = "INTACT",
    include_ceo_ac: bool = True,
    include_gui_ac: bool = False,
) -> str:
    rows = ["| AC-01 | WORKER_AUTOMATABLE | WORKER | `python` | 0 | PASS | exit 0 |"]
    if include_ceo_ac:
        rows.append("| AC-02 | CEO_MANUAL_ACCEPTANCE | CEO | MANUAL | - | MANUAL | 待 CEO 签收 |")
    if include_gui_ac:
        rows.append("| AC-03 | UNITY_GUI_REQUIRED | CEO | MANUAL | - | MANUAL | 待 GUI 核验 |")
    bp = ""
    if include_blueprint_review:
        bp = (
            "\n### Blueprint Fidelity Review\n"
            "| Unit | Decision | Evidence |\n"
            "| --- | --- | --- |\n"
            f"| BP-01 | {bp_decision} | DIFF + TEST_RESULT |\n"
        )
    return (
        f"# ACCEPTANCE — {task_id}\n\n"
        f"Task ID: {task_id} / Plan Version: v01 / Workflow Version: v5.0\n"
        f"Verification Mode: {verification_mode}\n"
        f"Verified At: 2026-12-08T16:00:00+08:00\n"
        f"Base Commit: abc1234\n\n"
        f"## Machine Gate Results\n\n"
        f"| AC | Class | Executor | Command | Exit Code | Result | Output Summary |\n"
        f"| --- | --- | --- | --- | --- | --- | --- |\n"
        + "\n".join(rows)
        + "\n\n## Diff & Boundary Audit\n\n"
        "- Base Commit: abc1234\n"
        "- Changed Business Files: 1\n"
        "- Boundary Violations: 0\n"
        "- Forbidden Hits: 0\n\n"
        "### Unplanned Change Review\n\n"
        "| Path | Decision | Reason |\n"
        "| --- | --- | --- |\n"
        "| none | NOT APPLICABLE | 无边界内未计划改动 |\n\n"
        "Machine Gate Verdict: PASS\n\n"
        "## Semantic Audit (L2 Watchdog)\n\n"
        f"- Status: {semantic_status}\n"
        "- Auditor: Watchdog\n"
        "- Blueprint Fidelity: BP-01 INTACT\n"
        "- Test Integrity: OK\n"
        "- Runtime & Lifecycle Risks: none\n"
        f"{bp}\n"
        "## CEO Final Sign-off\n\n"
        "- Decision: PENDING\n"
        "- Signed At: <待填写>\n"
        "- Signer: <待填写>\n"
        "- Note: <待填写>\n"
    )


class SignoffAndBlueprintTests(unittest.TestCase):
    def _setup_project(self) -> tuple[tempfile.TemporaryDirectory[str], Path, Path, str, str, str]:
        tmp = tempfile.TemporaryDirectory()
        project = Path(tmp.name) / "proj"
        res = _run_cli("create", str(project), "--layers", "core,generic", "--git-init", "--yes", "--json")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        _git(project, "config", "user.name", "Test CEO")
        _git(project, "config", "user.email", "ceo@example.invalid")
        _git(project, "add", "-A")
        _git(project, "commit", "-m", "init")
        base_commit = _git(project, "rev-parse", "HEAD")

        new_res = _run_cli("new-task", str(project), "--title", "Core kernel", "--json")
        self.assertEqual(new_res.returncode, 0, new_res.stdout + new_res.stderr)
        task_dir = Path(json.loads(new_res.stdout)["task_dir"])
        identity = vh._load_profile_identity(task_dir)
        assert identity is not None
        return tmp, project, task_dir, base_commit, identity[0], identity[1]

    def test_approve_watchdog_override_verify_and_accept_updates_board_and_metrics(self) -> None:
        tmp, project, task_dir, base_commit, profile, profile_hash = self._setup_project()
        self.addCleanup(tmp.cleanup)

        plan_path = task_dir / "Plan-v01.md"
        plan_path.write_text(
            _plan_text(
                "tsk-01",
                profile=profile,
                profile_hash=profile_hash,
                base_commit=base_commit,
                verification_mode="MACHINE_GATE",
                blueprint="LOCKED",
                include_blueprint_section=True,
            ),
            encoding="utf-8",
        )

        # Non-TTY without --yes must be rejected (exit 2)
        no_yes = _run_cli("approve", str(task_dir))
        self.assertEqual(no_yes.returncode, 2)
        self.assertFalse((task_dir / "ApprovalRecord.md").exists())

        # Override MACHINE_GATE -> AI_WATCHDOG via --watchdog
        app_res = _run_cli(
            "approve",
            str(task_dir),
            "--conditions",
            "仅限单线程测试",
            "--watchdog",
            "--yes",
            "--json",
        )
        self.assertEqual(app_res.returncode, 0, app_res.stdout + app_res.stderr)
        app_payload = json.loads(app_res.stdout)
        self.assertTrue(app_payload["ok"])
        self.assertEqual(app_payload["decision"], "APPROVED WITH CONDITIONS")
        self.assertEqual(app_payload["verification_mode"], "AI_WATCHDOG")

        approval_text = (task_dir / "ApprovalRecord.md").read_text(encoding="utf-8")
        self.assertIn("Verification Mode: AI_WATCHDOG", approval_text)
        self.assertIn("Core Code Blueprint: LOCKED (BP-01)", approval_text)

        board_exec = (project / "AgentContext" / "ProjectBoard.md").read_text(encoding="utf-8")
        self.assertIn("| tsk-01 | L1 | EXECUTING |", board_exec)

        # Worker lands file & report
        kernel = project / "src" / "core" / "kernel.py"
        kernel.parent.mkdir(parents=True, exist_ok=True)
        kernel.write_text("def kernel(x: float) -> float:\n    return x * 2.0\n", encoding="utf-8")
        (task_dir / "ExecutionReport-A01.md").write_text(
            _exec_report_text("tsk-01", include_blueprint=True),
            encoding="utf-8",
        )

        # Run verify -> writes PENDING_WATCHDOG + Blueprint Fidelity Review skeleton
        ver_res = _run_cli("verify", str(task_dir), "--json")
        self.assertEqual(ver_res.returncode, 0, ver_res.stdout + ver_res.stderr)
        acc_path = task_dir / "Acceptance.md"
        acc_draft = acc_path.read_text(encoding="utf-8")
        self.assertIn("Status: PENDING_WATCHDOG", acc_draft)
        self.assertIn("### Blueprint Fidelity Review", acc_draft)

        # Simulate L2 Watchdog completing semantic audit
        acc_audited = acc_draft.replace(
            "- Status: PENDING_WATCHDOG", "- Status: PASS"
        ).replace(
            "| BP-01 | <INTACT / COSMETIC_ONLY / VIOLATION> | <DIFF + TEST_RESULT> |",
            "| BP-01 | INTACT | DIFF + TEST_RESULT |",
        )
        acc_path.write_text(acc_audited, encoding="utf-8")

        # CEO accept -> archives board & logs objective metrics
        acc_res = _run_cli(
            "accept",
            str(task_dir),
            "--decision",
            "ACCEPT_WITH_FOLLOW_UP",
            "--note",
            "新建 tsk-02 跟进文档",
            "--yes",
            "--json",
        )
        self.assertEqual(acc_res.returncode, 0, acc_res.stdout + acc_res.stderr)
        acc_payload = json.loads(acc_res.stdout)
        self.assertTrue(acc_payload["ok"])
        self.assertEqual(acc_payload["decision"], "ACCEPT WITH FOLLOW-UP")
        self.assertEqual(acc_payload["ac_changes"], [{"ac": "AC-02", "old": "MANUAL", "new": "PASS"}])

        board_done = (project / "AgentContext" / "ProjectBoard.md").read_text(encoding="utf-8")
        self.assertIn("| tsk-01 | L1 | ARCHIVED |", board_done)
        metrics = (project / "AgentContext" / "Workflow" / "Metrics.md").read_text(encoding="utf-8")
        self.assertIn("| tsk-01 | L1 | v01 | YES | A01 | YES | 0 | AI_WATCHDOG | ACCEPT WITH FOLLOW-UP |", metrics)

    def test_approve_rejections_and_blueprint_soft_cap_warning(self) -> None:
        tmp, _project, task_dir, base_commit, profile, profile_hash = self._setup_project()
        self.addCleanup(tmp.cleanup)

        # Target Path outside Write Boundaries -> 4l FAIL
        (task_dir / "Plan-v01.md").write_text(
            _plan_text(
                "tsk-01",
                profile=profile,
                profile_hash=profile_hash,
                base_commit=base_commit,
                blueprint="LOCKED",
                include_blueprint_section=True,
                blueprint_target="pyproject.toml",
            ),
            encoding="utf-8",
        )
        report = vh.validate(task_dir, "planner")
        self.assertFalse(report.ok)
        self.assertEqual(next(c for c in report.checks if c.item == "4l. Core Code Blueprint").status, "FAIL")

        # > 200 lines in LOCKED blueprint -> non-blocking WARN
        (task_dir / "Plan-v02.md").write_text(
            _plan_text(
                "tsk-01",
                profile=profile,
                profile_hash=profile_hash,
                base_commit=base_commit,
                version="02",
                blueprint="LOCKED",
                include_blueprint_section=True,
                blueprint_extra_lines=205,
            ),
            encoding="utf-8",
        )
        report2 = vh.validate(task_dir, "planner")
        self.assertTrue(report2.ok)
        check_4l = next(c for c in report2.checks if c.item == "4l. Core Code Blueprint")
        self.assertEqual(check_4l.status, "WARN")
        self.assertIn("200", check_4l.detail)

        # Old --plan v01 rejected
        self.assertEqual(_run_cli("approve", str(task_dir), "--plan", "v01", "--yes").returncode, 2)

    def test_accept_override_idempotency_and_atomic_rollback(self) -> None:
        tmp, project, task_dir, base_commit, profile, profile_hash = self._setup_project()
        self.addCleanup(tmp.cleanup)

        (task_dir / "Plan-v01.md").write_text(
            _plan_text(
                "tsk-01",
                profile=profile,
                profile_hash=profile_hash,
                base_commit=base_commit,
                include_gui_ac=True,
            ),
            encoding="utf-8",
        )
        self.assertEqual(_run_cli("approve", str(task_dir), "--yes").returncode, 0)
        (task_dir / "ExecutionReport-A01.md").write_text(
            _exec_report_text("tsk-01", include_gui_ac=True),
            encoding="utf-8",
        )
        acc_path = task_dir / "Acceptance.md"
        acc_path.write_text(_acceptance_text("tsk-01", include_gui_ac=True), encoding="utf-8")

        # --ac targeting WORKER row must fail (exit 2)
        self.assertEqual(
            _run_cli("accept", str(task_dir), "--decision", "ACCEPT", "--ac", "AC-01=FAIL", "--yes").returncode,
            2,
        )

        res_rej = _run_cli(
            "accept", str(task_dir), "--decision", "REJECT", "--ac", "AC-03=FAIL", "--note", "重做", "--yes", "--json"
        )
        self.assertEqual(res_rej.returncode, 0, res_rej.stdout + res_rej.stderr)
        metrics_rej = (project / "AgentContext" / "Workflow" / "Metrics.md").read_text(encoding="utf-8")
        self.assertIn("| tsk-01 | L1 | v01 | YES | A01 | NO | 0 | MACHINE_GATE | REJECT |", metrics_rej)

        # Second accept without --force blocked
        self.assertEqual(_run_cli("accept", str(task_dir), "--decision", "ACCEPT", "--yes").returncode, 2)

        # With --force, Acceptance and Metrics update idempotently (only 1 row for tsk-01)
        res_acc = _run_cli("accept", str(task_dir), "--decision", "ACCEPT", "--force", "--yes")
        self.assertEqual(res_acc.returncode, 0, res_acc.stdout + res_acc.stderr)
        final_metrics = (project / "AgentContext" / "Workflow" / "Metrics.md").read_text(encoding="utf-8")
        self.assertEqual(final_metrics.count("| tsk-01 |"), 1)
        self.assertIn("ACCEPT |", final_metrics)

    def test_accept_rollback_on_blueprint_violation(self) -> None:
        tmp, project, task_dir, base_commit, profile, profile_hash = self._setup_project()
        self.addCleanup(tmp.cleanup)

        (task_dir / "Plan-v01.md").write_text(
            _plan_text(
                "tsk-01",
                profile=profile,
                profile_hash=profile_hash,
                base_commit=base_commit,
                verification_mode="AI_WATCHDOG",
                blueprint="LOCKED",
                include_blueprint_section=True,
            ),
            encoding="utf-8",
        )
        self.assertEqual(_run_cli("approve", str(task_dir), "--yes").returncode, 0)
        (task_dir / "ExecutionReport-A01.md").write_text(
            _exec_report_text("tsk-01", include_blueprint=True),
            encoding="utf-8",
        )
        acc_path = task_dir / "Acceptance.md"
        acc_path.write_text(
            _acceptance_text(
                "tsk-01",
                verification_mode="AI_WATCHDOG",
                semantic_status="PASS",
                include_blueprint_review=True,
                bp_decision="VIOLATION",
            ),
            encoding="utf-8",
        )
        before_sha = hashlib.sha256(acc_path.read_bytes()).hexdigest()
        metrics_path = project / "AgentContext" / "Workflow" / "Metrics.md"
        before_metrics = metrics_path.read_bytes()

        res = _run_cli("accept", str(task_dir), "--decision", "ACCEPT", "--yes")
        self.assertEqual(res.returncode, 1)
        self.assertEqual(hashlib.sha256(acc_path.read_bytes()).hexdigest(), before_sha)
        self.assertEqual(metrics_path.read_bytes(), before_metrics)

    def test_accept_l0_path(self) -> None:
        tmp, project, _task_dir, base_commit, profile, profile_hash = self._setup_project()
        self.addCleanup(tmp.cleanup)

        l0_res = _run_cli("new-task", str(project), "--l0", "--title", "L0 fix", "--json")
        self.assertEqual(l0_res.returncode, 0, l0_res.stdout + l0_res.stderr)
        l0_dir = Path(json.loads(l0_res.stdout)["task_dir"])
        (l0_dir / "TaskBrief.md").write_text(
            "# TASK BRIEF (L0) — tsk-02\n"
            f"Task ID: tsk-02 / Task Level: L0 / Workflow Version: v5.0 / Base Commit: {base_commit}\n"
            f"Project Profile: {profile}\n"
            f"Profile Hash: {profile_hash}\n"
            f'目标与验收: WORKER_AUTOMATABLE / WORKER / `{sys.executable} -c "print(123)"`\n'
            "文件边界: MODIFY `src/app/**`; FORBIDDEN `pyproject.toml`; Computer-Use Authorization: NONE\n",
            encoding="utf-8",
        )
        (l0_dir / "ExecutionReport-A01.md").write_text(
            _exec_report_text("tsk-02", include_ceo_ac=False),
            encoding="utf-8",
        )
        self.assertEqual(_run_cli("verify", str(l0_dir), "--l0", "--json").returncode, 0)
        res = _run_cli("accept", str(l0_dir), "--l0", "--decision", "ACCEPT", "--note", "L0 通过", "--yes", "--json")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        payload = json.loads(res.stdout)
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["l0"])
        self.assertEqual(payload["decision"], "ACCEPT")

    def test_utf8_non_ascii_filenames_in_git_diff_and_stage(self) -> None:
        tmp, project, task_dir, base_commit, profile, profile_hash = self._setup_project()
        self.addCleanup(tmp.cleanup)

        doc_dir = project / "docs" / "reports" / "assgts_2"
        doc_dir.mkdir(parents=True, exist_ok=True)
        chinese_a = doc_dir / "演示视频分镜与OBS录制脚本.md"
        chinese_b = doc_dir / "PPT制作设计脚本.md"
        chinese_a.write_text("# 演示脚本\n", encoding="utf-8")
        chinese_b.write_text("# PPT 脚本\n", encoding="utf-8")

        l0_res = _run_cli("task", "new", str(project), "-l", "L0", "-t", "中文路径文档", "--json")
        self.assertEqual(l0_res.returncode, 0, l0_res.stdout + l0_res.stderr)
        l0_dir = Path(json.loads(l0_res.stdout)["task_dir"])
        (l0_dir / "TaskBrief.md").write_text(
            "# TASK BRIEF (L0) — tsk-02\n"
            f"Task ID: tsk-02 / Task Level: L0 / Workflow Version: v5.0 / Base Commit: {base_commit}\n"
            f"Project Profile: {profile}\n"
            f"Profile Hash: {profile_hash}\n"
            f'目标与验收: WORKER_AUTOMATABLE / WORKER / `{sys.executable} -c "print(123)"`\n'
            "文件边界: CREATE `docs/**`; FORBIDDEN `pyproject.toml`; Computer-Use Authorization: NONE\n",
            encoding="utf-8",
        )
        exec_text = _exec_report_text("tsk-02", include_ceo_ac=False).replace(
            "  - CREATE `src/core/kernel.py`\n- Actual Changes:\n  - Created: `src/core/kernel.py`",
            "  - CREATE `docs/**`\n- Actual Changes:\n  - Created: `docs/reports/assgts_2/演示视频分镜与OBS录制脚本.md`, `docs/reports/assgts_2/PPT制作设计脚本.md`",
        )
        (l0_dir / "ExecutionReport-A01.md").write_text(exec_text, encoding="utf-8")

        import os

        env_no_utf8 = os.environ.copy()
        env_no_utf8.pop("PYTHONUTF8", None)
        env_no_utf8.pop("PYTHONIOENCODING", None)

        def run_default_encoding(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [sys.executable, str(_CLI), *args],
                cwd=project,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                env=env_no_utf8,
                check=False,
            )

        stage_res = run_default_encoding("task", "stage", "tsk-02", "--chat", "--role", "planner", "--json")
        self.assertEqual(stage_res.returncode, 0, stage_res.stdout + stage_res.stderr)

        verify_res = run_default_encoding("task", "verify", "tsk-02", "-l", "L0", "--json")
        self.assertEqual(verify_res.returncode, 0, verify_res.stdout + verify_res.stderr)

        accept_res = run_default_encoding(
            "task", "accept", "tsk-02", "-l", "L0", "-d", "ACCEPT", "--note", "中文文件签收", "-y", "--json"
        )
        self.assertEqual(accept_res.returncode, 0, accept_res.stdout + accept_res.stderr)
        self.assertTrue(json.loads(accept_res.stdout)["ok"])
        self.assertIn("tsk-02", (project / "AgentContext" / "Workflow" / "Metrics.md").read_text(encoding="utf-8"))
        self.assertIn("ARCHIVED", (project / "AgentContext" / "ProjectBoard.md").read_text(encoding="utf-8"))

    def test_accept_rolls_back_on_unexpected_exception(self) -> None:
        from unittest import mock
        from workflow_kit.signoff import accept_task

        tmp, project, _task_dir, base_commit, profile, profile_hash = self._setup_project()
        self.addCleanup(tmp.cleanup)
        l0_res = _run_cli("task", "new", str(project), "-l", "L0", "-t", "Atomic Check", "--json")
        l0_dir = Path(json.loads(l0_res.stdout)["task_dir"])
        (l0_dir / "TaskBrief.md").write_text(
            "# TASK BRIEF (L0) — tsk-02\n"
            f"Task ID: tsk-02 / Task Level: L0 / Workflow Version: v5.0 / Base Commit: {base_commit}\n"
            f"Project Profile: {profile}\n"
            f"Profile Hash: {profile_hash}\n"
            f'目标与验收: WORKER_AUTOMATABLE / WORKER / `{sys.executable} -c "print(123)"`\n'
            "文件边界: MODIFY `src/app/**`; FORBIDDEN `pyproject.toml`; Computer-Use Authorization: NONE\n",
            encoding="utf-8",
        )
        (l0_dir / "ExecutionReport-A01.md").write_text(
            _exec_report_text("tsk-02", include_ceo_ac=False),
            encoding="utf-8",
        )
        self.assertEqual(_run_cli("task", "verify", str(l0_dir), "-l", "L0", "--json").returncode, 0)

        acc_path = l0_dir / "Acceptance.md"
        board_path = project / "AgentContext" / "ProjectBoard.md"
        metrics_path = project / "AgentContext" / "Workflow" / "Metrics.md"
        before_acc = acc_path.read_bytes()
        before_board = board_path.read_bytes()
        before_metrics = metrics_path.read_bytes()

        with mock.patch("workflow_kit.signoff.upsert_board_ticket", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                accept_task(l0_dir, decision="ACCEPT", note="should rollback", l0=True, yes=True, as_json=True)

        self.assertEqual(acc_path.read_bytes(), before_acc)
        self.assertEqual(board_path.read_bytes(), before_board)
        self.assertEqual(metrics_path.read_bytes(), before_metrics)

    def test_v51_branch_parsing_l0_zero_friction_metrics_rollup_and_knowledge_hints(self) -> None:
        tmp, project, task_dir, base_commit, profile, profile_hash = self._setup_project()
        self.addCleanup(tmp.cleanup)

        # 1. Approve with `ai/tsk-01 / <sha>` must record full `ai/tsk-01` (not truncated `ai`)
        plan_text = _plan_text(
            "tsk-01",
            profile=profile,
            profile_hash=profile_hash,
            base_commit=base_commit,
        )
        plan_text = (
            plan_text.replace(
                f"- Branch / Base Commit: main / {base_commit}",
                f"- Branch / Base Commit: ai/tsk-01 / {base_commit}",
            )
            .replace(
                "- MODIFY `src/app/**`",
                "- CREATE `pyproject.toml`\n- MODIFY `src/app/**`",
            )
            .replace("- `pyproject.toml`\n", "- `AGENTS.md`\n")
        )
        (task_dir / "Plan-v01.md").write_text(plan_text, encoding="utf-8")
        app = _run_cli("task", "approve", str(task_dir), "-y", "--json")
        self.assertEqual(app.returncode, 0, app.stdout + app.stderr)
        board = (project / "AgentContext" / "ProjectBoard.md").read_text(encoding="utf-8")
        self.assertIn("| ai/tsk-01 |", board)

        # 2. Create pyproject.toml + src/core/kernel.py, verify & accept -> CEO summary updated,
        #    no "ACCEPT: 无", Periodic Summary populated, Knowledge Sync hints emitted
        (project / "pyproject.toml").write_text('[project]\nname = "demo"\nversion = "0.2.0"\n', encoding="utf-8")
        (project / "src" / "core").mkdir(parents=True, exist_ok=True)
        (project / "src" / "core" / "kernel.py").write_text("VALUE = 99\n", encoding="utf-8")
        (task_dir / "ExecutionReport-A01.md").write_text(
            _exec_report_text("tsk-01", include_ceo_ac=True).replace(
                "- Planned Writes:\n  - CREATE `src/core/kernel.py`",
                "- Planned Writes:\n  - 同批准边界",
            ),
            encoding="utf-8",
        )
        ver = _run_cli("task", "verify", str(task_dir), "--json")
        self.assertEqual(ver.returncode, 0, ver.stdout + ver.stderr)
        acc = _run_cli("task", "accept", str(task_dir), "-d", "ACCEPT", "-y", "--json")
        self.assertEqual(acc.returncode, 0, acc.stdout + acc.stderr)
        acc_payload = json.loads(acc.stdout)
        hint_files = {item["file"] for item in acc_payload["knowledge_sync_hints"]}
        self.assertIn("AgentContext/Knowledge/Dependencies.md", hint_files)
        self.assertIn("AgentContext/Knowledge/Architecture.md", hint_files)

        acc_md = (task_dir / "Acceptance.md").read_text(encoding="utf-8")
        self.assertIn("CEO 已签收（PASS）", acc_md)
        self.assertNotIn("| PASS | 待 CEO 签收 |", acc_md)

        board_after = (project / "AgentContext" / "ProjectBoard.md").read_text(encoding="utf-8")
        self.assertNotIn("ACCEPT: 无", board_after)

        metrics = (project / "AgentContext" / "Workflow" / "Metrics.md").read_text(encoding="utf-8")
        self.assertIn("1/1 (100%)", metrics)

        # Doctor should now WARN about unfilled Knowledge placeholders after completed task!
        doc = _run_cli("project", "doctor", str(project), "--json")
        self.assertEqual(doc.returncode, 0, doc.stdout + doc.stderr)
        doc_payload = json.loads(doc.stdout)
        self.assertEqual(doc_payload["status"], "warn")
        self.assertTrue(any("空白模板占位符" in w for w in doc_payload["warnings"]))

        # Commit tsk-01 changes so L0 tsk-02 has a clean base commit
        subprocess.run(["git", "add", "."], cwd=project, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "tsk-01"], cwd=project, check=True)

        # 3. L0 zero-friction path: --scope ALLOW + no ExecutionReport-A01.md!
        l0_new = _run_cli(
            "task", "new", str(project),
            "-l", "L0",
            "-t", "补充报告配图",
            "--scope", "docs/**",
            "--json",
        )
        self.assertEqual(l0_new.returncode, 0, l0_new.stdout + l0_new.stderr)
        l0_payload = json.loads(l0_new.stdout)
        l0_dir = Path(l0_payload["task_dir"])
        l0_brief = (l0_dir / "TaskBrief.md").read_text(encoding="utf-8")
        self.assertIn("CEO_MANUAL_ACCEPTANCE / CEO / MANUAL: 补充报告配图", l0_brief)
        self.assertIn("ALLOW `docs/**`", l0_brief)

        # Create a brand new file under docs/ without writing ExecutionReport-A01.md
        (project / "docs").mkdir(exist_ok=True)
        (project / "docs" / "fig.md").write_text("# fig\n", encoding="utf-8")
        l0_ver = _run_cli("task", "verify", str(l0_dir), "-l", "L0", "--json")
        self.assertEqual(l0_ver.returncode, 0, l0_ver.stdout + l0_ver.stderr)
        self.assertEqual(json.loads(l0_ver.stdout)["verdict"], "PASS")

        l0_acc = _run_cli("task", "accept", str(l0_dir), "-l", "L0", "-d", "ACCEPT", "-y", "--json")
        self.assertEqual(l0_acc.returncode, 0, l0_acc.stdout + l0_acc.stderr)
        board_l0 = (project / "AgentContext" / "ProjectBoard.md").read_text(encoding="utf-8")
        self.assertIn("docs/fig.md", board_l0)
        metrics_l0 = (project / "AgentContext" / "Workflow" / "Metrics.md").read_text(encoding="utf-8")
        self.assertIn("| L0 |", metrics_l0)
        self.assertIn("2/2 (100%)", metrics_l0)


if __name__ == "__main__":
    unittest.main()
