"""End-to-end tests for the v4.0 project workflow assembler."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_WORKFLOW = _ROOT / "scripts" / "workflow.py"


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
                    "1\n"
                    f"{project}\n"
                    "Wizard Project\n"
                    "1\n"
                    "n\n"
                    "y\n"
                    "y\n"
                )
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue((project / "AI_Context" / "WORKFLOW_LOCK.toml").is_file())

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
            self.assertTrue((project / "AI_Context" / "WORKFLOW_PROFILE.toml").is_file())
            self.assertTrue((project / "AI_Context" / "WORKFLOW_LOCK.toml").is_file())
            self.assertTrue((project / "scripts" / "workflow.py").is_file())
            self.assertTrue((project / "scripts" / "stage_context.py").is_file())
            self.assertTrue(
                (project / ".agents" / "skills" / "worker-engine" / "SKILL.md").is_file()
            )
            self.assertIn(
                'name = "Demo Project"',
                (project / "AI_Context" / "WORKFLOW_PROFILE.toml").read_text(
                    encoding="utf-8"
                ),
            )
            for source in [
                _ROOT / "scripts" / "workflow.py",
                _ROOT / "scripts" / "stage_context.py",
                _ROOT / "scripts" / "validate_handover.py",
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
                for path in (project / "AI_Context").glob("*.md")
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
                    "1\n"
                    f"{project}\n"
                    "Untracked Wizard\n"
                    "1\n"
                    "y\n"
                    "n\n"
                    "y\n"
                )
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            gitignore = (project / ".gitignore").read_text(encoding="utf-8")
            self.assertIn("core:git-ignore-workflow", gitignore)
            self.assertIn("/AI_Context/", gitignore)
            self.assertIn(
                "git_track_workflow = false",
                (project / "AI_Context" / "WORKFLOW_PROFILE.toml").read_text(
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
            context = project / "AI_Context"
            context.mkdir()
            (context / "PROJECT_BOARD.md").write_text(
                "# User Board\n\nDo not replace.\n", encoding="utf-8"
            )

            result = self._attach_generic(project)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            agents = (project / "AGENTS.md").read_text(encoding="utf-8")
            readme = (project / "README.md").read_text(encoding="utf-8")
            board = (context / "PROJECT_BOARD.md").read_text(encoding="utf-8")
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
            profile_text = (project / "AI_Context" / "WORKFLOW_PROFILE.toml").read_text(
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
            profile_text = (project / "AI_Context" / "WORKFLOW_PROFILE.toml").read_text(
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
            self.assertTrue((project / "AI_Context" / "WORKFLOW_CONFLICTS.md").is_file())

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
            self.assertIn("workflow.py create", json.loads(result.stdout)["error"])

    def test_wizard_create_empty_unity_prompts_for_protected_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "unity-wizard"
            project.mkdir()
            self._make_unity(project, include_test_framework=False)
            result = _run(
                stdin=(
                    "1\n"
                    f"{project}\n"
                    "Unity Wizard\n"
                    "3\n"
                    "n\n"
                    "y\n"
                    "y\n"
                    "y\n"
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
            self.assertNotIn("AI_Context/", untracked)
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

    def test_wizard_can_disable_git_track_workflow(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "wizard-untracked"
            result = _run(
                stdin=(
                    "1\n"
                    f"{project}\n"
                    "Untracked Wizard\n"
                    "1\n"
                    "y\n"
                    "n\n"
                    "y\n"
                )
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            gitignore = (project / ".gitignore").read_text(encoding="utf-8")
            self.assertIn("core:git-ignore-workflow", gitignore)
            self.assertIn("/AI_Context/", gitignore)
            self.assertIn(
                "git_track_workflow = false",
                (project / "AI_Context" / "WORKFLOW_PROFILE.toml").read_text(
                    encoding="utf-8"
                ),
            )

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
            self.assertEqual(tracked_candidates, {".gitignore", "README.md"})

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
                (project / "AI_Context" / "WORKFLOW_PROFILE.toml").read_text(
                    encoding="utf-8"
                ),
            )

            (project / "scripts" / "stage_context.py").write_text(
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
            self.assertTrue((project / "AI_Context" / "WORKFLOW_CONFLICTS.md").is_file())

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
            lock_text = (project / "AI_Context" / "WORKFLOW_LOCK.toml").read_text(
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

    def test_wizard_can_disable_git_track_workflow(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "wizard-untracked"
            result = _run(
                stdin=(
                    "1\n"
                    f"{project}\n"
                    "Untracked Wizard\n"
                    "1\n"
                    "y\n"
                    "n\n"
                    "y\n"
                )
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            gitignore = (project / ".gitignore").read_text(encoding="utf-8")
            self.assertIn("core:git-ignore-workflow", gitignore)
            self.assertIn("/AI_Context/", gitignore)
            self.assertIn(
                "git_track_workflow = false",
                (project / "AI_Context" / "WORKFLOW_PROFILE.toml").read_text(
                    encoding="utf-8"
                ),
            )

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
            self.assertEqual(tracked_candidates, {".gitignore", "README.md"})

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
                (project / "AI_Context" / "WORKFLOW_PROFILE.toml").read_text(
                    encoding="utf-8"
                ),
            )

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
                [sys.executable, str(project / "scripts" / "workflow.py"), "sync", str(project), "--check", "--json"],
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
                    str(project / "scripts" / "workflow.py"),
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
            lock_path = project / "AI_Context" / "WORKFLOW_LOCK.toml"
            raw = lock_path.read_text(encoding="utf-8")
            head = raw.split("[[seeded_files]]", 1)[0]
            lock_path.write_text(head, encoding="utf-8")

            status = _run("status", str(project), "--json")
            self.assertEqual(status.returncode, 0, status.stdout + status.stderr)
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
                (project / "AI_Context" / "WORKFLOW_PROFILE.toml").read_text(
                    encoding="utf-8"
                ),
            )


if __name__ == "__main__":
    unittest.main()
