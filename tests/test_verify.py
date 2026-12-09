"""Tests for v5.0 zero-token machine gate (`workflow-cli.py verify`) and ledger updates."""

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


def _make_plan(
    task_id: str,
    *,
    profile: str,
    profile_hash: str,
    base_commit: str,
    gate_cmd: str,
    verification_mode: str = "MACHINE_GATE",
    include_ceo_ac: bool = True,
    include_manual_auto: bool = False,
) -> str:
    rows = [f"| AC-01 | WORKER_AUTOMATABLE | WORKER | `{gate_cmd}` | exit 0 |"]
    if include_manual_auto:
        rows.append("| AC-02 | WORKER_AUTOMATABLE | WORKER | MANUAL: 多进程压力验证 | 人工确认 |")
    if include_ceo_ac:
        idx = "AC-03" if include_manual_auto else "AC-02"
        rows.append(f"| {idx} | CEO_MANUAL_ACCEPTANCE | CEO | MANUAL: 人工验收 | 符合预期 |")

    return (
        f"# PLAN — {task_id} (v01)\n\n"
        f"## 0. Metadata\n"
        f"- Task ID: {task_id} / Plan Version: v01 / Status: DRAFT\n"
        f"- Workflow Version: v5.0\n"
        f"- Project Profile: {profile}\n"
        f"- Profile Hash: {profile_hash}\n"
        f"- Task Level: L1 / Risk Level: R1\n"
        f"- Branch / Base Commit: main / {base_commit}\n"
        f"- Verification Mode: {verification_mode}\n"
        f"- Computer-Use Authorization: NONE\n"
        f"- Core Code Blueprint: CONTRACT_ONLY\n"
        f"- Execution Attempt Cap: A01-A03\n"
        f"- Created At: 2026-12-08 20:00 +08:00\n\n"
        f"## 1. Objective & Non-goals\n### Objective\n- 实现模块。\n### Non-goals\n- 不改配置。\n\n"
        f"## 2. Proposed Design\n- VERIFIED：目录就绪。\n\n"
        f"## 3. File Scope\n"
        f"### Write Boundaries\n"
        f"- CREATE `src/**`\n"
        f"- MODIFY `src/**`\n"
        f"### Forbidden\n"
        f"- `pyproject.toml`\n"
        f"### Protected Changes\n"
        f"- 禁止新增依赖\n\n"
        f"## 4. Execution Steps\n| # | Target | Action | Check |\n| --- | --- | --- | --- |\n| 1 | `src/mod.py` | 写入 | exit 0 |\n\n"
        f"## 5. Acceptance & Gate Matrix\n"
        f"| AC | Class | Executor | Gate Command / Criterion | Expected |\n"
        f"| --- | --- | --- | --- | --- |\n"
        + "\n".join(rows)
        + "\n\n## 6. Risks & Rollback\n- 回滚：清理新增文件。\n"
    )


def _make_report(
    task_id: str,
    *,
    planned_writes: list[str],
    ac_ids: list[str],
) -> str:
    pw_lines = "\n".join(f"  - {item}" for item in planned_writes)
    ac_rows = "\n".join(
        f"| {ac} | `python -c \"print('ok')\"` | 0 | PASS | ok |"
        if ac == "AC-01"
        else f"| {ac} | MANUAL | - | MANUAL | 待人工核验 |"
        for ac in ac_ids
    )
    return (
        f"# EXECUTION REPORT — {task_id} (A01)\n\n"
        f"Task ID: {task_id} / Plan Version: v01 / Attempt: A01\n"
        f"Workflow Version: v5.0\n"
        f"Conclusion: PASS\n\n"
        f"## 1. Preflight & Actual Changes\n"
        f"- Preflight: APPROVED v01 已核对\n"
        f"- Planned Writes:\n{pw_lines}\n"
        f"- Actual Changes:\n  - Created: `src/a.py`, `src/b.py`\n"
        f"- Computer-Use Used: NO\n"
        f"- Computer-Use Authorization: NONE\n\n"
        f"## 2. Gate & AC Evidence\n"
        f"| AC | Command | Exit Code | Result | Key Output / Evidence |\n"
        f"| --- | --- | --- | --- | --- |\n"
        f"{ac_rows}\n\n"
        f"## 3. Deviations & Remaining Issues\n- none\n\n"
        f"## 4. Rollback\n- rm src/a.py src/b.py\n"
    )


