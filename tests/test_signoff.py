"""Tests for approve/accept signoff commands and Core Code Blueprint validation."""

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
    blueprint: str = "NONE",
    include_blueprint_section: bool = False,
    blueprint_target: str = "src/core/kernel.py",
    include_ceo_ac: bool = True,
) -> str:
    ac_rows = [
        "| AC-01 | WORKER_AUTOMATABLE | WORKER | 测试通过 | TEST_RESULT+LOG |",
    ]
    tp_rows = [
        "| AC-01 | python -m unittest | . | exit 0 |",
    ]
    if include_ceo_ac:
        ac_rows.append(
            "| AC-02 | CEO_MANUAL_ACCEPTANCE | CEO | 人工确认输出 | OBSERVATION |"
        )
        tp_rows.append("| AC-02 | 检查输出 | 终端 | 符合预期 |")

    bp_section = ""
    if include_blueprint_section:
        bp_section = (
            "\n### 5.4 Core Code Blueprint\n"
            "| Unit | Target Path | Locked Elements |\n"
            "| --- | --- | --- |\n"
            f"| BP-01 | `{blueprint_target}` | 核心数学内核函数 |\n\n"
            f"#### BP-01 `{blueprint_target}`\n"
            "```python\n"
            "def kernel(x: float) -> float:\n"
            "    return x * 2.0\n"
            "```\n"
        )

    return (
        f"# AI ENGINEERING TASK SPECIFICATION\n\n"
        f"## 0. Metadata\n"
        f"Task ID: {task_id} / Plan Version: v{version} / Status: {status}\n"
        f"Workflow Version: v4.0\n"
        f"Project Profile: {profile}\n"
        f"Profile Hash: {profile_hash}\n"
        f"Task Level: L1 / Risk Level: R1\n"
        f"Branch / Base Commit: main / {base_commit}\n"
        f"Computer-Use Authorization: NONE\n"
        f"Core Code Blueprint: {blueprint}\n"
        f"Created At: 2026-12-08 15:00 +08:00 / Approved By: <留空> / Approved At: <留空>\n\n"
        f"## 1. Objective\n实现核心计算模块。\n\n"
        f"## 2. Non-goals\n- 不重构旧 CLI。\n\n"
        f"## 3. Current State\n- VERIFIED：已有目录。\n\n"
        f"## 4. Constraints\n- 保持接口兼容。\n\n"
        f"## 5. Proposed Design\n核心逻辑独立封装。\n{bp_section}\n"
        f"## 6. File Scope\n"
        f"### Write Boundaries\n"
        f"- CREATE `src/core/**`\n"
        f"- MODIFY `src/app/**`\n"
        f"### Forbidden\n"
        f"- `pyproject.toml`\n"
        f"### Read Policy\n"
        f"- REPO_READ_ONLY_EXCEPT_SENSITIVE\n"
        f"### Protected Changes\n"
        f"- 禁止未授权修改依赖与公共接口\n\n"
        f"## 7. Execution Steps\n1. 实现核心并测试。\n\n"
        f"## 8. Engineering Rules\n不删断言。\n\n"
        f"## 9. Acceptance Criteria\n"
        f"| AC | Class | Executor | Criterion | Primary Evidence |\n"
        f"| --- | --- | --- | --- | --- |\n"
        + "\n".join(ac_rows)
        + "\n\n## 10. Test Plan\n"
        "| AC | Command / Action | CWD | Expected |\n"
        "| --- | --- | --- | --- |\n"
        + "\n".join(tp_rows)
        + "\n\n## 11. Risks\n低风险。\n\n"
        "## 12. Rollback\ngit checkout -- src/\n\n"
        "## 13. Open Questions\n无。\n\n"
        "## 14. Approval\n"
        "- Decision: PENDING\n"
    )


