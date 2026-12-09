"""Read-only workflow status and offline doctor checks."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
from typing import Any

from . import KIT_VERSION, WORKFLOW_VERSION
from .errors import DoctorError, UsageError
from .lockfile import (
    ManagedFileRecord,
    SeededFileRecord,
    legacy_context_error,
    read_lock,
    read_profile,
)
from .merge import extract_managed_block, has_git_lfs, sha256_bytes, target_path

_CORE_SKILLS = {
    "planner-orchestrator",
    "secretary-router",
    "software-architect",
    "watchdog-inspector",
    "worker-engine",
}
_UNITY_SKILLS = {
    "game-systems-designer",
    "unity2d-architect",
}
_EXPECTED_SKILLS = _CORE_SKILLS | _UNITY_SKILLS
_OBSOLETE_SKILLS = {"task-brief-writer"}


def _expected_skills_for_layers(layers: tuple[str, ...]) -> set[str]:
    expected = set(_CORE_SKILLS)
    if "unity2d" in layers:
        expected |= _UNITY_SKILLS
    return expected


_KNOWLEDGE_PLACEHOLDER_MARKERS: dict[str, tuple[str, ...]] = {
    "AgentContext/Knowledge/Architecture.md": ("<待填写>", "<用可观察行为描述核心定位。>"),
    "AgentContext/Knowledge/ModuleMap.md": ("`<path>`", "`<module>`", "`<responsibility>`"),
}


def _find_knowledge_placeholders(project_root: Path) -> list[str]:
    unfilled: list[str] = []
    for rel, markers in _KNOWLEDGE_PLACEHOLDER_MARKERS.items():
        path = project_root / rel
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if any(marker in text for marker in markers):
            unfilled.append(rel)
    return unfilled


def _has_completed_or_multiple_tasks(project_root: Path) -> bool:
    tasks_dir = project_root / "AgentContext" / "Tasks"
    if not tasks_dir.is_dir():
        return False
    task_dirs = [
        child for child in tasks_dir.iterdir()
        if child.is_dir() and child.name != "Templates"
    ]
    if len(task_dirs) >= 2:
        return True
    return any((d / "Acceptance.md").is_file() for d in task_dirs)


def _managed_record_state(project_root: Path, record: ManagedFileRecord) -> str:
    path = target_path(project_root, record.path)
    if not path.is_file():
        return "missing"
    data = path.read_bytes()
    if record.ownership == "MANAGED_BLOCK" and record.block_id:
        try:
            text = data.decode("utf-8")
            fragment = extract_managed_block(text, record.path, record.block_id)
        except (UnicodeDecodeError, UsageError):
            return "invalid"
        if fragment is None:
            return "invalid"
        current_fragment = sha256_bytes(fragment.encode("utf-8"))
        if current_fragment != record.fragment_sha256:
            return "modified"
    if sha256_bytes(data) == record.sha256:
        return "clean"
    if record.ownership == "MANAGED_BLOCK":
        return "user-edited-outside-managed-block"
    return "modified"


def _seeded_record_state(project_root: Path, record: SeededFileRecord) -> str:
    """Inspect a tracked SEEDED file without treating user edits as drift."""
    path = target_path(project_root, record.path)
    if not path.is_file():
        return "missing"
    if sha256_bytes(path.read_bytes()) == record.sha256:
        return "clean"
    return "customized"


def project_status(project_root: Path) -> dict[str, Any]:
    project_root = project_root.resolve()
    profile = read_profile(project_root)
    lock = read_lock(project_root)
    counts = {
        "clean": 0,
        "modified": 0,
        "missing": 0,
        "invalid": 0,
        "user-edited-outside-managed-block": 0,
    }
    details: list[dict[str, str]] = []
    for record in lock.files:
        state = _managed_record_state(project_root, record)
        counts[state] += 1
        details.append(
            {
                "path": record.path,
                "ownership": record.ownership,
                "block_id": record.block_id or "",
                "state": state,
            }
        )
    status = "ok"
    if counts["modified"] or counts["missing"] or counts["invalid"]:
        status = "drifted"
    seeded_counts = {"clean": 0, "customized": 0, "missing": 0}
    seeded_details: list[dict[str, str]] = []
    for record in lock.seeded_files:
        state = _seeded_record_state(project_root, record)
        seeded_counts[state] += 1
        seeded_details.append({"path": record.path, "state": state})
    return {
        "status": status,
        "project": str(project_root),
        "project_name": profile.name,
        "workflow_version": lock.workflow_version,
        "kit_version": lock.kit_version,
        "profile_hash": lock.profile_hash,
        "layers": list(lock.layers),
        "layer_versions": list(lock.layer_versions),
        "counts": counts,
        "files": details,
        "seeded_counts": seeded_counts,
        "seeded_files": seeded_details,
    }


def doctor_project(project_root: Path) -> dict[str, Any]:
    project_root = project_root.resolve()
    errors: list[str] = []
    warnings: list[str] = []
    try:
        profile = read_profile(project_root)
        lock = read_lock(project_root)
    except UsageError as exc:
        raise DoctorError(str(exc)) from exc

    if lock.workflow_version != WORKFLOW_VERSION:
        errors.append(
            f"workflow lock 版本为 {lock.workflow_version}，期望 {WORKFLOW_VERSION}"
        )
    if lock.kit_version != KIT_VERSION:
        warnings.append(f"kit 版本为 {lock.kit_version}，当前为 {KIT_VERSION}")
    if tuple(profile.layers) != tuple(lock.layers):
        errors.append("WorkflowProfile layers 与 WorkflowLock layers 不一致")
    if profile.name != lock.project_name:
        errors.append("WorkflowProfile name 与 WorkflowLock project_name 不一致")

    for record in lock.files:
        state = _managed_record_state(project_root, record)
        if state == "user-edited-outside-managed-block":
            warnings.append(f"{record.path}: 托管块外存在用户编辑")
        elif state != "clean":
            errors.append(f"{record.path}: {state}")

    for seeded in lock.seeded_files:
        try:
            target_path(project_root, seeded.path)
        except UsageError as exc:
            errors.append(f"WorkflowLock.toml seeded_files 非法路径：{exc}")

    required = [
        "AGENTS.md",
        "AgentContext/ProjectBoard.md",
        "AgentContext/Workflow/WorkflowProfile.toml",
        "AgentContext/Workflow/WorkflowLock.toml",
        "AgentContext/Workflow/RoleModelPolicy.md",
        "AgentContext/Workflow/Metrics.md",
        "AgentContext/Knowledge/Architecture.md",
        "AgentContext/Knowledge/ModuleMap.md",
        "AgentContext/Knowledge/BuildAndTest.md",
        "AgentContext/Knowledge/Dependencies.md",
        "AgentContext/Knowledge/DecisionLog.md",
        "AgentContext/Knowledge/KnownIssues.md",
        "AgentContext/Tasks/Templates/TaskBrief.md",
        "AgentContext/Tasks/Templates/Plan-v01.md",
        "scripts/workflow-cli.py",
        "scripts/workflow_kit/stage_context.py",
        "scripts/workflow_kit/task_delete.py",
        "scripts/workflow_kit/task_new.py",
        "scripts/workflow_kit/validate_handover.py",
        "scripts/workflow_kit/verify.py",
    ]
    for relative in required:
        if not (project_root / relative).is_file():
            errors.append(f"缺少必需文件：{relative}")

    skill_root = project_root / ".agents" / "skills"
    skills = {path.name for path in skill_root.iterdir()} if skill_root.is_dir() else set()
    expected_skills = _expected_skills_for_layers(lock.layers)
    missing_skills = sorted(expected_skills - skills)
    obsolete_present = sorted(skills & _OBSOLETE_SKILLS)
    extra_skills = sorted(skills - expected_skills - _OBSOLETE_SKILLS)
    if missing_skills:
        errors.append(
            f".agents/skills 缺少 {WORKFLOW_VERSION} 技能：{missing_skills}"
        )
    if obsolete_present:
        warnings.append(
            f".agents/skills 存在已废弃技能（建议运行 reinstall 清理）：{obsolete_present}"
        )
    if extra_skills:
        warnings.append(f".agents/skills 含额外/跨层技能：{extra_skills}")

    if "unity2d" in lock.layers:
        for relative in (
            "Assets",
            "ProjectSettings/ProjectVersion.txt",
            "Packages/manifest.json",
        ):
            if not (project_root / relative).exists():
                errors.append(f"Unity 项目标记缺失：{relative}")
        if profile.git_lfs:
            attrs = project_root / ".gitattributes"
            if not attrs.is_file() or "filter=lfs" not in attrs.read_text(
                encoding="utf-8", errors="replace"
            ):
                errors.append(".gitattributes 缺少 Unity Git LFS 规则（filter=lfs）")
            if (project_root / ".git").exists():
                if not has_git_lfs():
                    warnings.append("已启用 git_lfs 但本机未检测到 git-lfs")
                elif shutil.which("git") is not None:
                    check = subprocess.run(
                        ["git", "-C", str(project_root), "config", "--get", "filter.lfs.smudge"],
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        capture_output=True,
                        check=False,
                    )
                    if check.returncode != 0 or not check.stdout.strip():
                        warnings.append(
                            "Git LFS 过滤器未启用；请运行 git lfs install --local"
                        )

    if "python" in lock.layers:
        pyproject = project_root / "pyproject.toml"
        if pyproject.is_file():
            text = pyproject.read_text(encoding="utf-8", errors="replace")
            if "AgentContext" not in text:
                warnings.append(
                    "pyproject.toml 未显式排除 AgentContext；请人工确认 Ruff/mypy/pytest 隔离"
                )

    if "node-web" in lock.layers:
        pkg_candidates = (
            project_root / "package.json",
            project_root / "frontend" / "package.json",
            project_root / "web" / "package.json",
        )
        if not any(candidate.is_file() for candidate in pkg_candidates):
            warnings.append(
                "已启用 node-web 层但未检测到 package.json（根目录 / frontend/ / web/）"
            )

    legacy_v4_dir = project_root / "AgentContext" / "Workflow" / "LegacyV4"
    legacy_v4_files = (
        sorted(
            p.relative_to(project_root).as_posix()
            for p in legacy_v4_dir.rglob("*")
            if p.is_file()
        )
        if legacy_v4_dir.is_dir()
        else []
    )
    if legacy_v4_files:
        warnings.append(
            f"AgentContext/Workflow/LegacyV4/ 仍有 {len(legacy_v4_files)} 个旧版待合并文档（建议合并至 Knowledge/ 后清理）"
        )

    knowledge_placeholders = _find_knowledge_placeholders(project_root)
    if knowledge_placeholders and _has_completed_or_multiple_tasks(project_root):
        warnings.append(
            "静态知识库仍含空白模板占位符（"
            + ", ".join(knowledge_placeholders)
            + "）；建议唤醒 Secretary 初始化回填，避免每次 Planner 重复扫描全仓"
        )

    return {
        "status": "fail" if errors else ("warn" if warnings else "ok"),
        "project": str(project_root),
        "workflow_version": lock.workflow_version,
        "kit_version": lock.kit_version,
        "errors": errors,
        "warnings": warnings,
        "knowledge_placeholders": knowledge_placeholders,
    }
