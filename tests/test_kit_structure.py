"""Structural checks for the v4.0 role and template layout."""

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
    "task-brief-writer",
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
    def test_exact_eight_orthogonal_skills_exist(self) -> None:
        skill_dirs = {path.name for path in (_ROOT / "skills").iterdir() if path.is_dir()}
        self.assertEqual(skill_dirs, EXPECTED_SKILLS)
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
        tracked = {
            line.strip().replace("\\", "/")
            for line in result.stdout.splitlines()
            if line.strip()
        }
        expected = {
            f"skills/{name}/SKILL.md"
            for name in EXPECTED_SKILLS
        }
        self.assertEqual(tracked, expected)

    def test_advisors_are_planning_only(self) -> None:
        for name in ADVISOR_SKILLS:
            text = (_ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("规划期只读顾问", text, name)
            self.assertIn("施工期", text, name)
            self.assertNotIn("全栈" + "闭环", text, name)
            self.assertNotIn("下场" + "写", text, name)

    def test_old_role_terms_are_absent_from_skills(self) -> None:
        combined = "\n".join(
            path.read_text(encoding="utf-8")
            for path in (_ROOT / "skills").glob("*/SKILL.md")
        ).lower()
        for term in FORBIDDEN_OLD_TERMS:
            self.assertNotIn(term.lower(), combined)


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

    def test_workflow_audit_checks_v40_assembly_files(self) -> None:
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
        self.assertIn("AgentContext/WorkflowLock.toml", text)
        self.assertIn("scripts/workflow-cli.py", text)
        self.assertIn(".agents/skills/worker-engine/SKILL.md", text)

    def test_unity_brief_has_no_python_toolchain_residue(self) -> None:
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

    def test_project_boards_and_manifest_templates_exist(self) -> None:
        base = _ROOT / "profiles" / "core" / "files" / "AgentContext"
        self.assertTrue((base / "ProjectBoard.md").is_file())
        self.assertTrue(
            (base / "Tasks" / "Templates" / "00-ContextManifest.md").is_file()
        )
        self.assertTrue((base / "Tasks" / "Templates" / "ReconReport.md").is_file())
        self.assertTrue(
            (base / "Tasks" / "Templates" / "ContextUpdateProposal.md").is_file()
        )
        self.assertFalse(
            (
                base
                / "Tasks"
                / "Templates"
                / ("CONTEXT_" + "PACKET_v01.md")
            ).exists()
        )
        self.assertFalse((_ROOT / "templates" / "software-py" / "AI_Context").exists())
        self.assertFalse((_ROOT / "templates" / "unity2d" / "AI_Context").exists())

    def test_templates_expose_v40_contract_fields(self) -> None:
        task_templates = (
            _ROOT / "profiles" / "core" / "files" / "AgentContext" / "Tasks" / "Templates"
        )
        plan = (task_templates / "Plan-v01.md").read_text(encoding="utf-8")
        approval = (task_templates / "ApprovalRecord.md").read_text(
            encoding="utf-8"
        )
        acceptance = (task_templates / "Acceptance.md").read_text(
            encoding="utf-8"
        )
        execution = (task_templates / "ExecutionReport-A01.md").read_text(
            encoding="utf-8"
        )
        manifest = (task_templates / "00-ContextManifest.md").read_text(
            encoding="utf-8"
        )
        for value in (
            "Workflow Version: v4.0",
            "Write Boundaries",
            "WORKER_AUTOMATABLE",
        ):
            self.assertIn(value, plan)
        self.assertIn("Approved Write Boundaries", approval)
        self.assertIn("Computer-Use Authorization", approval)
        self.assertIn("Unplanned Change Review", acceptance)
        self.assertIn("Computer-Use Used", execution)
        self.assertIn("NeedFiles Round Index", manifest)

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
            if path == _ROOT / "docs" / "DesignCharter.md":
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
