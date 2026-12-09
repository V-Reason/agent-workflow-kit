"""End-to-end tests for the v5.0 project workflow assembler."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_WORKFLOW = _ROOT / "scripts" / "workflow-cli.py"


def _run(
    *args: str,
    cwd: Path | None = None,
    stdin: str | None = None,
) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, str(_WORKFLOW), *args],
        cwd=cwd or _ROOT,
        text=True,
        encoding="utf-8",
        capture_output=True,
        env=environment,
        input=stdin,
        check=False,
    )


class WorkflowCreateTests(unittest.TestCase):
    def test_interactive_wizard_creates_generic_project(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "wizard"
            result = _run(
                stdin=(
                    "/wizard\n"
                    "1\n"
                    f"{project}\n"
                    "Wizard Project\n"
                    "1\n"
                    "n\n"
                    "y\n"
                    "y\n"
                    "/quit\n"
                )
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue((project / "AgentContext" / "Workflow" / "WorkflowLock.toml").is_file())

    def test_create_generic_project_installs_complete_workflow(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "demo"
            result = _run(
                "create",
                str(project),
                "--layers",
                "core,generic",
                "--name",
                "Demo Project",
                "--yes",
                "--json",
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "ok")
            self.assertEqual(payload["project"], str(project.resolve()))
            self.assertTrue((project / "AGENTS.md").is_file())
            self.assertTrue((project / "AgentContext" / "Workflow" / "WorkflowProfile.toml").is_file())
            self.assertTrue((project / "AgentContext" / "Workflow" / "WorkflowLock.toml").is_file())
            self.assertTrue((project / "scripts" / "workflow-cli.py").is_file())
            self.assertTrue((project / "scripts" / "workflow_kit" / "stage_context.py").is_file())
            self.assertTrue((project / "scripts" / "workflow_kit" / "validate_handover.py").is_file())
            self.assertFalse((project / "scripts" / "workflow.py").exists())
            self.assertFalse((project / "scripts" / "stage_context.py").exists())
            self.assertFalse((project / "scripts" / "validate_handover.py").exists())
            self.assertTrue(
                (project / ".agents" / "skills" / "worker-engine" / "SKILL.md").is_file()
            )
            self.assertIn(
                'name = "Demo Project"',
                (project / "AgentContext" / "Workflow" / "WorkflowProfile.toml").read_text(
                    encoding="utf-8"
                ),
            )
            for source in [
                _ROOT / "scripts" / "workflow-cli.py",
                *_ROOT.glob("scripts/workflow_kit/*.py"),
            ]:
                relative = source.relative_to(_ROOT)
                self.assertEqual(
                    (project / relative).read_bytes(),
                    source.read_bytes(),
                    relative,
                )
            generated_context = "\n".join(
                path.read_text(encoding="utf-8", errors="replace")
                for path in (project / "AgentContext").glob("*.md")
            )
            self.assertNotIn("{{", generated_context)

    def test_create_preview_cancel_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "cancelled"
            result = _run(
                "create",
                str(project),
                "--layers",
                "core,generic",
                "--name",
                "Cancelled",
                stdin="n\n",
            )
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertFalse(project.exists())

    def test_create_dry_run_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "dry-run"
            result = _run(
                "create",
                str(project),
                "--layers",
                "core,generic",
                "--dry-run",
                "--json",
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "dry-run")
            self.assertFalse(project.exists())

    def test_json_preview_requires_noninteractive_choice(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "json-preview"
            result = _run(
                "create",
                str(project),
                "--layers",
                "core,generic",
                "--json",
            )
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertIn("--yes", json.loads(result.stdout)["error"])
            self.assertFalse(project.exists())

    def test_create_python_starter_installs_optional_code_skeleton(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "python"
            result = _run(
                "create",
                str(project),
                "--layers",
                "core,generic,python,python-starter",
                "--name",
                "Python Starter",
                "--yes",
                "--json",
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue((project / "pyproject.toml").is_file())
            self.assertTrue((project / "src" / "app" / "domain" / "models.py").is_file())
            self.assertTrue((project / "tests" / "unit" / "test_models.py").is_file())
            doctor = _run("doctor", str(project), "--json")
            self.assertEqual(doctor.returncode, 0, doctor.stdout + doctor.stderr)

    def test_wizard_can_disable_git_track_workflow(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "wizard-untracked"
            result = _run(
                stdin=(
                    "/wizard\n"
                    "1\n"
                    f"{project}\n"
                    "Untracked Wizard\n"
                    "1\n"
                    "y\n"
                    "n\n"
                    "y\n"
                    "/quit\n"
                )
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            gitignore = (project / ".gitignore").read_text(encoding="utf-8")
            self.assertIn("core:git-ignore-workflow", gitignore)
            self.assertIn("/AgentContext/", gitignore)
            self.assertIn(
                "git_track_workflow = false",
                (project / "AgentContext" / "Workflow" / "WorkflowProfile.toml").read_text(
                    encoding="utf-8"
                ),
            )


class WorkflowAttachTests(unittest.TestCase):
    def _attach_generic(self, project: Path) -> subprocess.CompletedProcess[str]:
        return _run(
            "attach",
            str(project),
            "--layers",
            "core,generic",
            "--name",
            "Existing Project",
            "--yes",
            "--json",
        )

    def test_attach_preserves_existing_files_and_context(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "existing"
            project.mkdir()
            (project / "AGENTS.md").write_text("# Existing Rules\n\nKeep me.\n", encoding="utf-8")
            (project / "README.md").write_text("# Existing README\n", encoding="utf-8")
            context = project / "AgentContext"
            context.mkdir()
            (context / "ProjectBoard.md").write_text(
                "# User Board\n\nDo not replace.\n", encoding="utf-8"
            )

            result = self._attach_generic(project)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            agents = (project / "AGENTS.md").read_text(encoding="utf-8")
            readme = (project / "README.md").read_text(encoding="utf-8")
            board = (context / "ProjectBoard.md").read_text(encoding="utf-8")
            self.assertIn("# Existing Rules", agents)
            self.assertIn("AGENT_WORKFLOW_KIT:core", agents)
            self.assertIn("AGENT_WORKFLOW_KIT:generic", readme)
            self.assertIn("# Existing README", readme)
            self.assertEqual(board, "# User Board\n\nDo not replace.\n")

    def test_attach_twice_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "repeat"
            project.mkdir()
            first = self._attach_generic(project)
            self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
            before = {
                path.relative_to(project).as_posix(): path.read_bytes()
                for path in project.rglob("*")
                if path.is_file()
            }

            second = self._attach_generic(project)
            self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
            after = {
                path.relative_to(project).as_posix(): path.read_bytes()
                for path in project.rglob("*")
                if path.is_file()
            }
            self.assertEqual(before, after)

    def test_attach_rejects_dirty_git_without_allow_dirty(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "dirty"
            project.mkdir()
            subprocess.run(["git", "init", "-b", "main"], cwd=project, check=True, capture_output=True)
            (project / "user.txt").write_text("dirty\n", encoding="utf-8")
            result = self._attach_generic(project)
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertFalse((project / "AGENTS.md").exists())

    def test_attach_rejects_starter_layers(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "starter"
            project.mkdir()
            result = _run(
                "attach",
                str(project),
                "--layers",
                "core,generic,python,python-starter",
                "--yes",
                "--json",
            )
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertIn("只允许 create", json.loads(result.stdout)["error"])
            self.assertFalse((project / "AGENTS.md").exists())

    def test_repeat_attach_preserves_existing_variables(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "vars"
            project.mkdir()
            first = _run(
                "attach",
                str(project),
                "--layers",
                "core,generic",
                "--name",
                "Var Project",
                "--variable",
                "owner=alice",
                "--yes",
                "--json",
            )
            self.assertEqual(first.returncode, 0, first.stdout + first.stderr)

            second = _run(
                "attach",
                str(project),
                "--layers",
                "core,generic",
                "--name",
                "Var Project",
                "--yes",
                "--json",
            )
            self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
            profile_text = (project / "AgentContext" / "Workflow" / "WorkflowProfile.toml").read_text(
                encoding="utf-8"
            )
            self.assertIn('owner = "alice"', profile_text)

    def test_attach_add_layers_incrementally_and_rejects_starter(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "incremental"
            project.mkdir()
            created = _run(
                "create",
                str(project),
                "--layers",
                "core,generic",
                "--name",
                "Incremental",
                "--yes",
                "--json",
            )
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)
            (project / "pyproject.toml").write_text('[project]\nname = "inc"\n', encoding="utf-8")

            rejected = _run(
                "attach",
                str(project),
                "--add-layers",
                "python-starter",
                "--yes",
                "--json",
            )
            self.assertEqual(rejected.returncode, 2, rejected.stdout + rejected.stderr)
            self.assertIn("create_only", json.loads(rejected.stdout)["error"])

            added = _run(
                "attach",
                str(project),
                "--add-layers",
                "python",
                "--yes",
                "--json",
            )
            self.assertEqual(added.returncode, 0, added.stdout + added.stderr)
            agents = (project / "AGENTS.md").read_text(encoding="utf-8")
            self.assertIn("AGENT_WORKFLOW_KIT:python", agents)
            profile_text = (project / "AgentContext" / "Workflow" / "WorkflowProfile.toml").read_text(
                encoding="utf-8"
            )
            self.assertIn('"python"', profile_text)


class WorkflowUnityTests(unittest.TestCase):
    def _make_unity(self, root: Path, *, include_test_framework: bool = True) -> None:
        (root / "Assets").mkdir(parents=True)
        (root / "ProjectSettings").mkdir()
        (root / "Packages").mkdir()
        (root / "ProjectSettings" / "ProjectVersion.txt").write_text(
            "m_EditorVersion: 2022.3.60f1\n", encoding="utf-8"
        )
        dependencies = (
            {"com.unity.test-framework": "1.1.33"}
            if include_test_framework
            else {"com.unity.2d.sprite": "1.0.0"}
        )
        (root / "Packages" / "manifest.json").write_text(
            json.dumps({"dependencies": dependencies}, indent=2) + "\n",
            encoding="utf-8",
        )

    def test_attach_existing_unity_installs_workflow_without_starter_code(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "unity"
            project.mkdir()
            self._make_unity(project)
            result = _run(
                "attach",
                str(project),
                "--layers",
                "core,generic,unity2d",
                "--name",
                "Unity Existing",
                "--yes",
                "--json",
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue(
                (project / "Assets" / "AgentWorkflow" / "Editor" / "WorkflowAuditWindow.cs").is_file()
            )
            self.assertFalse((project / "Assets" / "Scripts" / "Core" / "GameBootstrap.cs").exists())

    def test_invalid_unity_project_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "not-unity"
            (project / "Assets").mkdir(parents=True)
            result = _run(
                "attach",
                str(project),
                "--layers",
                "core,generic,unity2d",
                "--yes",
                "--json",
            )
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertFalse((project / "AGENTS.md").exists())

    def test_protected_manifest_change_blocks_without_acceptance(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "unity-protected"
            project.mkdir()
            self._make_unity(project, include_test_framework=False)
            result = _run(
                "attach",
                str(project),
                "--layers",
                "core,generic,unity2d",
                "--yes",
                "--json",
            )
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertFalse((project / "AGENTS.md").exists())
            self.assertTrue((project / "AgentContext" / "Workflow" / "WorkflowConflicts.md").is_file())

    def test_attach_rejects_unity_starter_with_create_hint(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "unity-starter-attach"
            project.mkdir()
            self._make_unity(project)
            result = _run(
                "attach",
                str(project),
                "--layers",
                "core,generic,unity2d,unity2d-starter",
                "--yes",
                "--json",
            )
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertIn("workflow-cli.py create", json.loads(result.stdout)["error"])

    def test_wizard_create_empty_unity_prompts_for_protected_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "unity-wizard"
            project.mkdir()
            self._make_unity(project, include_test_framework=False)
            result = _run(
                stdin=(
                    "/wizard\n"
                    "1\n"
                    f"{project}\n"
                    "Unity Wizard\n"
                    "3\n"
                    "n\n"
                    "n\n"
                    "y\n"
                    "y\n"
                    "y\n"
                    "/quit\n"
                )
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            manifest = json.loads(
                (project / "Packages" / "manifest.json").read_text(encoding="utf-8")
            )
            self.assertIn("com.unity.test-framework", manifest["dependencies"])
            self.assertTrue(
                (project / "Assets" / "Scripts" / "Core" / "GameBootstrap.cs").is_file()
            )

    def test_unity_create_with_git_lfs_writes_gitattributes_and_toggles_off(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "unity-lfs"
            project.mkdir()
            self._make_unity(project)
            created = _run(
                "create",
                str(project),
                "--layers",
                "core,generic,unity2d,unity2d-starter",
                "--git-init",
                "--git-lfs",
                "--yes",
                "--json",
            )
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)
            payload = json.loads(created.stdout)
            self.assertTrue(payload["git_lfs"])

            attrs = (project / ".gitattributes").read_text(encoding="utf-8")
            self.assertIn("unity2d:git-lfs", attrs)
            self.assertIn("*.png filter=lfs diff=lfs merge=lfs -text", attrs)
            self.assertIn("*.cs text eol=lf", attrs)
            self.assertIn(
                "git_lfs = true",
                (project / "AgentContext" / "Workflow" / "WorkflowProfile.toml").read_text(
                    encoding="utf-8"
                ),
            )

            doctor = _run("doctor", str(project), "--json")
            self.assertEqual(doctor.returncode, 0, doctor.stdout + doctor.stderr)
            sync_check = _run("sync", str(project), "--check", "--json")
            self.assertEqual(sync_check.returncode, 0, sync_check.stdout + sync_check.stderr)
            self.assertEqual(json.loads(sync_check.stdout)["changes"], [])

            toggled = _run(
                "attach",
                str(project),
                "--no-git-lfs",
                "--allow-dirty",
                "--yes",
                "--json",
            )
            self.assertEqual(toggled.returncode, 0, toggled.stdout + toggled.stderr)
            self.assertFalse(json.loads(toggled.stdout)["git_lfs"])
            attrs_after = (project / ".gitattributes").read_text(encoding="utf-8")
            self.assertNotIn("unity2d:git-lfs", attrs_after)
            self.assertNotIn("filter=lfs", attrs_after)
            self.assertIn("*.cs text eol=lf", attrs_after)

    def test_git_lfs_rejects_non_unity_project(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "non-unity-lfs"
            result = _run(
                "create",
                str(project),
                "--layers",
                "core,generic",
                "--git-lfs",
                "--yes",
                "--json",
            )
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertIn("unity2d", json.loads(result.stdout)["error"])

    def test_wizard_unity_enables_git_lfs(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "unity-wizard-lfs"
            project.mkdir()
            self._make_unity(project)
            result = _run(
                stdin=(
                    "/wizard\n"
                    "1\n"
                    f"{project}\n"
                    "Unity LFS Wizard\n"
                    "3\n"
                    "y\n"
                    "y\n"
                    "y\n"
                    "y\n"
                    "/quit\n"
                )
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            attrs = (project / ".gitattributes").read_text(encoding="utf-8")
            self.assertIn("*.png filter=lfs diff=lfs merge=lfs -text", attrs)
            self.assertIn(
                "git_lfs = true",
                (project / "AgentContext" / "Workflow" / "WorkflowProfile.toml").read_text(
                    encoding="utf-8"
                ),
            )

    def test_unity_no_git_track_workflow_ignores_agent_workflow_assets_only(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "unity-untracked"
            project.mkdir()
            self._make_unity(project)
            created = _run(
                "create",
                str(project),
                "--layers",
                "core,generic,unity2d,unity2d-starter",
                "--no-git-track-workflow",
                "--git-init",
                "--yes",
                "--json",
            )
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)
            gitignore = (project / ".gitignore").read_text(encoding="utf-8")
            self.assertIn("/Assets/AgentWorkflow/", gitignore)
            self.assertIn("/Assets/AgentWorkflow.meta", gitignore)

            git_status = subprocess.run(
                ["git", "-C", str(project), "status", "--porcelain", "-uall"],
                text=True,
                encoding="utf-8",
                capture_output=True,
                check=True,
            )
            untracked = git_status.stdout
            self.assertNotIn("Assets/AgentWorkflow/", untracked)
            self.assertNotIn("AgentContext/", untracked)
            self.assertIn("Assets/Scripts/Core/GameBootstrap.cs", untracked)


class WorkflowStatusAndSyncTests(unittest.TestCase):
    def _create_custom_kit(self, root: Path) -> Path:
        profile = root / "team-doc"
        (profile / "files").mkdir(parents=True)
        (profile / "profile.toml").write_text(
            "\n".join(
                [
                    "schema_version = 1",
                    'id = "team-doc"',
                    'version = "1.0.0"',
                    'display_name = "Team Doc"',
                    'description = "team file"',
                    'requires = ["core"]',
                    "conflicts = []",
                    "required_paths = []",
                    "recommended_gates = []",
                    "[detection]",
                    "all_paths = []",
                    "any_paths = []",
                    "[[actions]]",
                    'type = "copy_file"',
                    'source = "files/team.txt"',
                    'target = "TEAM.txt"',
                    'ownership = "KIT_OWNED"',
                    "",
                ]
            ),
            encoding="utf-8",
        )
        (profile / "files" / "team.txt").write_text("v1\n", encoding="utf-8")
        return profile

    def test_status_and_doctor_detect_managed_file_tamper(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "project"
            created = _run(
                "create",
                str(project),
                "--layers",
                "core,generic",
                "--yes",
                "--json",
            )
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)

            status = _run("status", str(project), "--json")
            self.assertEqual(status.returncode, 0, status.stdout + status.stderr)
            self.assertEqual(json.loads(status.stdout)["status"], "ok")
            doctor = _run("doctor", str(project), "--json")
            self.assertEqual(doctor.returncode, 0, doctor.stdout + doctor.stderr)

            (project / "scripts" / "workflow_kit" / "stage_context.py").write_text(
                "# tampered\n", encoding="utf-8"
            )
            status = _run("status", str(project), "--json")
            self.assertEqual(status.returncode, 1, status.stdout + status.stderr)
            self.assertEqual(json.loads(status.stdout)["status"], "drifted")
            doctor = _run("doctor", str(project), "--json")
            self.assertEqual(doctor.returncode, 1, doctor.stdout + doctor.stderr)

    def test_status_on_unassembled_project_returns_json_error(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp)
            result = _run("status", str(project), "--json")
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "error")
            self.assertNotIn("Traceback", result.stderr)

    def test_sync_check_and_apply_update_custom_kit_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            custom_root = Path(temp) / "custom"
            profile = self._create_custom_kit(custom_root)
            project = Path(temp) / "project"
            created = _run(
                "create",
                str(project),
                "--layers",
                "core,generic,team-doc",
                "--profile-root",
                str(custom_root),
                "--yes",
                "--json",
            )
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)
            self.assertEqual((project / "TEAM.txt").read_text(encoding="utf-8"), "v1\n")

            (profile / "files" / "team.txt").write_text("v2\n", encoding="utf-8")
            check = _run(
                "sync",
                str(project),
                "--from",
                str(_ROOT),
                "--profile-root",
                str(custom_root),
                "--check",
                "--json",
            )
            self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
            self.assertIn("TEAM.txt", json.loads(check.stdout)["changes"])
            self.assertEqual((project / "TEAM.txt").read_text(encoding="utf-8"), "v1\n")

            apply = _run(
                "sync",
                str(project),
                "--from",
                str(_ROOT),
                "--profile-root",
                str(custom_root),
                "--apply",
                "--json",
            )
            self.assertEqual(apply.returncode, 0, apply.stdout + apply.stderr)
            self.assertEqual((project / "TEAM.txt").read_text(encoding="utf-8"), "v2\n")

    def test_sync_blocks_user_modified_managed_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            custom_root = Path(temp) / "custom"
            profile = self._create_custom_kit(custom_root)
            project = Path(temp) / "project"
            created = _run(
                "create",
                str(project),
                "--layers",
                "core,generic,team-doc",
                "--profile-root",
                str(custom_root),
                "--yes",
                "--json",
            )
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)
            (project / "TEAM.txt").write_text("local edit\n", encoding="utf-8")
            (profile / "files" / "team.txt").write_text("v2\n", encoding="utf-8")

            result = _run(
                "sync",
                str(project),
                "--from",
                str(_ROOT),
                "--profile-root",
                str(custom_root),
                "--apply",
                "--json",
            )
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertEqual(
                (project / "TEAM.txt").read_text(encoding="utf-8"),
                "local edit\n",
            )
            self.assertTrue((project / "AgentContext" / "Workflow" / "WorkflowConflicts.md").is_file())

    def test_sync_updates_managed_block_without_touching_user_text(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            custom_root = Path(temp) / "custom"
            profile = custom_root / "team-block"
            (profile / "blocks").mkdir(parents=True)
            (profile / "profile.toml").write_text(
                "\n".join(
                    [
                        "schema_version = 1",
                        'id = "team-block"',
                        'version = "1.0.0"',
                        'display_name = "Team Block"',
                        'description = "managed block"',
                        'requires = ["core"]',
                        "conflicts = []",
                        "required_paths = []",
                        "recommended_gates = []",
                        "[detection]",
                        "all_paths = []",
                        "any_paths = []",
                        "[[actions]]",
                        'type = "managed_block"',
                        'source = "blocks/agents.md"',
                        'target = "AGENTS.md"',
                        'block_id = "team"',
                        "",
                    ]
                ),
                encoding="utf-8",
            )
            (profile / "blocks" / "agents.md").write_text(
                "## Team Rule\n\nVersion one.\n", encoding="utf-8"
            )
            project = Path(temp) / "project"
            created = _run(
                "create",
                str(project),
                "--layers",
                "core,generic,team-block",
                "--profile-root",
                str(custom_root),
                "--yes",
                "--json",
            )
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)
            agents_path = project / "AGENTS.md"
            agents_path.write_text(
                agents_path.read_text(encoding="utf-8") + "\nUSER OWNED TEXT\n",
                encoding="utf-8",
            )
            (profile / "blocks" / "agents.md").write_text(
                "## Team Rule\n\nVersion two.\n", encoding="utf-8"
            )

            result = _run(
                "sync",
                str(project),
                "--from",
                str(_ROOT),
                "--profile-root",
                str(custom_root),
                "--apply",
                "--json",
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            agents = agents_path.read_text(encoding="utf-8")
            self.assertIn("Version two.", agents)
            self.assertIn("USER OWNED TEXT", agents)

    def test_custom_profile_path_traversal_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            custom_root = Path(temp) / "custom"
            profile = custom_root / "escape"
            (profile / "files").mkdir(parents=True)
            (Path(temp) / "outside.txt").write_text("outside\n", encoding="utf-8")
            (profile / "profile.toml").write_text(
                "\n".join(
                    [
                        "schema_version = 1",
                        'id = "escape"',
                        'version = "1.0.0"',
                        'display_name = "Escape"',
                        'description = "bad path"',
                        'requires = ["core"]',
                        "conflicts = []",
                        "required_paths = []",
                        "recommended_gates = []",
                        "[detection]",
                        "all_paths = []",
                        "any_paths = []",
                        "[[actions]]",
                        'type = "copy_file"',
                        'source = "../outside.txt"',
                        'target = "ESCAPE.txt"',
                        'ownership = "SEEDED"',
                        "",
                    ]
                ),
                encoding="utf-8",
            )
            project = Path(temp) / "project"
            result = _run(
                "create",
                str(project),
                "--layers",
                "core,generic,escape",
                "--profile-root",
                str(custom_root),
                "--yes",
                "--json",
            )
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertFalse(project.exists())

    def test_custom_profile_required_path_is_enforced(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            custom_root = Path(temp) / "custom"
            profile = custom_root / "required"
            (profile / "files").mkdir(parents=True)
            (profile / "profile.toml").write_text(
                "\n".join(
                    [
                        "schema_version = 1",
                        'id = "required"',
                        'version = "1.0.0"',
                        'display_name = "Required"',
                        'description = "required path"',
                        'requires = ["core"]',
                        "conflicts = []",
                        'required_paths = ["MUST_EXIST.txt"]',
                        "recommended_gates = []",
                        "[detection]",
                        "all_paths = []",
                        "any_paths = []",
                        "",
                    ]
                ),
                encoding="utf-8",
            )
            project = Path(temp) / "project"
            result = _run(
                "create",
                str(project),
                "--layers",
                "core,generic,required",
                "--profile-root",
                str(custom_root),
                "--yes",
                "--json",
            )
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertFalse((project / "AGENTS.md").exists())

    def test_profile_init_and_validate(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            profile = Path(temp) / "profile"
            init = _run("profile", "init", str(profile), "--id", "team-stack", "--json")
            self.assertEqual(init.returncode, 0, init.stdout + init.stderr)
            validate = _run("profile", "validate", str(profile), "--json")
            self.assertEqual(validate.returncode, 0, validate.stdout + validate.stderr)
            self.assertEqual(json.loads(validate.stdout)["id"], "team-stack")

    def test_seeded_baseline_tracked_and_safe_update_with_flag(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            custom_root = Path(temp) / "custom"
            profile = custom_root / "team-seed"
            (profile / "files").mkdir(parents=True)
            (profile / "profile.toml").write_text(
                "\n".join(
                    [
                        "schema_version = 1",
                        'id = "team-seed"',
                        'version = "1.0.0"',
                        'display_name = "Team Seed"',
                        'description = "seeded files"',
                        'requires = ["core"]',
                        "conflicts = []",
                        "required_paths = []",
                        "recommended_gates = []",
                        "[detection]",
                        "all_paths = []",
                        "any_paths = []",
                        "[[actions]]",
                        'type = "copy_file"',
                        'source = "files/clean.txt"',
                        'target = "SEED_CLEAN.txt"',
                        'ownership = "SEEDED"',
                        "[[actions]]",
                        'type = "copy_file"',
                        'source = "files/custom.txt"',
                        'target = "SEED_CUSTOM.txt"',
                        'ownership = "SEEDED"',
                        "",
                    ]
                ),
                encoding="utf-8",
            )
            (profile / "files" / "clean.txt").write_text("clean v1\n", encoding="utf-8")
            (profile / "files" / "custom.txt").write_text("custom v1\n", encoding="utf-8")

            project = Path(temp) / "project"
            created = _run(
                "create",
                str(project),
                "--layers",
                "core,generic,team-seed",
                "--profile-root",
                str(custom_root),
                "--yes",
                "--json",
            )
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)
            lock_text = (project / "AgentContext" / "Workflow" / "WorkflowLock.toml").read_text(
                encoding="utf-8"
            )
            self.assertIn("[[seeded_files]]", lock_text)

            (project / "SEED_CUSTOM.txt").write_text("user customized\n", encoding="utf-8")
            status = _run("status", str(project), "--json")
            self.assertEqual(status.returncode, 0, status.stdout + status.stderr)
            status_payload = json.loads(status.stdout)
            self.assertEqual(status_payload["status"], "ok")
            self.assertEqual(status_payload["seeded_counts"]["customized"], 1)
            doctor = _run("doctor", str(project), "--json")
            self.assertEqual(doctor.returncode, 0, doctor.stdout + doctor.stderr)

            (profile / "files" / "clean.txt").write_text("clean v2\n", encoding="utf-8")
            (profile / "files" / "custom.txt").write_text("custom v2\n", encoding="utf-8")

            # Omit --from when invoked from kit repository; preview diff.
            check = _run(
                "sync",
                str(project),
                "--profile-root",
                str(custom_root),
                "--check",
                "--diff",
                "--json",
            )
            self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
            check_payload = json.loads(check.stdout)
            self.assertIn("SEED_CLEAN.txt", check_payload["seeded_updates"])
            self.assertIn("SEED_CUSTOM.txt", check_payload["seeded_diverged"])
            self.assertIn("SEED_CLEAN.txt", check_payload["seeded_diffs"])

            # Default sync --apply does NOT touch SEEDED files.
            apply_default = _run(
                "sync",
                str(project),
                "--profile-root",
                str(custom_root),
                "--apply",
                "--json",
            )
            self.assertEqual(apply_default.returncode, 0, apply_default.stdout + apply_default.stderr)
            self.assertEqual(
                (project / "SEED_CLEAN.txt").read_text(encoding="utf-8"),
                "clean v1\n",
            )

            # With --update-seeded, unmodified SEEDED updates cleanly while user-edited stays untouched.
            apply_seeded = _run(
                "sync",
                str(project),
                "--profile-root",
                str(custom_root),
                "--apply",
                "--update-seeded",
                "--json",
            )
            self.assertEqual(apply_seeded.returncode, 0, apply_seeded.stdout + apply_seeded.stderr)
            self.assertEqual(
                (project / "SEED_CLEAN.txt").read_text(encoding="utf-8"),
                "clean v2\n",
            )
            self.assertEqual(
                (project / "SEED_CUSTOM.txt").read_text(encoding="utf-8"),
                "user customized\n",
            )

    def test_sync_cleans_obsolete_unmodified_files_and_blocks_modified(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            custom_root = Path(temp) / "custom"
            profile = custom_root / "team-clean"
            (profile / "files").mkdir(parents=True)
            (profile / "blocks").mkdir(parents=True)
            (profile / "blocks" / "agents.md").write_text("Block v1\n", encoding="utf-8")
            (profile / "files" / "obsolete.txt").write_text("old kit file\n", encoding="utf-8")
            profile_toml = profile / "profile.toml"
            profile_toml.write_text(
                "\n".join(
                    [
                        "schema_version = 1",
                        'id = "team-clean"',
                        'version = "1.0.0"',
                        'display_name = "Team Clean"',
                        'description = "cleanup test"',
                        'requires = ["core"]',
                        "conflicts = []",
                        "required_paths = []",
                        "recommended_gates = []",
                        "[detection]",
                        "all_paths = []",
                        "any_paths = []",
                        "[[actions]]",
                        'type = "copy_file"',
                        'source = "files/obsolete.txt"',
                        'target = "OBSOLETE.txt"',
                        'ownership = "KIT_OWNED"',
                        "[[actions]]",
                        'type = "managed_block"',
                        'source = "blocks/agents.md"',
                        'target = "AGENTS.md"',
                        'block_id = "clean"',
                        "",
                    ]
                ),
                encoding="utf-8",
            )

            project = Path(temp) / "project"
            created = _run(
                "create",
                str(project),
                "--layers",
                "core,generic,team-clean",
                "--profile-root",
                str(custom_root),
                "--yes",
                "--json",
            )
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)
            agents_path = project / "AGENTS.md"
            agents_path.write_text(
                agents_path.read_text(encoding="utf-8") + "\nUSER KEEP\n",
                encoding="utf-8",
            )

            # Remove obsolete KIT_OWNED and MANAGED_BLOCK from profile.
            profile_toml.write_text(
                "\n".join(
                    [
                        "schema_version = 1",
                        'id = "team-clean"',
                        'version = "1.1.0"',
                        'display_name = "Team Clean"',
                        'description = "cleanup test"',
                        'requires = ["core"]',
                        "conflicts = []",
                        "required_paths = []",
                        "recommended_gates = []",
                        "[detection]",
                        "all_paths = []",
                        "any_paths = []",
                        "",
                    ]
                ),
                encoding="utf-8",
            )

            # User-modified obsolete file must block.
            (project / "OBSOLETE.txt").write_text("user edit\n", encoding="utf-8")
            blocked = _run(
                "sync",
                str(project),
                "--profile-root",
                str(custom_root),
                "--apply",
                "--json",
            )
            self.assertEqual(blocked.returncode, 2, blocked.stdout + blocked.stderr)
            self.assertTrue((project / "OBSOLETE.txt").is_file())

            # Unmodified obsolete file and block are safely cleaned up.
            (project / "OBSOLETE.txt").write_text("old kit file\n", encoding="utf-8")
            applied = _run(
                "sync",
                str(project),
                "--profile-root",
                str(custom_root),
                "--apply",
                "--json",
            )
            self.assertEqual(applied.returncode, 0, applied.stdout + applied.stderr)
            payload = json.loads(applied.stdout)
            self.assertIn("OBSOLETE.txt", payload["removals"])
            self.assertFalse((project / "OBSOLETE.txt").exists())
            agents_after = agents_path.read_text(encoding="utf-8")
            self.assertNotIn("team-clean:clean", agents_after)
            self.assertIn("USER KEEP", agents_after)

    def test_sync_from_project_requires_from_and_delegates_to_kit(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            custom_root = Path(temp) / "custom"
            profile = self._create_custom_kit(custom_root)
            project = Path(temp) / "project"
            created = _run(
                "create",
                str(project),
                "--layers",
                "core,generic,team-doc",
                "--profile-root",
                str(custom_root),
                "--yes",
                "--json",
            )
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)
            (profile / "files" / "team.txt").write_text("v2\n", encoding="utf-8")

            missing_from = subprocess.run(
                [sys.executable, str(project / "scripts" / "workflow-cli.py"), "sync", str(project), "--check", "--json"],
                cwd=project,
                text=True,
                encoding="utf-8",
                capture_output=True,
                check=False,
            )
            self.assertEqual(missing_from.returncode, 2, missing_from.stdout + missing_from.stderr)

            delegated = subprocess.run(
                [
                    sys.executable,
                    str(project / "scripts" / "workflow-cli.py"),
                    "sync",
                    str(project),
                    "--from",
                    str(_ROOT),
                    "--profile-root",
                    str(custom_root),
                    "--apply",
                    "--json",
                ],
                cwd=project,
                text=True,
                encoding="utf-8",
                capture_output=True,
                check=False,
            )
            self.assertEqual(delegated.returncode, 0, delegated.stdout + delegated.stderr)
            self.assertEqual((project / "TEAM.txt").read_text(encoding="utf-8"), "v2\n")

    def test_backward_compatible_lock_without_seeded_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "legacy-lock"
            created = _run(
                "create",
                str(project),
                "--layers",
                "core,generic",
                "--yes",
                "--json",
            )
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)
            lock_path = project / "AgentContext" / "Workflow" / "WorkflowLock.toml"
            raw = lock_path.read_text(encoding="utf-8")
            head = raw.split("[[seeded_files]]", 1)[0]
            lock_path.write_text(head, encoding="utf-8")

            status = _run("status", str(project), "--json")
            self.assertEqual(status.returncode, 0, status.stdout + status.stderr)
            doctor = _run("doctor", str(project), "--json")
            self.assertEqual(doctor.returncode, 0, doctor.stdout + doctor.stderr)


class WorkflowReplTests(unittest.TestCase):
    def test_repl_help_project_stage_validate_and_error_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "repl-proj"
            created = _run(
                "create",
                str(project),
                "--layers",
                "core,generic",
                "--name",
                "Repl Demo",
                "--yes",
                "--json",
            )
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)
            task = project / "AgentContext" / "Tasks" / "tsk-01"
            task.mkdir(parents=True)

            repl_out = _run(
                stdin=(
                    "/help\n"
                    f"/project {project}\n"
                    "/status\n"
                    "/doctor\n"
                    "/stage AgentContext/Tasks/tsk-01 --chat\n"
                    "/validate --list --for planner\n"
                    "/statu\n"
                    "/status --unknown-flag\n"
                    "/quit\n"
                )
            )
            self.assertEqual(repl_out.returncode, 0, repl_out.stdout + repl_out.stderr)
            self.assertIn("装配与同步", repl_out.stdout)
            self.assertIn("任务与门禁", repl_out.stdout)
            self.assertIn("Repl Demo", repl_out.stdout)
            self.assertIn("doctor OK", repl_out.stdout)
            self.assertTrue((task / "FeedDrop" / "L1-Architecture.md").is_file())
            self.assertIn("TaskBrief.md", repl_out.stdout)
            self.assertIn("相近：/status", repl_out.stdout)

    def test_completion_candidates_for_commands_flags_layers_and_paths(self) -> None:
        scripts_dir = str(_ROOT / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        from workflow_kit.repl import completion_candidates

        root_cmds = [text for text, _, _ in completion_candidates("/")]
        self.assertIn("/help", root_cmds)
        self.assertIn("/project", root_cmds)
        self.assertIn("/task", root_cmds)
        self.assertIn("/profile", root_cmds)
        self.assertNotIn("/delete-task", root_cmds)

        task_actions = [text for text, _, _ in completion_candidates("/task ")]
        for expected_action in ("list", "new", "rm", "stage", "validate", "approve", "verify", "accept"):
            self.assertIn(expected_action, task_actions)

        new_task_levels = [text for text, _, _ in completion_candidates("/task new --level ")]
        self.assertEqual(new_task_levels, ["L0", "L1", "L2", "L3"])
        self.assertEqual(
            [text for text, _, _ in completion_candidates("/new-task --level ")],
            ["L0", "L1", "L2", "L3"],
        )

        prefix_cmds = [text for text, _, _ in completion_candidates("/sta")]
        self.assertEqual(prefix_cmds, ["/status"])

        create_flags = [text for text, _, _ in completion_candidates("/project create --no-")]
        self.assertIn("--no-git-track", create_flags)
        self.assertIn("--no-git-lfs", create_flags)
        lfs_flags = [text for text, _, _ in completion_candidates("/project attach --git-")]
        self.assertIn("--git-lfs", lfs_flags)

        layer_vals = [text for text, _, _ in completion_candidates("/project create --layers core,py")]
        self.assertEqual(layer_vals, ["python", "python-starter"])

        val_modes = [text for text, _, _ in completion_candidates("/task validate --role w")]
        self.assertEqual(val_modes, ["worker", "watchdog"])
        self.assertEqual(
            [text for text, _, _ in completion_candidates("/validate --for w")],
            ["worker", "watchdog"],
        )

        with tempfile.TemporaryDirectory() as temp:
            proj = Path(temp)
            (proj / "AgentContext" / "Tasks" / "tsk-42").mkdir(parents=True)
            task_paths = [
                text for text, _, _ in completion_candidates("/task stage ", base_dir=proj)
            ]
            self.assertIn("tsk-42", task_paths)
            self.assertIn("AgentContext/Tasks/tsk-42/", task_paths)

    def test_completion_never_swallows_command_prefix(self) -> None:
        scripts_dir = str(_ROOT / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        from workflow_kit.repl import completion_candidates

        with tempfile.TemporaryDirectory() as temp:
            proj = Path(temp)
            (proj / "AgentContext" / "Tasks" / "tsk-01").mkdir(parents=True)
            (proj / "AgentContext" / "Tasks" / "tsk-02").mkdir(parents=True)

            cases = [
                ("/validate ", "/validate "),
                ("/stage ", "/stage "),
                ("/approve ", "/approve "),
                ("/verify ", "/verify "),
                ("/accept ", "/accept "),
                ("/delete-task ", "/delete-task "),
                ("/validate AgentContext/Ta", "/validate "),
                ("/validate --for ", "/validate --for "),
                ("/accept --decision ", "/accept --decision "),
                ("/create --layers core,", "/create --layers core,"),
                ("/project ", "/project "),
                ("/sync --from ", "/sync --from "),
            ]
            for text, expected_prefix in cases:
                cands = completion_candidates(text, base_dir=proj)
                self.assertTrue(cands, f"expected candidates for {text!r}")
                trailing_space = text.endswith(" ")
                cur_token = "" if trailing_space else text.rsplit(" ", 1)[-1]
                for cand, start, _meta in cands:
                    self.assertLessEqual(start, 0)
                    self.assertLessEqual(-start, len(cur_token), f"{text!r} -> {(cand, start)}")
                    applied = text[: len(text) + start] + cand
                    self.assertTrue(
                        applied.startswith(expected_prefix),
                        f"{text!r} + ({cand!r}, {start}) => {applied!r}",
                    )

            dec_vals = [
                text for text, _, _ in completion_candidates("/accept --decision ", base_dir=proj)
            ]
            self.assertEqual(dec_vals, ["ACCEPT", "ACCEPT_WITH_FOLLOW_UP", "REJECT"])

    def test_unified_grammar_parameter_hints_and_short_task_id_resolution(self) -> None:
        scripts_dir = str(_ROOT / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        from workflow_kit.command_specs import COMMAND_SPECS, format_toolbar_hint

        # 1. Every registered command has summary and at least one example.
        self.assertTrue(COMMAND_SPECS)
        for spec in COMMAND_SPECS:
            self.assertTrue(spec.summary, spec.canonical_name)
            self.assertTrue(spec.examples, spec.canonical_name)

        # 2. Live toolbar hint shows contextual enum choices and usage summaries.
        toolbar_decision = format_toolbar_hint("/task accept tsk-01 --decision ")
        self.assertIn("ACCEPT_WITH_FOLLOW_UP", toolbar_decision)
        self.assertIn("--decision", toolbar_decision)
        toolbar_cmd = format_toolbar_hint("/task approve ")
        self.assertIn("task approve", toolbar_cmd)
        self.assertIn("[?详表]", toolbar_cmd)

        # 3. `--help` and missing-arg error output include Chinese parameter meaning cards.
        help_res = _run("task", "accept", "--help")
        self.assertEqual(help_res.returncode, 0, help_res.stderr)
        self.assertIn("位置参数:", help_res.stdout)
        self.assertIn("ACCEPT_WITH_FOLLOW_UP", help_res.stdout)
        self.assertIn("常用示例:", help_res.stdout)

        err_res = _run("task", "accept")
        self.assertNotEqual(err_res.returncode, 0)
        self.assertIn("task accept", err_res.stderr)
        self.assertIn("CEO 终审签收结论", err_res.stderr)

        # 4. End-to-end two-tier project + task workflow using short task ID (`tsk-01`).
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "canon-proj"
            created = _run(
                "project",
                "create",
                str(project),
                "--layers",
                "core,generic",
                "-n",
                "--json",
            )
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)
            created_real = _run(
                "project",
                "create",
                str(project),
                "--layers",
                "core,generic",
                "-y",
                "--json",
            )
            self.assertEqual(created_real.returncode, 0, created_real.stdout + created_real.stderr)

            t_new = _run("task", "new", str(project), "-l", "L2", "-t", "Unified Spec Task", "--json")
            self.assertEqual(t_new.returncode, 0, t_new.stdout + t_new.stderr)
            self.assertEqual(json.loads(t_new.stdout)["task_id"], "tsk-01")

            t_list = _run("task", "list", str(project), "--json")
            self.assertEqual(t_list.returncode, 0, t_list.stdout + t_list.stderr)
            list_payload = json.loads(t_list.stdout)
            self.assertEqual(list_payload["count"], 1)
            self.assertEqual(list_payload["tasks"][0]["task_id"], "tsk-01")

            t_list_req = _run("task", "validate", "--list", "--role", "planner")
            self.assertEqual(t_list_req.returncode, 0, t_list_req.stdout + t_list_req.stderr)
            self.assertIn("Plan-vNN.md", t_list_req.stdout)

            t_val = _run("task", "validate", "tsk-01", "-p", str(project), "--role", "planner", "--json")
            val_payload = json.loads(t_val.stdout)
            self.assertEqual(val_payload["mode"], "planner")
            self.assertTrue(val_payload["task_dir"].endswith("tsk-01"))
            self.assertTrue(
                any(c["item"] == "1. TaskBrief.md" and c["status"] == "PASS" for c in val_payload["checks"])
            )

            t_stage = _run("task", "stage", "tsk-01", "-p", str(project), "--chat", "--role", "planner", "--json")
            self.assertEqual(t_stage.returncode, 0, t_stage.stdout + t_stage.stderr)
            self.assertTrue((project / "AgentContext" / "Tasks" / "tsk-01" / "FeedDrop" / "L1-Architecture.md").is_file())

            # REPL `/help task accept`, `/task approve ?`, `/task list`, and `/task rm tsk-01 -y`
            repl_res = _run(
                stdin=(
                    f"/project {project}\n"
                    "/help task accept\n"
                    "/task approve ?\n"
                    "/task list\n"
                    "/task rm tsk-01 -y\n"
                    "/quit\n"
                )
            )
            self.assertEqual(repl_res.returncode, 0, repl_res.stdout + repl_res.stderr)
            self.assertIn("CEO 终审签收结论", repl_res.stdout)
            self.assertIn("临时覆盖验证模式：开启 L2 独立 Watchdog", repl_res.stdout)
            self.assertIn("L2/R2", repl_res.stdout)
            self.assertIn("[PLANNING", repl_res.stdout)
            self.assertIn("Unified Spec Task", repl_res.stdout)
            self.assertIn("已删除任务：tsk-01", repl_res.stdout)

    def test_sync_upgrades_legacy_v40_scripts_to_workflow_cli(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "legacy-scripts"
            created = _run(
                "create",
                str(project),
                "--layers",
                "core,generic",
                "--yes",
                "--json",
            )
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)

            # Simulate an older v4.0 assembly with workflow.py/stage_context.py/validate_handover.py.
            import hashlib
            legacy_files = [
                "scripts/workflow.py",
                "scripts/stage_context.py",
                "scripts/validate_handover.py",
            ]
            extra_blocks: list[str] = []
            for rel in legacy_files:
                payload = f"# legacy {rel}\n".encode("utf-8")
                path = project / rel
                path.write_bytes(payload)
                digest = hashlib.sha256(payload).hexdigest()
                extra_blocks.extend(
                    [
                        "[[managed_files]]",
                        f'path = "{rel}"',
                        'ownership = "KIT_OWNED"',
                        f'sha256 = "sha256:{digest}"',
                        'layers = ["core"]',
                        "",
                    ]
                )
            lock_path = project / "AgentContext" / "Workflow" / "WorkflowLock.toml"
            raw_lock = lock_path.read_text(encoding="utf-8")
            head, sep, tail = raw_lock.partition("[[seeded_files]]")
            lock_path.write_text(
                head + "\n".join(extra_blocks) + (sep + tail if sep else ""),
                encoding="utf-8",
            )

            synced = _run("sync", str(project), "--apply", "--json")
            self.assertEqual(synced.returncode, 0, synced.stdout + synced.stderr)
            payload = json.loads(synced.stdout)
            for rel in legacy_files:
                self.assertIn(rel, payload["removals"])
                self.assertFalse((project / rel).exists())
            self.assertTrue((project / "scripts" / "workflow-cli.py").is_file())
            doctor = _run("doctor", str(project), "--json")
            self.assertEqual(doctor.returncode, 0, doctor.stdout + doctor.stderr)

    def test_no_git_track_workflow_ignores_ai_files_and_can_toggle_back(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "untracked"
            created = _run(
                "create",
                str(project),
                "--layers",
                "core,generic",
                "--no-git-track-workflow",
                "--git-init",
                "--yes",
                "--json",
            )
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)
            payload = json.loads(created.stdout)
            self.assertFalse(payload["git_track_workflow"])

            git_status = subprocess.run(
                ["git", "-C", str(project), "status", "--porcelain"],
                text=True,
                encoding="utf-8",
                capture_output=True,
                check=True,
            )
            tracked_candidates = {
                line[3:].strip()
                for line in git_status.stdout.splitlines()
                if line.strip()
            }
            self.assertEqual(
                tracked_candidates, {".gitattributes", ".gitignore", "README.md"}
            )

            sync_check = _run("sync", str(project), "--check", "--json")
            self.assertEqual(sync_check.returncode, 0, sync_check.stdout + sync_check.stderr)
            self.assertFalse(json.loads(sync_check.stdout)["git_track_workflow"])
            self.assertEqual(json.loads(sync_check.stdout)["changes"], [])

            toggled = _run(
                "attach",
                str(project),
                "--git-track-workflow",
                "--allow-dirty",
                "--yes",
                "--json",
            )
            self.assertEqual(toggled.returncode, 0, toggled.stdout + toggled.stderr)
            self.assertTrue(json.loads(toggled.stdout)["git_track_workflow"])
            gitignore = (project / ".gitignore").read_text(encoding="utf-8")
            self.assertNotIn("core:git-ignore-workflow", gitignore)
            self.assertNotIn("/AGENTS.md", gitignore)
            self.assertNotIn(
                "git_track_workflow",
                (project / "AgentContext" / "Workflow" / "WorkflowProfile.toml").read_text(
                    encoding="utf-8"
                ),
            )


    def test_legacy_ai_context_layout_fails_with_migration_hint(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "legacy"
            legacy_dir = project / "AI_Context"
            legacy_dir.mkdir(parents=True)
            (legacy_dir / "WORKFLOW_PROFILE.toml").write_text(
                'schema_version = 1\nworkflow_version = "v4.0"\nname = "Legacy"\nlayers = ["core"]\n',
                encoding="utf-8",
            )
            for args in (
                ("status", str(project), "--json"),
                ("doctor", str(project), "--json"),
                ("sync", str(project), "--check", "--json"),
                ("attach", str(project), "--layers", "core,generic", "--yes", "--json"),
            ):
                proc = _run(*args)
                self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                combined = proc.stdout + proc.stderr
                self.assertIn("AI_Context/", combined)
                self.assertIn("AgentContext/", combined)


class WorkflowLifecycleTests(unittest.TestCase):
    def test_backup_dry_run_default_zip_and_legacy_layout(self) -> None:
        import zipfile

        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "backup-demo"
            created = _run(
                "create",
                str(project),
                "--layers",
                "core,generic",
                "--yes",
                "--json",
            )
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)

            dry = _run("backup", str(project), "--dry-run", "--json")
            self.assertEqual(dry.returncode, 0, dry.stdout + dry.stderr)
            dry_payload = json.loads(dry.stdout)
            self.assertEqual(dry_payload["status"], "dry-run")
            self.assertGreater(dry_payload["file_count"], 5)
            self.assertFalse(Path(dry_payload["backup_path"]).exists())

            inside = _run(
                "backup",
                str(project),
                "--to",
                str(project / "AgentContext" / "bad.zip"),
                "--json",
            )
            self.assertNotEqual(inside.returncode, 0)

            backed = _run("backup", str(project), "--json")
            self.assertEqual(backed.returncode, 0, backed.stdout + backed.stderr)
            payload = json.loads(backed.stdout)
            zip_path = Path(payload["backup_path"])
            self.assertTrue(zip_path.is_file())
            self.assertEqual(zip_path.parent.resolve(), project.parent.resolve())
            with zipfile.ZipFile(zip_path) as zf:
                names = set(zf.namelist())
            self.assertIn("AgentContext/Workflow/WorkflowProfile.toml", names)
            self.assertIn("AgentContext/Workflow/WorkflowLock.toml", names)
            self.assertIn("AGENTS.md", names)
            self.assertIn("scripts/workflow-cli.py", names)

            # Also supports backing up legacy AI_Context projects.
            legacy = Path(temp) / "legacy-demo"
            (legacy / "AI_Context" / "Tasks").mkdir(parents=True)
            (legacy / "AI_Context" / "WORKFLOW_PROFILE.toml").write_text(
                'schema_version = 1\nworkflow_version = "v4.0"\nname = "Legacy"\nlayers = ["core"]\n',
                encoding="utf-8",
            )
            (legacy / "AI_Context" / "PROJECT_BOARD.md").write_text("# Board\n", encoding="utf-8")
            legacy_zip_out = Path(temp) / "custom-legacy.zip"
            legacy_back = _run("backup", str(legacy), "--to", str(legacy_zip_out), "--json")
            self.assertEqual(legacy_back.returncode, 0, legacy_back.stdout + legacy_back.stderr)
            with zipfile.ZipFile(legacy_zip_out) as zf:
                self.assertIn("AI_Context/PROJECT_BOARD.md", set(zf.namelist()))

    def test_remove_strips_blocks_respects_keep_context_and_backup(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "remove-demo"
            project.mkdir()
            (project / "README.md").write_text("# Custom Intro\n\nUser paragraph.\n", encoding="utf-8")
            (project / "src").mkdir()
            (project / "src" / "main.py").write_text("print('keep')\n", encoding="utf-8")
            attached = _run(
                "attach",
                str(project),
                "--layers",
                "core,generic,python",
                "--yes",
                "--json",
            )
            self.assertEqual(attached.returncode, 0, attached.stdout + attached.stderr)
            subprocess.run(["git", "-C", str(project), "init", "-b", "main"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(project), "add", "."], check=True, capture_output=True)
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(project),
                    "-c",
                    "user.email=test@example.com",
                    "-c",
                    "user.name=Test",
                    "commit",
                    "-m",
                    "init",
                ],
                check=True,
                capture_output=True,
            )

            # Dirty git worktree must block remove without --allow-dirty or --dry-run.
            (project / "src" / "main.py").write_text("print('dirty')\n", encoding="utf-8")
            blocked = _run("remove", str(project), "--yes", "--json")
            self.assertNotEqual(blocked.returncode, 0)

            # --keep-context removes profile/lock/scripts/AGENTS.md but preserves context docs and user code.
            kept = _run(
                "remove",
                str(project),
                "--keep-context",
                "--backup",
                "--allow-dirty",
                "--yes",
                "--json",
            )
            self.assertEqual(kept.returncode, 0, kept.stdout + kept.stderr)
            kept_payload = json.loads(kept.stdout)
            self.assertTrue(Path(kept_payload["backup_path"]).is_file())
            self.assertFalse((project / "AgentContext" / "Workflow" / "WorkflowProfile.toml").exists())
            self.assertFalse((project / "AgentContext" / "Workflow" / "WorkflowLock.toml").exists())
            self.assertFalse((project / "AGENTS.md").exists())
            self.assertFalse((project / "scripts" / "workflow-cli.py").exists())
            self.assertTrue((project / "AgentContext" / "ProjectBoard.md").is_file())
            self.assertTrue((project / "AgentContext" / "Knowledge" / "BuildAndTest.md").is_file())
            self.assertNotIn(
                "AGENT_WORKFLOW_KIT:python:python",
                (project / "AgentContext" / "Knowledge" / "BuildAndTest.md").read_text(encoding="utf-8"),
            )
            self.assertTrue((project / "src" / "main.py").is_file())
            readme_after = (project / "README.md").read_text(encoding="utf-8")
            self.assertIn("User paragraph.", readme_after)
            self.assertNotIn("BEGIN AGENT_WORKFLOW_KIT:", readme_after)

            # Full remove (without --keep-context) deletes remaining AgentContext files too,
            # including BuildAndTest.md / CodingStandards.md that previously held managed blocks.
            full_removed = _run("remove", str(project), "--allow-dirty", "--yes", "--json")
            self.assertEqual(full_removed.returncode, 0, full_removed.stdout + full_removed.stderr)
            self.assertFalse((project / "AgentContext").exists())
            self.assertTrue((project / "src" / "main.py").is_file())

    def test_reinstall_repairs_conflicts_preserves_starter_code_and_migrates_legacy(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "reinstall-py"
            created = _run(
                "create",
                str(project),
                "--layers",
                "core,generic,python,python-starter",
                "--yes",
                "--json",
            )
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)

            # Dirty managed file, broken marker block, conflict report, custom SEEDED doc, custom starter code.
            agents_path = project / "AGENTS.md"
            agents_path.write_text("CORRUPTED AGENTS\n", encoding="utf-8")
            gitignore_path = project / ".gitignore"
            gitignore_path.write_text("# user ignore\n# BEGIN AGENT_WORKFLOW_KIT:core:core\nbroken\n", encoding="utf-8")
            conflicts_report = project / "AgentContext" / "Workflow" / "WorkflowConflicts.md"
            conflicts_report.write_text("# stale conflict\n", encoding="utf-8")
            overview_path = project / "AgentContext" / "Knowledge" / "Architecture.md"
            overview_path.write_text("# My Custom Architecture\n", encoding="utf-8")
            app_files = list((project / "src").rglob("*.py"))
            self.assertTrue(app_files)
            app_file = app_files[0]
            app_file.write_text("# user business logic MUST survive\nVALUE = 42\n", encoding="utf-8")

            # Sync should be blocked, while reinstall without --yes/--dry-run under --json should error cleanly.
            blocked_sync = _run("sync", str(project), "--apply", "--json")
            self.assertNotEqual(blocked_sync.returncode, 0)
            missing_yes = _run("reinstall", str(project), "--json")
            self.assertNotEqual(missing_yes.returncode, 0)

            # Reinstall without --with-seeded repairs KIT_OWNED & MANAGED_BLOCK and preserves SEEDED + business code.
            reinstalled = _run("reinstall", str(project), "--backup", "--yes", "--json")
            self.assertEqual(reinstalled.returncode, 0, reinstalled.stdout + reinstalled.stderr)
            payload = json.loads(reinstalled.stdout)
            self.assertEqual(payload["status"], "ok")
            self.assertTrue(Path(payload["backup_path"]).is_file())
            self.assertFalse(conflicts_report.exists())
            self.assertNotEqual(agents_path.read_text(encoding="utf-8"), "CORRUPTED AGENTS\n")
            gitignore_after = gitignore_path.read_text(encoding="utf-8")
            self.assertIn("# user ignore", gitignore_after)
            self.assertIn("END AGENT_WORKFLOW_KIT:core:core", gitignore_after)
            self.assertEqual(overview_path.read_text(encoding="utf-8"), "# My Custom Architecture\n")
            self.assertEqual(
                app_file.read_text(encoding="utf-8"),
                "# user business logic MUST survive\nVALUE = 42\n",
            )

            # Reinstall WITH --with-seeded resets core AgentContext SEEDED template while STILL preserving starter src/.
            reinstalled_seeded = _run(
                "reinstall",
                str(project),
                "--with-seeded",
                "--yes",
                "--json",
            )
            self.assertEqual(
                reinstalled_seeded.returncode,
                0,
                reinstalled_seeded.stdout + reinstalled_seeded.stderr,
            )
            self.assertNotEqual(overview_path.read_text(encoding="utf-8"), "# My Custom Architecture\n")
            self.assertEqual(
                app_file.read_text(encoding="utf-8"),
                "# user business logic MUST survive\nVALUE = 42\n",
            )

            # Reinstall onto a legacy AI_Context project cleans legacy profile/lock/scripts into AgentContext/,
            # preserves unchanged KIT_OWNED files like workflow-cli.py/ui.py, deletes unmodified seeded templates,
            # and preserves user-modified legacy files with a warning list.
            import hashlib

            legacy = Path(temp) / "legacy-reinstall"
            (legacy / "AI_Context").mkdir(parents=True)
            (legacy / "scripts" / "workflow_kit").mkdir(parents=True)
            cli_bytes = (_ROOT / "scripts" / "workflow-cli.py").read_bytes()
            ui_bytes = (_ROOT / "scripts" / "workflow_kit" / "ui.py").read_bytes()
            (legacy / "scripts" / "workflow-cli.py").write_bytes(cli_bytes)
            (legacy / "scripts" / "workflow_kit" / "ui.py").write_bytes(ui_bytes)
            unmodified_board = b"# old seeded board\n"
            modified_overview = b"# User Customized Overview\n"
            (legacy / "AI_Context" / "PROJECT_BOARD.md").write_bytes(unmodified_board)
            (legacy / "AI_Context" / "PROJECT_OVERVIEW.md").write_bytes(modified_overview)
            (legacy / "AI_Context" / "WORKFLOW_PROFILE.toml").write_text(
                'schema_version = 1\nworkflow_version = "v4.0"\nname = "Legacy App"\nlayers = ["core", "generic"]\n',
                encoding="utf-8",
            )
            (legacy / "AI_Context" / "WORKFLOW_LOCK.toml").write_text(
                "\n".join(
                    [
                        "schema_version = 1",
                        'kit_version = "4.0.0"',
                        'workflow_version = "v4.0"',
                        'project_name = "Legacy App"',
                        'profile_hash = "sha256:0000"',
                        'layers = ["core", "generic"]',
                        'layer_versions = ["core@4.0.0", "generic@4.0.0"]',
                        "",
                        "[[managed_files]]",
                        'path = "scripts/workflow-cli.py"',
                        'ownership = "KIT_OWNED"',
                        f'sha256 = "sha256:{hashlib.sha256(cli_bytes).hexdigest()}"',
                        'layers = ["core"]',
                        "",
                        "[[managed_files]]",
                        'path = "scripts/workflow_kit/ui.py"',
                        'ownership = "KIT_OWNED"',
                        f'sha256 = "sha256:{hashlib.sha256(ui_bytes).hexdigest()}"',
                        'layers = ["core"]',
                        "",
                        "[[seeded_files]]",
                        'path = "AI_Context/PROJECT_BOARD.md"',
                        f'sha256 = "sha256:{hashlib.sha256(unmodified_board).hexdigest()}"',
                        'layers = ["core"]',
                        "",
                        "[[seeded_files]]",
                        'path = "AI_Context/PROJECT_OVERVIEW.md"',
                        f'sha256 = "sha256:{hashlib.sha256(b"# original").hexdigest()}"',
                        'layers = ["core"]',
                        "",
                    ]
                ),
                encoding="utf-8",
            )
            (legacy / "scripts" / "workflow.py").write_text("# legacy\n", encoding="utf-8")
            legacy_reinstall = _run("reinstall", str(legacy), "--yes", "--json")
            self.assertEqual(legacy_reinstall.returncode, 0, legacy_reinstall.stdout + legacy_reinstall.stderr)
            legacy_payload = json.loads(legacy_reinstall.stdout)
            self.assertTrue((legacy / "AgentContext" / "Workflow" / "WorkflowProfile.toml").is_file())
            self.assertTrue((legacy / "scripts" / "workflow-cli.py").is_file())
            self.assertTrue((legacy / "scripts" / "workflow_kit" / "ui.py").is_file())
            self.assertFalse((legacy / "AI_Context" / "WORKFLOW_PROFILE.toml").exists())
            self.assertFalse((legacy / "AI_Context" / "PROJECT_BOARD.md").exists())
            self.assertTrue((legacy / "AI_Context" / "PROJECT_OVERVIEW.md").is_file())
            self.assertIn("AI_Context/PROJECT_OVERVIEW.md", legacy_payload["legacy_preserved"])
            self.assertFalse((legacy / "scripts" / "workflow.py").exists())
            doctor = _run("doctor", str(legacy), "--json")
            self.assertEqual(doctor.returncode, 0, doctor.stdout + doctor.stderr)

    def test_repl_wizard_and_completions_support_sync_reinstall_backup_remove(self) -> None:
        scripts_dir = str(_ROOT / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        from workflow_kit.repl import completion_candidates

        root_cmds = [text for text, _, _ in completion_candidates("/")]
        self.assertIn("/project", root_cmds)
        project_actions = [text for text, _, _ in completion_candidates("/project ")]
        self.assertIn("reinstall", project_actions)
        self.assertIn("backup", project_actions)
        self.assertIn("remove", project_actions)
        self.assertEqual(
            [text for text, _, _ in completion_candidates("/project reinstall --layers core,py")],
            ["python", "python-starter"],
        )
        self.assertIn(
            "--keep-context",
            [text for text, _, _ in completion_candidates("/project remove --")],
        )

        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "wizard-lifecycle"
            created = _run(
                "create",
                str(project),
                "--layers",
                "core,generic",
                "--yes",
                "--json",
            )
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)
            (project / "AGENTS.md").write_text("# broken\n", encoding="utf-8")

            # Use /wizard option 5 (backup), option 3 (sync check), option 4 (reinstall with confirmation),
            # and /remove with 'n' cancellation then option 6 with 'y' confirmation.
            custom_zip = Path(temp) / "wiz.zip"
            repl = _run(
                stdin=(
                    f"/project {project}\n"
                    "/wizard\n"
                    "5\n"  # backup
                    "\n"   # default bound project path
                    f"{custom_zip}\n"
                    "n\n"  # not dry-run
                    "/wizard\n"
                    "3\n"  # sync
                    "\n"   # bound project
                    "1\n"  # check
                    "/wizard\n"
                    "4\n"  # reinstall
                    "\n"   # bound project
                    "\n"   # keep layers
                    "n\n"  # no extra backup
                    "n\n"  # no --with-seeded
                    "y\n"  # confirm reinstall
                    "/remove --keep-context\n"
                    "n\n"  # cancel remove first
                    "/wizard\n"
                    "6\n"  # remove
                    "\n"   # bound project
                    "n\n"  # no keep-context
                    "y\n"  # backup first
                    "y\n"  # confirm remove
                    "/quit\n"
                )
            )
            self.assertEqual(repl.returncode, 0, repl.stdout + repl.stderr)
            self.assertTrue(custom_zip.is_file())
            self.assertIn("已取消", repl.stdout)
            self.assertFalse((project / "AgentContext").exists())

    def test_wizard_dirty_git_preflight_brief_summary_and_recent_project(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "dirty-unity"
            (project / "Assets").mkdir(parents=True)
            (project / "ProjectSettings").mkdir()
            (project / "ProjectSettings" / "ProjectVersion.txt").write_text(
                "m_EditorVersion: 2022.3.40f1\n", encoding="utf-8"
            )
            (project / "Packages").mkdir()
            (project / "Packages" / "manifest.json").write_text(
                json.dumps(
                    {"dependencies": {"com.unity.test-framework": "1.1.33"}},
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
            created = _run(
                "create",
                str(project),
                "--layers",
                "core,generic,unity2d,unity2d-starter",
                "--git-init",
                "--yes",
                "--json",
            )
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)
            subprocess.run(["git", "-C", str(project), "add", "."], check=True, capture_output=True)
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(project),
                    "-c",
                    "user.email=test@example.com",
                    "-c",
                    "user.name=Test",
                    "commit",
                    "-m",
                    "init",
                ],
                check=True,
                capture_output=True,
            )
            # Dirty tracked file without /project binding in REPL:
            (project / "AGENTS.md").write_text("# modified\n", encoding="utf-8")

            repl = _run(
                stdin=(
                    "/reinstall\n"
                    f"{project}\n"
                    "y\n"  # allow-dirty prompted upfront!
                    "\n"   # keep layers
                    "n\n"  # no backup
                    "n\n"  # no --with-seeded
                    "y\n"  # confirm reinstall
                    "/remove\n"
                    "\n"   # recent project defaulted without /project!
                    "y\n"  # allow-dirty prompted upfront!
                    "n\n"  # no keep-context
                    "n\n"  # no backup
                    "y\n"  # confirm remove
                    "/create\n"
                    "\n"   # recent project defaulted again!
                    "y\n"  # allow-dirty prompted upfront for create!
                    "\n"   # default name
                    "3\n"  # Unity (no Git 初始化 prompt because .git already exists!)
                    "y\n"  # enable Git LFS
                    "n\n"  # no-git-track-workflow
                    "y\n"  # confirm create
                    "/exit\n"
                )
            )
            self.assertEqual(repl.returncode, 0, repl.stdout + repl.stderr)
            self.assertIn("已应用：", repl.stdout)
            self.assertIn("  + AgentContext/Workflow/WorkflowProfile.toml", repl.stdout)
            self.assertIn("  ~ AGENTS.md", repl.stdout)
            self.assertTrue((project / "AgentContext" / "Workflow" / "WorkflowProfile.toml").is_file())
            self.assertIn(
                "git_lfs = true",
                (project / "AgentContext" / "Workflow" / "WorkflowProfile.toml").read_text(encoding="utf-8"),
            )
            self.assertIn(
                "git_track_workflow = false",
                (project / "AgentContext" / "Workflow" / "WorkflowProfile.toml").read_text(encoding="utf-8"),
            )

    def test_reinstall_upgrades_v41_flat_project_to_v50_four_domain(self) -> None:
        import hashlib
        import zipfile

        with tempfile.TemporaryDirectory() as temp:
            proj = Path(temp) / "dnn-v41"
            (proj / "AgentContext" / "Tasks" / "GD-2026-0001").mkdir(parents=True)
            (proj / "AgentContext" / "Tasks" / "Templates").mkdir(parents=True)
            (proj / ".agents" / "skills" / "task-brief-writer").mkdir(parents=True)
            (proj / "src").mkdir()
            (proj / "src" / "main.py").write_text("print('ok')\n", encoding="utf-8")

            # Frozen v4 archived task must stay completely untouched
            (proj / "AgentContext" / "Tasks" / "GD-2026-0001" / "Acceptance.md").write_text(
                "# GD-2026-0001 archived\n", encoding="utf-8"
            )
            (proj / "AgentContext" / "ProjectBoard.md").write_text(
                "# ProjectBoard — DNN\n| GD-2026-0001 | L2 | ARCHIVED |\n", encoding="utf-8"
            )
            # Obsolete v4 files + customized v4 Architecture + unmodified v4 AgentReadme
            unmod_readme = b"# Default AgentReadme\n"
            custom_arch = b"# Custom DNN Architecture\nLayer 1 -> Layer 2\n"
            tbw_bytes = b"# obsolete task-brief-writer\n"
            (proj / "AgentContext" / "AgentReadme.md").write_bytes(unmod_readme)
            (proj / "AgentContext" / "Architecture.md").write_bytes(custom_arch)
            (proj / ".agents" / "skills" / "task-brief-writer" / "SKILL.md").write_bytes(tbw_bytes)
            (proj / "AgentContext" / "Tasks" / "Templates" / "ContextUpdateProposal.md").write_text(
                "# old\n", encoding="utf-8"
            )
            (proj / "AgentContext" / "WorkflowProfile.toml").write_text(
                'schema_version = 1\nworkflow_version = "v4.0"\nname = "DNN"\nlayers = ["core", "generic", "python"]\n',
                encoding="utf-8",
            )
            (proj / "AgentContext" / "WorkflowLock.toml").write_text(
                "\n".join(
                    [
                        "schema_version = 1",
                        'kit_version = "4.1.0"',
                        'workflow_version = "v4.0"',
                        'project_name = "DNN"',
                        'profile_hash = "sha256:' + ("c" * 64) + '"',
                        'layers = ["core", "generic", "python"]',
                        'layer_versions = ["core@4.1.0", "generic@4.1.0", "python@4.1.0"]',
                        "",
                        "[[managed_files]]",
                        'path = ".agents/skills/task-brief-writer/SKILL.md"',
                        'ownership = "KIT_OWNED"',
                        f'sha256 = "sha256:{hashlib.sha256(tbw_bytes).hexdigest()}"',
                        'layers = ["core"]',
                        "",
                        "[[managed_files]]",
                        'path = "AgentContext/Tasks/Templates/ContextUpdateProposal.md"',
                        'ownership = "KIT_OWNED"',
                        f'sha256 = "sha256:{hashlib.sha256(b"# old\\n").hexdigest()}"',
                        'layers = ["core"]',
                        "",
                        "[[seeded_files]]",
                        'path = "AgentContext/AgentReadme.md"',
                        f'sha256 = "sha256:{hashlib.sha256(unmod_readme).hexdigest()}"',
                        'layers = ["core"]',
                        "",
                        "[[seeded_files]]",
                        'path = "AgentContext/Architecture.md"',
                        f'sha256 = "sha256:{hashlib.sha256(b"# empty template").hexdigest()}"',
                        'layers = ["core"]',
                        "",
                    ]
                ),
                encoding="utf-8",
            )

            # Plain status/doctor should block with clear v4->v5 migration hint
            pre_doctor = _run("doctor", str(proj), "--json")
            self.assertNotEqual(pre_doctor.returncode, 0)
            self.assertIn("reinstall", pre_doctor.stdout + pre_doctor.stderr)

            # Upgrade via reinstall --backup --yes
            up = _run("reinstall", str(proj), "--backup", "--yes", "--json")
            self.assertEqual(up.returncode, 0, up.stdout + up.stderr)
            payload = json.loads(up.stdout)
            self.assertEqual(payload["status"], "ok")
            backup_zip = Path(payload["backup_path"])
            self.assertTrue(backup_zip.is_file())
            with zipfile.ZipFile(backup_zip) as zf:
                self.assertIn("AgentContext/Architecture.md", set(zf.namelist()))

            # Clean 4-domain layout at AgentContext/ top level
            self.assertFalse((proj / "AgentContext" / "WorkflowProfile.toml").exists())
            self.assertFalse((proj / "AgentContext" / "WorkflowLock.toml").exists())
            self.assertFalse((proj / "AgentContext" / "AgentReadme.md").exists())
            self.assertFalse((proj / "AgentContext" / "Architecture.md").exists())
            self.assertFalse((proj / ".agents" / "skills" / "task-brief-writer").exists())
            self.assertFalse((proj / "AgentContext" / "Tasks" / "Templates" / "ContextUpdateProposal.md").exists())

            # Preserved historical task + ProjectBoard + direct v4->v5 Knowledge migration
            self.assertTrue((proj / "AgentContext" / "Tasks" / "GD-2026-0001" / "Acceptance.md").is_file())
            self.assertIn("GD-2026-0001", (proj / "AgentContext" / "ProjectBoard.md").read_text(encoding="utf-8"))
            direct_arch = proj / "AgentContext" / "Knowledge" / "Architecture.md"
            self.assertTrue(direct_arch.is_file())
            self.assertEqual(direct_arch.read_bytes(), custom_arch)
            self.assertFalse((proj / "AgentContext" / "Workflow" / "LegacyV4" / "Architecture.md").exists())

            # Fresh v5.0 Knowledge + Workflow + 5 core skills (no Unity skills on generic project) + doctor OK
            self.assertTrue((proj / "AgentContext" / "Workflow" / "WorkflowLock.toml").is_file())
            self.assertTrue((proj / "AgentContext" / "Workflow" / "RoleModelPolicy.md").is_file())
            self.assertFalse((proj / ".agents" / "skills" / "unity2d-architect").exists())
            self.assertFalse((proj / ".agents" / "skills" / "game-systems-designer").exists())
            doc = _run("doctor", str(proj), "--json")
            self.assertEqual(doc.returncode, 0, doc.stdout + doc.stderr)

    def test_profile_scoped_skills_and_node_web_fullstack_layer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. Full-stack Python + frontend/package.json auto-detects python + node-web
            fullstack = root / "fullstack-app"
            (fullstack / "src").mkdir(parents=True)
            (fullstack / "pyproject.toml").write_text(
                '[project]\nname = "demo"\n[tool.ruff]\nexclude = ["AgentContext"]\n',
                encoding="utf-8",
            )
            (fullstack / "frontend").mkdir(parents=True)
            (fullstack / "frontend" / "package.json").write_text('{"name":"web"}\n', encoding="utf-8")

            attached = _run("project", "attach", str(fullstack), "-y", "--json")
            self.assertEqual(attached.returncode, 0, attached.stdout + attached.stderr)
            payload = json.loads(attached.stdout)
            layer_ids = [item["id"] for item in payload["layers"]]
            self.assertEqual(layer_ids, ["core", "generic", "python", "node-web"])

            # Non-Unity project only receives 5 universal skills (no Unity/Game skills)
            installed_skills = {p.name for p in (fullstack / ".agents" / "skills").iterdir() if p.is_dir()}
            self.assertEqual(
                installed_skills,
                {
                    "secretary-router",
                    "planner-orchestrator",
                    "worker-engine",
                    "watchdog-inspector",
                    "software-architect",
                },
            )
            agents_text = (fullstack / "AGENTS.md").read_text(encoding="utf-8")
            self.assertIn("Node / Web 前端工程约束", agents_text)
            self.assertLessEqual(len(agents_text.splitlines()), 100)
            build_text = (fullstack / "AgentContext" / "Knowledge" / "BuildAndTest.md").read_text(encoding="utf-8")
            self.assertIn("npm --prefix frontend run typecheck", build_text)
            self.assertIn("环境与工具链基线", build_text)
            doc = _run("project", "doctor", str(fullstack), "--json")
            self.assertEqual(doc.returncode, 0, doc.stdout + doc.stderr)
            self.assertEqual(json.loads(doc.stdout)["status"], "ok")

            # 2. Unity2D project receives all 7 skills (5 universal + 2 Unity/Game advisors)
            unity = root / "unity-app"
            (unity / "Assets").mkdir(parents=True)
            (unity / "ProjectSettings").mkdir(parents=True)
            (unity / "ProjectSettings" / "ProjectVersion.txt").write_text("m_EditorVersion: 6000.0\n", encoding="utf-8")
            (unity / "Packages").mkdir(parents=True)
            (unity / "Packages" / "manifest.json").write_text('{"dependencies":{}}\n', encoding="utf-8")
            u_res = _run(
                "project", "attach", str(unity),
                "--layers", "core,generic,unity2d",
                "--accept-protected", "-y", "--json",
            )
            self.assertEqual(u_res.returncode, 0, u_res.stdout + u_res.stderr)
            u_skills = {p.name for p in (unity / ".agents" / "skills").iterdir() if p.is_dir()}
            self.assertIn("unity2d-architect", u_skills)
            self.assertIn("game-systems-designer", u_skills)
            self.assertEqual(len(u_skills), 7)
            u_doc = _run("project", "doctor", str(unity), "--json")
            self.assertEqual(u_doc.returncode, 0, u_doc.stdout + u_doc.stderr)


if __name__ == "__main__":
    unittest.main()