def _exec_report_text(
    task_id: str,
    *,
    plan_ver: str = "v01",
    include_blueprint: bool = False,
    fidelity: str = "VERBATIM",
) -> str:
    bp = ""
    if include_blueprint:
        bp = (
            "\n## Blueprint Fidelity\n"
            "| Unit | Target Path | Fidelity | Notes |\n"
            "| --- | --- | --- | --- |\n"
            f"| BP-01 | `src/core/kernel.py` | {fidelity} | 原样落盘 |\n"
        )
    return (
        f"# EXECUTION REPORT\n\n"
        f"Task ID: {task_id} / Plan Version: {plan_ver} / Attempt: A01\n"
        f"Workflow Version: v4.0\n\n"
        f"## 1. Preflight\n"
        f"Planned Writes:\n- CREATE `src/core/kernel.py`\n\n"
        f"## 2. Actual Changes\n- Created: `src/core/kernel.py`\n\n"
        f"## 3. Step Results\n| # | 步骤 | 结果 | 证据 |\n| --- | --- | --- | --- |\n| 1 | 落盘 | PASS | TEST_RESULT |\n\n"
        f"## 4. Commands\n| 命令 | 工作目录 | 工具版本 | 退出码 | 日志位置 |\n| --- | --- | --- | --- | --- |\n| unittest | . | 3.13 | 0 | log |\n\n"
        f"Computer-Use Used: NO\nComputer-Use Authorization: NONE\n"
        f"Necessity: NOT APPLICABLE\nScope: NOT APPLICABLE\nResult: NOT APPLICABLE\n\n"
        f"## 5. AC Mapping\n"
        f"| AC | Result | Evidence Type | Evidence |\n"
        f"| --- | --- | --- | --- |\n"
        f"| AC-01 | PASS | TEST_RESULT+LOG | unittest ok |\n"
        f"| AC-02 | NOT RUN | OBSERVATION | 待 CEO 确认 |\n\n"
        f"## 6. Tests\n"
        f"- Visual Purpose: 验证 CLI 输出格式\n"
        f"- Visual Scenario: 运行示例命令\n"
        f"- Visual Expected: 输出完整表格\n\n"
        f"## 7. Usage\n1000\n\n## 8. Deviations\nnone\n\n## 9. Remaining Issues\nnone\n\n"
        f"## 10. Rollback\nrm src/core/kernel.py\n\n"
        f"## 11. Conclusion\nConclusion: PASS\n"
        f"{bp}"
    )


