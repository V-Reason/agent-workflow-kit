"""Structural checks for the v5.0 four-domain layout, 7 skills, and AGENTS.md limits."""

from __future__ import annotations

import json
import re
import subprocess
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent

EXPECTED_SKILLS = {
    "game-systems-designer",
    "planner-orchestrator",
    "secretary-router",
    "software-architect",
    "unity2d-architect",
    "watchdog-inspector",
    "worker-engine",
}
ADVISOR_SKILLS = {
    "game-systems-designer",
    "software-architect",
    "unity2d-architect",
}
FORBIDDEN_OLD_TERMS = (
    "exec" + "utor-engine",
    "engineering-" + "verifier",
    "failure-" + "retrospector",
    "验" + "证员",
    "复" + "盘员",
)


class SkillLayoutTests(unittest.TestCase):
    def test_exact_seven_orthogonal_skills_exist(self) -> None:
        skill_dirs = {path.name for path in (_ROOT / "skills").iterdir() if path.is_dir()}
        self.assertEqual(skill_dirs, EXPECTED_SKILLS)
        self.assertFalse((_ROOT / "skills" / "task-brief-writer").exists())
        for name in EXPECTED_SKILLS:
            skill = _ROOT / "skills" / name / "SKILL.md"
            self.assertTrue(skill.is_file(), skill)
            text = skill.read_text(encoding="utf-8")
            match = re.search(r"^name:\s*([a-z0-9-]+)\s*$", text, re.MULTILINE)
            self.assertIsNotNone(match, skill)
            self.assertEqual(match.group(1), name)

    def test_all_expected_skills_are_git_tracked(self) -> None:
        result = subprocess.run(
            ["git", "ls-files", "skills/*/SKILL.md"],
            cwd=_ROOT,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        # Filter to existing files so uncommitted working-tree deletion of obsolete skills passes.
        tracked = {
            line.strip().replace("\\", "/")
            for line in result.stdout.splitlines()
            if line.strip() and (_ROOT / line.strip()).is_file()
        }
        expected = {f"skills/{name}/SKILL.md" for name in EXPECTED_SKILLS}
        self.assertEqual(tracked, expected)

    def test_advisors_are_planning_only(self) -> None:
        for name in ADVISOR_SKILLS:
            text = (_ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("规划期只读顾问", text, name)
            self.assertIn("施工期", text, name)
            self.assertNotIn("全栈" + "闭环", text, name)
            self.assertNotIn("下场" + "写", text, name)

    def test_worker_and_watchdog_declare_minimal_read_allowlists(self) -> None:
        worker_text = (_ROOT / "skills" / "worker-engine" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("禁读", worker_text)
        self.assertIn("Workflow/Metrics.md", worker_text)
        self.assertIn("DecisionLog.md", worker_text)
        watchdog_text = (_ROOT / "skills" / "watchdog-inspector" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("最小读取白名单", watchdog_text)
        self.assertIn("免重跑", watchdog_text)

    def test_core_roles_forbid_cross_role_subagents(self) -> None:
        for name in (
            "secretary-router",
            "planner-orchestrator",
            "worker-engine",
            "watchdog-inspector",
        ):
            text = (_ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("子 Agent", text, name)

    def test_old_role_terms_are_absent_from_skills(self) -> None:
        combined = "\n".join(
            path.read_text(encoding="utf-8")
            for path in (_ROOT / "skills").glob("*/SKILL.md")
        ).lower()
        for term in FORBIDDEN_OLD_TERMS:
            self.assertNotIn(term.lower(), combined)


class AgentsConstitutionTests(unittest.TestCase):
    def test_agents_md_under_100_lines_and_vendor_neutral(self) -> None:
        for path in (
            _ROOT / "AGENTS.md",
            _ROOT / "profiles" / "core" / "blocks" / "AGENTS.md",
        ):
            text = path.read_text(encoding="utf-8")
            line_count = len(text.splitlines())
            self.assertLessEqual(line_count, 100, f"{path} has {line_count} lines (>100)")
            self.assertIn("子 Agent", text, f"{path} must forbid cross-role subagents")
            lowered = text.lower()
            for vendor in ("deepseek", "gemini 4", "hydrogen", "carbon"):
                self.assertNotIn(vendor, lowered, f"Vendor token {vendor!r} found in {path}")


class UnityAssemblyTests(unittest.TestCase):
    def test_editor_tools_only_reference_core(self) -> None:
        path = (
            _ROOT
            / "templates"
            / "unity2d"
            / "Assets"
            / "Scripts"
            / "Editor"
            / "Editor.asmdef"
        )
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["name"], "GAMEDEV.EditorTools")
        self.assertEqual(data["references"], ["GAMEDEV.Core"])
        self.assertEqual(data["includePlatforms"], ["Editor"])

    def test_workflow_audit_checks_v50_assembly_files(self) -> None:
        path = (
            _ROOT
            / "profiles"
            / "unity2d"
            / "files"
            / "Assets"
            / "AgentWorkflow"
            / "Editor"
            / "WorkflowAuditWindow.cs"
        )
        text = path.read_text(encoding="utf-8")
        self.assertIn("Tools/Agent Workflow/Workflow Audit", text)
        self.assertIn("FAIL=0", text)
        self.assertIn("AgentContext/ProjectBoard.md", text)
        self.assertIn("AgentContext/Workflow/WorkflowLock.toml", text)
        self.assertIn("AgentContext/Knowledge/BuildAndTest.md", text)
        self.assertIn("scripts/workflow_kit/verify.py", text)
        self.assertIn("skillCount != 7", text)

    def test_brief_template_has_no_python_toolchain_residue_and_under_40_lines(self) -> None:
        path = (
            _ROOT
            / "profiles"
            / "core"
            / "files"
            / "AgentContext"
            / "Tasks"
            / "Templates"
            / "TaskBrief.md"
        )
        text = path.read_text(encoding="utf-8")
        self.assertLessEqual(len(text.splitlines()), 40)
        for term in ("Python", "uv ", "ruff", "mypy", "pytest"):
            self.assertNotIn(term, text)


class TemplateHygieneTests(unittest.TestCase):
    def test_root_and_templates_ignore_context_copies(self) -> None:
        roots = [
            _ROOT / ".gitignore",
            _ROOT / "profiles" / "core" / "blocks" / "gitignore.txt",
        ]
        for path in roots:
            text = path.read_text(encoding="utf-8")
            self.assertIn("AgentContext/Tasks/**/FeedDrop/", text)
            self.assertIn("AgentContext/Tasks/**/NeedFiles/", text)

    def test_python_tooling_excludes_ai_context(self) -> None:
        text = (_ROOT / "templates" / "software-py" / "pyproject.toml").read_text(
            encoding="utf-8"
        )
        self.assertIn('extend-exclude = ["AgentContext"]', text)
        self.assertIn('norecursedirs = [".*", "AgentContext", "build", "dist"]', text)
        self.assertIn('exclude = ["^AgentContext/"]', text)

    def test_four_domain_templates_exist_and_obsolete_removed(self) -> None:
        base = _ROOT / "profiles" / "core" / "files" / "AgentContext"
        self.assertTrue((base / "ProjectBoard.md").is_file())
        self.assertTrue((base / "Workflow" / "RoleModelPolicy.md").is_file())
        self.assertTrue((base / "Workflow" / "Metrics.md").is_file())
        for name in (
            "Architecture.md",
            "ModuleMap.md",
            "BuildAndTest.md",
            "Dependencies.md",
            "DecisionLog.md",
            "KnownIssues.md",
        ):
            self.assertTrue((base / "Knowledge" / name).is_file(), name)

        for removed in (
            "AgentReadme.md",
            "CodingStandards.md",
            "ProjectOverview.md",
            "Tasks/Templates/00-ContextManifest.md",
            "Tasks/Templates/ContextUpdateProposal.md",
        ):
            self.assertFalse((base / removed).exists(), f"Obsolete file should be removed: {removed}")

        self.assertTrue((base / "Tasks" / "Templates" / "ReconReport.md").is_file())
        self.assertFalse((_ROOT / "templates" / "software-py" / "AI_Context").exists())
        self.assertFalse((_ROOT / "templates" / "unity2d" / "AI_Context").exists())

    def test_templates_expose_v50_contract_fields(self) -> None:
        task_templates = (
            _ROOT / "profiles" / "core" / "files" / "AgentContext" / "Tasks" / "Templates"
        )
        plan = (task_templates / "Plan-v01.md").read_text(encoding="utf-8")
        approval = (task_templates / "ApprovalRecord.md").read_text(encoding="utf-8")
        acceptance = (task_templates / "Acceptance.md").read_text(encoding="utf-8")
        execution = (task_templates / "ExecutionReport-A01.md").read_text(encoding="utf-8")
        for value in (
            "Workflow Version: v5.0",
            "Verification Mode: MACHINE_GATE",
            "Core Code Blueprint: CONTRACT_ONLY",
            "5. Acceptance & Gate Matrix",
            "Write Boundaries",
            "WORKER_AUTOMATABLE",
        ):
            self.assertIn(value, plan)
        self.assertIn("Approved Write Boundaries", approval)
        self.assertIn("Verification Mode", approval)
        self.assertIn("Computer-Use Authorization", approval)
        self.assertIn("Machine Gate Results", acceptance)
        self.assertIn("Semantic Audit (L2 Watchdog)", acceptance)
        self.assertIn("Unplanned Change Review", acceptance)
        self.assertIn("2. Gate & AC Evidence", execution)
        self.assertIn("Computer-Use Used", execution)

    def test_core_task_templates_are_language_neutral(self) -> None:
        task_templates = (
            _ROOT / "profiles" / "core" / "files" / "AgentContext" / "Tasks" / "Templates"
        )
        combined = "\n".join(
            path.read_text(encoding="utf-8") for path in task_templates.glob("*.md")
        )
        for term in ("Python 3.12", "src/app", "pytest", "GAMEDEV"):
            self.assertNotIn(term, combined)


class ConsistencyTests(unittest.TestCase):
    def _text_files(self) -> list[Path]:
        excluded = {".git", ".venv", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
        suffixes = {".md", ".py", ".toml", ".yml", ".yaml", ".txt", ".cs"}
        files: list[Path] = []
        for path in _ROOT.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in suffixes:
                continue
            if any(part in excluded for part in path.parts):
                continue
            if path in {_ROOT / "docs" / "DesignCharter.md", _ROOT / "docs" / "PendingUpdates.md"}:
                continue
            files.append(path)
        return files

    def test_old_workflow_terms_are_absent(self) -> None:
        banned = [
            "exec" + "utor-engine",
            "engineering-" + "verifier",
            "failure-" + "retrospector",
            "验" + "证员",
            "复" + "盘员",
            "CONTEXT_" + "PACKET",
            "A/" + "B/" + "C",
            "全栈" + "闭环",
            "下场" + "写",
        ]
        for path in self._text_files():
            text = path.read_text(encoding="utf-8", errors="replace").lower()
            for term in banned:
                self.assertNotIn(term.lower(), text, f"{term} in {path}")

    def test_relative_markdown_links_resolve(self) -> None:
        pattern = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
        for path in self._text_files():
            if path.suffix.lower() != ".md":
                continue
            text = path.read_text(encoding="utf-8")
            for target in pattern.findall(text):
                if target.startswith(("http://", "https://", "#", "mailto:")):
                    continue
                resolved = (path.parent / target).resolve()
                self.assertTrue(resolved.exists(), f"Broken link {target} in {path}")


if __name__ == "__main__":
    unittest.main()