class VerifyGateTests(unittest.TestCase):
    def _setup_repo(self) -> tuple[tempfile.TemporaryDirectory[str], Path, Path, str, str, str]:
        tmp = tempfile.TemporaryDirectory()
        project = Path(tmp.name) / "proj"
        res = _run_cli("create", str(project), "--layers", "core,generic", "--git-init", "--yes", "--json")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        _git(project, "config", "user.name", "Test CEO")
        _git(project, "config", "user.email", "ceo@example.invalid")
        (project / "pyproject.toml").write_text("[project]\nname = 'demo'\n", encoding="utf-8")
        _git(project, "add", "-A")
        _git(project, "commit", "-m", "init")
        base_commit = _git(project, "rev-parse", "HEAD")

        nt = _run_cli("new-task", str(project), "--title", "Verify test", "--json")
        self.assertEqual(nt.returncode, 0, nt.stdout + nt.stderr)
        task_dir = Path(json.loads(nt.stdout)["task_dir"])
        identity = vh._load_profile_identity(task_dir)
        assert identity is not None
        return tmp, project, task_dir, base_commit, identity[0], identity[1]

    def test_verify_pass_with_brace_and_dir_planned_writes(self) -> None:
        tmp, project, task_dir, base_commit, profile, profile_hash = self._setup_repo()
        self.addCleanup(tmp.cleanup)

        (task_dir / "Plan-v01.md").write_text(
            _make_plan(
                "tsk-01",
                profile=profile,
                profile_hash=profile_hash,
                base_commit=base_commit,
                gate_cmd=f'{sys.executable} -c "print(\'ALL GREEN\')"',
            ),
            encoding="utf-8",
        )
        self.assertEqual(_run_cli("approve", str(task_dir), "--yes").returncode, 0)

        (project / "src").mkdir(exist_ok=True)
        (project / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
        (project / "src" / "b.py").write_text("y = 2\n", encoding="utf-8")

        # Test brace expansion in Planned Writes -> zero false-positive unplanned warnings!
        (task_dir / "ExecutionReport-A01.md").write_text(
            _make_report(
                "tsk-01",
                planned_writes=["CREATE `src/{a,b}.py`"],
                ac_ids=["AC-01", "AC-02"],
            ),
            encoding="utf-8",
        )

        # Dry-run should not write Acceptance.md
        dry = _run_cli("verify", str(task_dir), "--dry-run", "--json")
        self.assertEqual(dry.returncode, 0, dry.stdout + dry.stderr)
        self.assertFalse((task_dir / "Acceptance.md").exists())

        res = _run_cli("verify", str(task_dir), "--json")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        payload = json.loads(res.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["verdict"], "PASS")
        self.assertEqual(payload["diff_audit"]["changed_business_files"], 2)
        self.assertEqual(payload["diff_audit"]["unplanned_in_boundary"], [])
        self.assertEqual(payload["gates"][0]["result"], "PASS")
        self.assertEqual(payload["gates"][1]["result"], "MANUAL")

        acc_text = (task_dir / "Acceptance.md").read_text(encoding="utf-8")
        self.assertIn("Machine Gate Verdict: PASS", acc_text)
        self.assertIn("Status: NOT REQUIRED (MACHINE_GATE)", acc_text)

        board = (project / "AgentContext" / "ProjectBoard.md").read_text(encoding="utf-8")
        self.assertIn("CEO_ACCEPTANCE", board)
        self.assertIn("待 CEO 终审签收", board)

    def test_verify_fails_on_command_failure_or_forbidden_hit(self) -> None:
        tmp, project, task_dir, base_commit, profile, profile_hash = self._setup_repo()
        self.addCleanup(tmp.cleanup)

        (task_dir / "Plan-v01.md").write_text(
            _make_plan(
                "tsk-01",
                profile=profile,
                profile_hash=profile_hash,
                base_commit=base_commit,
                gate_cmd=f'{sys.executable} -c "import sys; sys.exit(1)"',
                include_ceo_ac=False,
            ),
            encoding="utf-8",
        )
        self.assertEqual(_run_cli("approve", str(task_dir), "--yes").returncode, 0)

        # Also violate Forbidden (pyproject.toml)
        (project / "pyproject.toml").write_text("[project]\nname = 'hacked'\n", encoding="utf-8")
        (task_dir / "ExecutionReport-A01.md").write_text(
            _make_report("tsk-01", planned_writes=["MODIFY `src/`"], ac_ids=["AC-01"]),
            encoding="utf-8",
        )

        res = _run_cli("verify", str(task_dir), "--json")
        self.assertEqual(res.returncode, 1)
        payload = json.loads(res.stdout)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["verdict"], "FAIL")
        self.assertEqual(payload["gates"][0]["result"], "FAIL")
        self.assertIn("pyproject.toml", payload["diff_audit"]["forbidden_hits"])

        acc_text = (task_dir / "Acceptance.md").read_text(encoding="utf-8")
        self.assertIn("Machine Gate Verdict: FAIL", acc_text)
        self.assertIn("Forbidden Hits: 1", acc_text)

        board = (project / "AgentContext" / "ProjectBoard.md").read_text(encoding="utf-8")
        self.assertIn("VERIFY_FAILED", board)

    def test_verify_ai_watchdog_and_manual_automatable_warning(self) -> None:
        tmp, project, task_dir, base_commit, profile, profile_hash = self._setup_repo()
        self.addCleanup(tmp.cleanup)

        (task_dir / "Plan-v01.md").write_text(
            _make_plan(
                "tsk-01",
                profile=profile,
                profile_hash=profile_hash,
                base_commit=base_commit,
                gate_cmd=f'{sys.executable} -c "print(\'ok\')"',
                verification_mode="AI_WATCHDOG",
                include_manual_auto=True,
                include_ceo_ac=False,
            ),
            encoding="utf-8",
        )
        self.assertEqual(_run_cli("approve", str(task_dir), "--yes").returncode, 0)
        (project / "src").mkdir(exist_ok=True)
        (project / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
        (task_dir / "ExecutionReport-A01.md").write_text(
            _make_report("tsk-01", planned_writes=["CREATE `src/`"], ac_ids=["AC-01", "AC-02"]),
            encoding="utf-8",
        )

        res = _run_cli("verify", str(task_dir), "--json")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        payload = json.loads(res.stdout)
        self.assertEqual(payload["verdict"], "PASS WITH WARNINGS")
        self.assertEqual(payload["verification_mode"], "AI_WATCHDOG")

        acc_text = (task_dir / "Acceptance.md").read_text(encoding="utf-8")
        self.assertIn("Status: PENDING_WATCHDOG", acc_text)

        board = (project / "AgentContext" / "ProjectBoard.md").read_text(encoding="utf-8")
        self.assertIn("WATCHDOG_AUDIT", board)

        # Direct CEO accept must be blocked while Semantic Audit is PENDING_WATCHDOG!
        blocked_acc = _run_cli("accept", str(task_dir), "--decision", "ACCEPT", "--yes", "--json")
        self.assertEqual(blocked_acc.returncode, 1)

    def test_verify_strips_ansi_smart_summary_and_preserves_backticks(self) -> None:
        from workflow_kit.verify import _format_cmd_cell, _summarize_output

        # ANSI escape codes from Vitest/Vite must be stripped and real summary line picked
        vitest_out = (
            "\x1b[32m Test Files  3 passed (3)\x1b[39m\n"
            "\x1b[32m      Tests  20 passed (20)\x1b[39m\n"
            "\x1b[2m   Duration  3.69s (transform 255ms)\x1b[22m\n"
        )
        summary = _summarize_output(vitest_out, "", 0)
        self.assertNotIn("\x1b", summary)
        self.assertIn("Tests 20 passed (20)", summary)

        # Very long command must keep closing backtick intact after truncation
        long_cmd = "uv run python -c \"" + ("x = 1; " * 40) + "print('ok')\""
        cell = _format_cmd_cell(long_cmd, 120)
        self.assertTrue(cell.startswith("`") and cell.endswith("`"), cell)
        self.assertIn("...", cell)


if __name__ == "__main__":
    unittest.main()