def _acceptance_text(
    task_id: str,
    *,
    watchdog_rec: str = "PASS",
    decision_line: str = "ACCEPT / ACCEPT WITH FOLLOW-UP / REJECT",
    include_blueprint_review: bool = False,
    bp_decision: str = "INTACT",
    bp_evidence: str = "DIFF + TEST_RESULT",
    include_gui_row: bool = False,
) -> str:
    gui_row = (
        "| AC-03 | UNITY_GUI_REQUIRED | CEO | 场景检查 | NOT RUN | OBSERVATION |\n"
        if include_gui_row
        else ""
    )
    bp = ""
    if include_blueprint_review:
        bp = (
            "\n## Blueprint Fidelity Review\n"
            "| Unit | Decision | Evidence |\n"
            "| --- | --- | --- |\n"
            f"| BP-01 | {bp_decision} | {bp_evidence} |\n"
        )
    return (
        f"# ACCEPTANCE — {task_id}\n\n"
        f"Task ID: {task_id} / 验收人: Watchdog / 时间: 2026-12-08 16:00 +08:00\n"
        f"Workflow Version: v4.0\n\n"
        f"| AC | Class | Executor | Expected | Result | Primary Evidence |\n"
        f"| --- | --- | --- | --- | --- | --- |\n"
        f"| AC-01 | WORKER_AUTOMATABLE | WORKER | 测试通过 | PASS | TEST_RESULT+LOG |\n"
        f"| AC-02 | CEO_MANUAL_ACCEPTANCE | CEO | 人工确认输出 | NOT RUN | OBSERVATION |\n"
        f"{gui_row}\n"
        f"Visual Purpose: 验证 CLI 输出格式\n"
        f"Visual Scenario: 运行示例命令\n"
        f"Visual Expected: 输出完整表格\n\n"
        f"## Unplanned Change Review\n"
        f"| Path | Decision | Reason |\n"
        f"| --- | --- | --- |\n"
        f"| none | NOT APPLICABLE | 无边界内未计划改动 |\n\n"
        f"Watchdog 结论建议: {watchdog_rec}\n"
        f"用户决定: {decision_line}\n"
        f"后续动作: <待填写>\n"
        f"{bp}"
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

        stage_res = _run_cli("stage", str(task_dir), "--json")
        self.assertEqual(stage_res.returncode, 0, stage_res.stdout + stage_res.stderr)
        identity = vh._load_profile_identity(task_dir)
        assert identity is not None
        profile, profile_hash = identity
        return tmp, project, task_dir, base_commit, profile, profile_hash

    def test_approve_and_accept_full_lifecycle_with_blueprint(self) -> None:
        tmp, project, task_dir, base_commit, profile, profile_hash = self._setup_project()
        self.addCleanup(tmp.cleanup)

        plan_path = task_dir / "Plan-v01.md"
        plan_path.write_text(
            _plan_text(
                "tsk-01",
                profile=profile,
                profile_hash=profile_hash,
                base_commit=base_commit,
                blueprint="LOCKED",
                include_blueprint_section=True,
            ),
            encoding="utf-8",
        )

        # Non-TTY without --yes must be rejected (exit 2)
        no_yes = _run_cli("approve", str(task_dir))
        self.assertEqual(no_yes.returncode, 2)
        self.assertFalse((task_dir / "ApprovalRecord.md").exists())

        # Approve with conditions
        app_res = _run_cli(
            "approve",
            str(task_dir),
            "--conditions",
            "仅限单线程测试",
            "--yes",
            "--json",
        )
        self.assertEqual(app_res.returncode, 0, app_res.stdout + app_res.stderr)
        app_payload = json.loads(app_res.stdout)
        self.assertTrue(app_payload["ok"])
        self.assertEqual(app_payload["decision"], "APPROVED WITH CONDITIONS")
        self.assertEqual(app_payload["approver"], "Test CEO")

        approval_text = (task_dir / "ApprovalRecord.md").read_text(encoding="utf-8")
        self.assertIn("Core Code Blueprint: LOCKED (BP-01)", approval_text)
        self.assertIn("Status: APPROVED", plan_path.read_text(encoding="utf-8"))

        # Simulate worker landing file inside CREATE boundary
        kernel = project / "src" / "core" / "kernel.py"
        kernel.parent.mkdir(parents=True, exist_ok=True)
        kernel.write_text("def kernel(x: float) -> float:\n    return x * 2.0\n", encoding="utf-8")

        (task_dir / "ExecutionReport-A01.md").write_text(
            _exec_report_text("tsk-01", include_blueprint=True),
            encoding="utf-8",
        )
        wd_res = _run_cli("validate", str(task_dir), "--for", "watchdog", "--json")
        self.assertEqual(wd_res.returncode, 0, wd_res.stdout + wd_res.stderr)

        (task_dir / "Acceptance.md").write_text(
            _acceptance_text("tsk-01", include_blueprint_review=True),
            encoding="utf-8",
        )

        # accept with ACCEPT_WITH_FOLLOW_UP and explicit --note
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
        acc_text = (task_dir / "Acceptance.md").read_text(encoding="utf-8")
        self.assertIn("用户决定: ACCEPT WITH FOLLOW-UP", acc_text)
        self.assertIn("## CEO Final Sign-off", acc_text)
        self.assertIn("新建 tsk-02 跟进文档", acc_text)
        self.assertEqual(acc_payload["ac_changes"], [{"ac": "AC-02", "old": "NOT RUN", "new": "PASS"}])

    def test_approve_rejections_and_atomic_rollback(self) -> None:
        tmp, _project, task_dir, base_commit, profile, profile_hash = self._setup_project()
        self.addCleanup(tmp.cleanup)

        (task_dir / "Plan-v01.md").write_text(
            _plan_text("tsk-01", profile=profile, profile_hash=profile_hash, base_commit=base_commit),
            encoding="utf-8",
        )
        (task_dir / "Plan-v02.md").write_text(
            _plan_text(
                "tsk-01",
                profile=profile,
                profile_hash=profile_hash,
                base_commit=base_commit,
                version="02",
                status="NEED_INVESTIGATION",
            ),
            encoding="utf-8",
        )

        # Old --plan v01 rejected
        old_plan = _run_cli("approve", str(task_dir), "--plan", "v01", "--yes")
        self.assertEqual(old_plan.returncode, 2)

        # NEED_INVESTIGATION rejected
        need_inv = _run_cli("approve", str(task_dir), "--yes")
        self.assertEqual(need_inv.returncode, 2)

        # Planner precheck failure leaves zero edits on Plan-v02.md
        bad_plan = _plan_text(
            "tsk-01",
            profile=profile,
            profile_hash=profile_hash,
            base_commit=base_commit,
            version="02",
            blueprint="LOCKED",
            include_blueprint_section=False,  # Triggers 4l FAIL
        )
        p2 = task_dir / "Plan-v02.md"
        p2.write_text(bad_plan, encoding="utf-8")
        before_sha = hashlib.sha256(p2.read_bytes()).hexdigest()

        fail_app = _run_cli("approve", str(task_dir), "--yes")
        self.assertEqual(fail_app.returncode, 1)
        self.assertEqual(hashlib.sha256(p2.read_bytes()).hexdigest(), before_sha)
        self.assertFalse((task_dir / "ApprovalRecord.md").exists())

    def test_accept_ac_rules_override_idempotency_and_rollback(self) -> None:
        tmp, _project, task_dir, base_commit, profile, profile_hash = self._setup_project()
        self.addCleanup(tmp.cleanup)

        # Set up approved plan with AC-01, AC-02, AC-03 (GUI)
        p1 = _plan_text(
            "tsk-01",
            profile=profile,
            profile_hash=profile_hash,
            base_commit=base_commit,
        ).replace(
            "| AC-02 | CEO_MANUAL_ACCEPTANCE | CEO | 人工确认输出 | OBSERVATION |",
            "| AC-02 | CEO_MANUAL_ACCEPTANCE | CEO | 人工确认输出 | OBSERVATION |\n"
            "| AC-03 | UNITY_GUI_REQUIRED | CEO | 场景检查 | OBSERVATION |",
        ).replace(
            "| AC-02 | 检查输出 | 终端 | 符合预期 |",
            "| AC-02 | 检查输出 | 终端 | 符合预期 |\n| AC-03 | 检查场景 | Editor | 正常 |",
        )
        (task_dir / "Plan-v01.md").write_text(p1, encoding="utf-8")
        self.assertEqual(_run_cli("approve", str(task_dir), "--yes").returncode, 0)

        (task_dir / "ExecutionReport-A01.md").write_text(
            _exec_report_text("tsk-01").replace(
                "| AC-02 | NOT RUN | OBSERVATION | 待 CEO 确认 |",
                "| AC-02 | NOT RUN | OBSERVATION | 待 CEO 确认 |\n"
                "| AC-03 | NOT RUN | OBSERVATION | 待 CEO 检查 |",
            ),
            encoding="utf-8",
        )
        acc_path = task_dir / "Acceptance.md"
        acc_path.write_text(_acceptance_text("tsk-01", include_gui_row=True), encoding="utf-8")

        # --ac targeting WORKER row must fail (exit 2)
        worker_ac = _run_cli(
            "accept", str(task_dir), "--decision", "ACCEPT", "--ac", "AC-01=FAIL", "--yes"
        )
        self.assertEqual(worker_ac.returncode, 2)

        # Simulate archive failure (AC-03 left NOT RUN fails? Actually NOT RUN is in AC_RESULTS,
        # so simulate Blueprint VIOLATION to force archive FAIL and verify rollback!)
        # Here test valid REJECT with --ac AC-03=FAIL, then --force idempotency
        res_rej = _run_cli(
            "accept",
            str(task_dir),
            "--decision",
            "REJECT",
            "--ac",
            "AC-03=FAIL",
            "--note",
            "重做",
            "--yes",
            "--json",
        )
        self.assertEqual(res_rej.returncode, 0, res_rej.stdout + res_rej.stderr)
        rej_payload = json.loads(res_rej.stdout)
        self.assertEqual(
            rej_payload["ac_changes"],
            [
                {"ac": "AC-02", "old": "NOT RUN", "new": "FAIL"},
                {"ac": "AC-03", "old": "NOT RUN", "new": "FAIL"},
            ],
        )

        # Second accept without --force blocked
        dup = _run_cli("accept", str(task_dir), "--decision", "ACCEPT", "--yes")
        self.assertEqual(dup.returncode, 2)

        # With --force, CEO Final Sign-off is replaced idempotently (appears once)
        res_acc = _run_cli(
            "accept", str(task_dir), "--decision", "ACCEPT", "--force", "--yes"
        )
        self.assertEqual(res_acc.returncode, 0, res_acc.stdout + res_acc.stderr)
        final_text = acc_path.read_text(encoding="utf-8")
        self.assertEqual(final_text.count("## CEO Final Sign-off"), 1)
        self.assertIn("用户决定: ACCEPT", final_text)

    def test_accept_rollback_on_archive_validation_failure(self) -> None:
        tmp, _project, task_dir, base_commit, profile, profile_hash = self._setup_project()
        self.addCleanup(tmp.cleanup)

        (task_dir / "Plan-v01.md").write_text(
            _plan_text(
                "tsk-01",
                profile=profile,
                profile_hash=profile_hash,
                base_commit=base_commit,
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
                include_blueprint_review=True,
                bp_decision="VIOLATION",
            ),
            encoding="utf-8",
        )
        before_sha = hashlib.sha256(acc_path.read_bytes()).hexdigest()

        res = _run_cli("accept", str(task_dir), "--decision", "ACCEPT", "--yes")
        self.assertEqual(res.returncode, 1)
        self.assertEqual(hashlib.sha256(acc_path.read_bytes()).hexdigest(), before_sha)

    def test_blueprint_boundary_and_report_checks(self) -> None:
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
        check_4l = next(c for c in report.checks if c.item == "4l. Core Code Blueprint")
        self.assertEqual(check_4l.status, "FAIL")

    def test_accept_l0_path(self) -> None:
        tmp, project, _task_dir, base_commit, profile, profile_hash = self._setup_project()
        self.addCleanup(tmp.cleanup)

        l0_res = _run_cli("new-task", str(project), "--l0", "--title", "L0 fix", "--json")
        self.assertEqual(l0_res.returncode, 0, l0_res.stdout + l0_res.stderr)
        l0_dir = Path(json.loads(l0_res.stdout)["task_dir"])
        (l0_dir / "TaskBrief.md").write_text(
            "# TASK BRIEF (L0) — tsk-02\n"
            f"Task ID: tsk-02 / Task Level: L0 / Workflow Version: v4.0 / Base Commit: {base_commit}\n"
            f"Project Profile: {profile}\n"
            f"Profile Hash: {profile_hash}\n"
            "目标与验收: WORKER_AUTOMATABLE / WORKER / TEST_RESULT / unittest exit 0\n"
            "文件边界: MODIFY `src/app/**`; FORBIDDEN `pyproject.toml`; Computer-Use Authorization: NONE\n",
            encoding="utf-8",
        )
        (l0_dir / "ExecutionReport-A01.md").write_text(
            _exec_report_text("tsk-02")
            .replace("| AC-02 | NOT RUN | OBSERVATION | 待 CEO 确认 |\n", ""),
            encoding="utf-8",
        )
        (l0_dir / "Acceptance.md").write_text(
            _acceptance_text("tsk-02")
            .replace("| AC-02 | CEO_MANUAL_ACCEPTANCE | CEO | 人工确认输出 | NOT RUN | OBSERVATION |\n", ""),
            encoding="utf-8",
        )
        res = _run_cli(
            "accept",
            str(l0_dir),
            "--l0",
            "--decision",
            "ACCEPT",
            "--note",
            "L0 快速放行",
            "--yes",
            "--json",
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        payload = json.loads(res.stdout)
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["l0"])
        self.assertEqual(payload["decision"], "ACCEPT")


if __name__ == "__main__":
    unittest.main()
