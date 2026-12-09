"""Lifecycle helpers for workflow backup, removal, and reinstall preparation."""

from __future__ import annotations

import re
import tomllib
import zipfile
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Iterable

from .assembly import AssemblyResult, apply_changes, assemble_project
from .errors import UsageError
from .lockfile import (
    CONFLICTS_PATH,
    LEGACY_DIR,
    LEGACY_LOCK_PATH,
    LEGACY_PROFILE_PATH,
    LEGACY_V4_CONFLICTS_PATH,
    LEGACY_V4_LOCK_PATH,
    LEGACY_V4_PROFILE_PATH,
    LOCK_PATH,
    PROFILE_PATH,
    ManagedFileRecord,
    ProjectProfile,
    SeededFileRecord,
    WorkflowLock,
    read_lock,
)
from .merge import (
    decode_text,
    git_worktree_dirty,
    normalize_relpath,
    sha256_bytes,
    strip_all_managed_blocks,
    target_path,
)

WORKFLOW_CONTEXT_DIR = "AgentContext"
LEGACY_V4_STAGE_DIR = "AgentContext/Workflow/LegacyV4"
V4_DIRECT_KNOWLEDGE_DOCS: tuple[str, ...] = (
    "AgentContext/Architecture.md",
    "AgentContext/ModuleMap.md",
    "AgentContext/Dependencies.md",
    "AgentContext/DecisionLog.md",
    "AgentContext/KnownIssues.md",
)
V4_FLAT_DOCS: tuple[str, ...] = (
    *V4_DIRECT_KNOWLEDGE_DOCS,
    "AgentContext/BuildAndTest.md",
    "AgentContext/Metrics.md",
    "AgentContext/ProjectOverview.md",
    "AgentContext/CodingStandards.md",
    "AgentContext/AgentReadme.md",
)
OBSOLETE_SKILL_DIRS: tuple[str, ...] = ("task-brief-writer",)
KNOWN_SKILL_DIRS: tuple[str, ...] = (
    "secretary-router",
    "planner-orchestrator",
    "worker-engine",
    "watchdog-inspector",
    "task-brief-writer",
    "software-architect",
    "unity2d-architect",
    "game-systems-designer",
)
LEGACY_SCRIPTS: tuple[str, ...] = (
    "scripts/workflow.py",
    "scripts/stage_context.py",
    "scripts/validate_handover.py",
)
HOST_CANDIDATES: tuple[str, ...] = (
    "AGENTS.md",
    "CLAUDE.md",
    "README.md",
    ".gitignore",
    ".gitattributes",
    ".editorconfig",
)
_MARKER_RE = re.compile(r"BEGIN AGENT_WORKFLOW_KIT:([^\s>]+)")


@dataclass(frozen=True)
class BackupResult:
    status: str
    project_root: Path
    backup_path: Path
    files: tuple[str, ...]
    dry_run: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "project_root": str(self.project_root),
            "backup_path": str(self.backup_path),
            "file_count": len(self.files),
            "files": list(self.files),
            "dry_run": self.dry_run,
        }


@dataclass(frozen=True)
class RemoveResult:
    status: str
    project_root: Path
    removals: tuple[str, ...]
    updates: tuple[str, ...]
    preserved: tuple[str, ...]
    backup_path: Path | None = None
    dry_run: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "project_root": str(self.project_root),
            "removals": list(self.removals),
            "updates": list(self.updates),
            "preserved": list(self.preserved),
            "backup_path": str(self.backup_path) if self.backup_path else None,
            "dry_run": self.dry_run,
        }


def _should_skip_relpath(rel: str) -> bool:
    parts = Path(rel).parts
    if any(part in {"__pycache__", ".git"} for part in parts):
        return True
    return rel.endswith((".pyc", ".pyo"))


def _iter_tree_relpaths(project_root: Path, rel_dir: str) -> list[str]:
    base = project_root / rel_dir
    if not base.is_dir():
        return []
    found: list[str] = []
    for path in sorted(base.rglob("*")):
        if not path.is_file():
            continue
        rel = normalize_relpath(path.relative_to(project_root).as_posix())
        if not _should_skip_relpath(rel):
            found.append(rel)
    return found


def _has_managed_markers(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return False
    return bool(_MARKER_RE.search(text))


def _load_lock_entries(project_root: Path) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = []
    for rel in (LOCK_PATH, LEGACY_V4_LOCK_PATH, LEGACY_LOCK_PATH):
        path = project_root / rel
        if not path.is_file():
            continue
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError:
            continue
        managed = data.get("managed_files")
        if isinstance(managed, list):
            entries.extend(item for item in managed if isinstance(item, dict))
    return entries


def _read_lock_file_best_effort(lock_file: Path) -> WorkflowLock | None:
    """Parse a v5 or v4 WorkflowLock.toml for reinstall obsolete-artifact cleanup."""
    if not lock_file.is_file():
        return None
    try:
        data = tomllib.loads(lock_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None
    files: list[ManagedFileRecord] = []
    for item in data.get("managed_files", []):
        if not isinstance(item, dict) or "path" not in item or "ownership" not in item:
            continue
        files.append(
            ManagedFileRecord(
                path=str(item["path"]),
                ownership=str(item["ownership"]),
                sha256=str(item.get("sha256", "")),
                fragment_sha256=(
                    str(item["fragment_sha256"])
                    if item.get("fragment_sha256") is not None
                    else None
                ),
                block_id=(
                    str(item["block_id"]) if item.get("block_id") is not None else None
                ),
                layers=tuple(str(v) for v in item.get("layers", [])),
            )
        )
    seeded_files: list[SeededFileRecord] = []
    for item in data.get("seeded_files", []):
        if not isinstance(item, dict) or "path" not in item or "sha256" not in item:
            continue
        seeded_files.append(
            SeededFileRecord(
                path=str(item["path"]),
                sha256=str(item["sha256"]),
                layers=tuple(str(v) for v in item.get("layers", [])),
            )
        )
    layers = tuple(str(v) for v in data.get("layers", []))
    layer_versions = tuple(str(v) for v in data.get("layer_versions", []))
    return WorkflowLock(
        kit_version=str(data.get("kit_version", "")),
        workflow_version=str(data.get("workflow_version", "")),
        project_name=str(data.get("project_name", "")),
        profile_hash=str(data.get("profile_hash", "")),
        layers=layers,
        layer_versions=layer_versions,
        files=tuple(files),
        seeded_files=tuple(seeded_files),
    )


def _is_preserved_context_file(rel: str) -> bool:
    normalized = normalize_relpath(rel)
    if normalized in {
        PROFILE_PATH,
        LOCK_PATH,
        CONFLICTS_PATH,
        LEGACY_V4_PROFILE_PATH,
        LEGACY_V4_LOCK_PATH,
        LEGACY_V4_CONFLICTS_PATH,
        LEGACY_PROFILE_PATH,
        LEGACY_LOCK_PATH,
        f"{LEGACY_DIR}/WORKFLOW_CONFLICTS.md",
    }:
        return False
    return normalized.startswith(f"{WORKFLOW_CONTEXT_DIR}/") or normalized.startswith(f"{LEGACY_DIR}/")


def collect_workflow_artifacts(
    project_root: Path,
    *,
    keep_context: bool = False,
) -> tuple[list[str], list[str], list[str]]:
    """Collect (deletable_files, host_block_files, preserved_files) for a project."""
    root = project_root.resolve()
    deletable: set[str] = set()
    host_blocks: set[str] = set()
    preserved: set[str] = set()

    lock_entries = _load_lock_entries(root)
    for entry in lock_entries:
        raw_path = entry.get("path")
        ownership = entry.get("ownership")
        if not isinstance(raw_path, str) or not raw_path.strip():
            continue
        rel = normalize_relpath(raw_path)
        candidate = target_path(root, rel)
        if not candidate.is_file():
            continue
        if ownership == "MANAGED_BLOCK":
            if _has_managed_markers(candidate):
                host_blocks.add(rel)
        elif ownership == "KIT_OWNED":
            if keep_context and _is_preserved_context_file(rel):
                preserved.add(rel)
            else:
                deletable.add(rel)

    for rel in (
        *_iter_tree_relpaths(root, WORKFLOW_CONTEXT_DIR),
        *_iter_tree_relpaths(root, LEGACY_DIR),
    ):
        if keep_context and _is_preserved_context_file(rel):
            preserved.add(rel)
        else:
            deletable.add(rel)

    for rel in (
        "scripts/workflow-cli.py",
        *LEGACY_SCRIPTS,
        *_iter_tree_relpaths(root, "scripts/workflow_kit"),
    ):
        if (root / rel).is_file():
            deletable.add(rel)

    for skill_name in KNOWN_SKILL_DIRS:
        for rel in _iter_tree_relpaths(root, f".agents/skills/{skill_name}"):
            deletable.add(rel)

    unity_workflow_files = _iter_tree_relpaths(root, "Assets/AgentWorkflow")
    deletable.update(unity_workflow_files)
    if (unity_workflow_files or any(p.startswith("Assets/AgentWorkflow/") for p in deletable)) and (
        root / "Assets/AgentWorkflow.meta"
    ).is_file():
        deletable.add("Assets/AgentWorkflow.meta")

    for candidate_rel in HOST_CANDIDATES:
        candidate = root / candidate_rel
        if _has_managed_markers(candidate):
            host_blocks.add(candidate_rel)
            deletable.discard(candidate_rel)
        elif candidate_rel == "AGENTS.md" and candidate.is_file() and (
            (root / WORKFLOW_CONTEXT_DIR).exists() or (root / LEGACY_DIR).exists() or lock_entries
        ):
            deletable.add("AGENTS.md")

    # Never mark external host files (or preserved context docs) for full deletion.
    # When keep_context=False, workflow context files inside AgentContext/ or AI_Context/
    # must be deleted completely even if they contain managed blocks.
    protected_from_delete = {
        rel
        for rel in host_blocks
        if keep_context
        or (
            not rel.startswith(f"{WORKFLOW_CONTEXT_DIR}/")
            and not rel.startswith(f"{LEGACY_DIR}/")
        )
    }
    host_blocks &= protected_from_delete
    deletable -= protected_from_delete
    preserved -= deletable

    return sorted(deletable), sorted(host_blocks), sorted(preserved)


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def resolve_backup_destination(project_root: Path, destination: Path | None) -> Path:
    root = project_root.resolve()
    stamp = _timestamp()
    default_name = f"{root.name}-workflow-backup-{stamp}.zip"

    if destination is None:
        candidate = root.parent / default_name
    else:
        raw_dest = str(destination)
        expanded = destination.expanduser()
        if expanded.is_dir() or raw_dest.endswith(("/", "\\")):
            candidate = expanded / default_name
        else:
            candidate = expanded

    candidate = candidate.resolve()
    if candidate.exists() and destination is None:
        index = 1
        while candidate.exists():
            candidate = (root.parent / f"{root.name}-workflow-backup-{stamp}-{index}.zip").resolve()
            index += 1

    for protected_dir in (root / WORKFLOW_CONTEXT_DIR, root / LEGACY_DIR):
        protected_resolved = protected_dir.resolve()
        if candidate == protected_resolved or protected_resolved in candidate.parents:
            raise UsageError(
                f"备份文件不能存放在 {protected_dir.name}/ 目录内：{candidate}"
            )
    return candidate


def backup_workflow(
    project_root: Path,
    *,
    destination: Path | None = None,
    dry_run: bool = False,
) -> BackupResult:
    """Archive workflow artifacts and managed host files into a zip file."""
    root = project_root.resolve()
    if not root.is_dir():
        raise UsageError(f"项目目录不存在：{root}")

    deletable, host_blocks, _ = collect_workflow_artifacts(root, keep_context=False)
    archive_files = sorted(set(deletable) | set(host_blocks))
    if not archive_files:
        raise UsageError(f"未在 {root} 检测到可备份的工作流文件")

    zip_path = resolve_backup_destination(root, destination)
    if not dry_run:
        zip_path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for rel in archive_files:
                file_path = target_path(root, rel)
                if file_path.is_file():
                    zf.write(file_path, arcname=rel)

    return BackupResult(
        status="dry-run" if dry_run else "ok",
        project_root=root,
        backup_path=zip_path,
        files=tuple(archive_files),
        dry_run=dry_run,
    )


def remove_workflow(
    project_root: Path,
    *,
    keep_context: bool = False,
    backup: bool = False,
    backup_to: Path | None = None,
    dry_run: bool = False,
    allow_dirty: bool = False,
) -> RemoveResult:
    """Remove kit-owned workflow files and strip managed blocks from host files."""
    root = project_root.resolve()
    if not root.is_dir():
        raise UsageError(f"项目目录不存在：{root}")

    if not allow_dirty and not dry_run and git_worktree_dirty(root):
        raise UsageError(
            "检测到 Git 工作区存在未提交改动；请先提交/清理，或传入 --allow-dirty / --dry-run"
        )

    deletable, host_blocks, preserved = collect_workflow_artifacts(
        root, keep_context=keep_context
    )
    if not deletable and not host_blocks:
        raise UsageError(f"未在 {root} 检测到可移除的工作流文件")

    backup_path: Path | None = None
    if backup:
        backup_res = backup_workflow(root, destination=backup_to, dry_run=dry_run)
        backup_path = backup_res.backup_path

    changes: dict[str, bytes] = {}
    actual_updates: list[str] = []
    actual_deletions = set(deletable)
    for rel in host_blocks:
        host_path = target_path(root, rel)
        raw = host_path.read_bytes()
        text = decode_text(raw, rel)
        stripped, markers = strip_all_managed_blocks(text, rel)
        if markers and stripped != text:
            if rel == "AGENTS.md" and not stripped.strip():
                actual_deletions.add(rel)
            else:
                changes[rel] = stripped.encode("utf-8")
                actual_updates.append(rel)

    if not dry_run:
        apply_changes(root, changes, deletions=actual_deletions)

    return RemoveResult(
        status="dry-run" if dry_run else "ok",
        project_root=root,
        removals=tuple(sorted(actual_deletions)),
        updates=tuple(sorted(actual_updates)),
        preserved=tuple(preserved),
        backup_path=backup_path,
        dry_run=dry_run,
    )


def read_reinstall_seed(project_root: Path) -> ProjectProfile | None:
    """Best-effort profile extraction from v5 WorkflowProfile.toml, v4 flat, or v3 AI_Context."""
    root = project_root.resolve()
    for rel in (PROFILE_PATH, LEGACY_V4_PROFILE_PATH, LEGACY_PROFILE_PATH):
        path = root / rel
        if not path.is_file():
            continue
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError:
            continue
        raw_name = data.get("name")
        name = raw_name.strip() if isinstance(raw_name, str) and raw_name.strip() else root.name
        raw_layers = data.get("layers")
        layers: tuple[str, ...] = (
            tuple(item.strip() for item in raw_layers if isinstance(item, str) and item.strip())
            if isinstance(raw_layers, list)
            else ()
        )
        raw_params = data.get("parameters")
        variables: dict[str, str] = (
            {
                key: value
                for key, value in raw_params.items()
                if isinstance(key, str) and isinstance(value, str)
            }
            if isinstance(raw_params, dict)
            else {}
        )
        git_track = data.get("git_track_workflow")
        git_lfs = data.get("git_lfs")
        return ProjectProfile(
            name=name,
            layers=layers,
            variables=variables,
            git_track_workflow=git_track if isinstance(git_track, bool) else True,
            git_lfs=git_lfs if isinstance(git_lfs, bool) else False,
        )
    return None


def collect_legacy_cleanup_paths(
    project_root: Path, *, planned_paths: Iterable[str] = ()
) -> tuple[set[str], list[str]]:
    """Return (deletions, preserved_custom_legacy_files) when reinstalling onto an older layout."""
    root = project_root.resolve()
    deletions: set[str] = set()
    planned = {normalize_relpath(p) for p in planned_paths}

    for rel in (
        LEGACY_PROFILE_PATH,
        LEGACY_LOCK_PATH,
        f"{LEGACY_DIR}/WORKFLOW_CONFLICTS.md",
        *_iter_tree_relpaths(root, f"{LEGACY_DIR}/TASKS/_templates"),
        *_iter_tree_relpaths(root, f"{LEGACY_DIR}/Tasks/Templates"),
        *LEGACY_SCRIPTS,
    ):
        if (root / rel).is_file() and rel not in planned:
            deletions.add(rel)

    legacy_lock = root / LEGACY_LOCK_PATH
    if legacy_lock.is_file():
        try:
            data = tomllib.loads(legacy_lock.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError:
            data = {}
        managed = data.get("managed_files")
        if isinstance(managed, list):
            for item in managed:
                if not isinstance(item, dict):
                    continue
                raw_path = item.get("path")
                ownership = item.get("ownership")
                if not isinstance(raw_path, str) or ownership != "KIT_OWNED":
                    continue
                rel = normalize_relpath(raw_path)
                if rel not in planned and (root / rel).is_file():
                    deletions.add(rel)
        seeded = data.get("seeded_files")
        if isinstance(seeded, list):
            for item in seeded:
                if not isinstance(item, dict):
                    continue
                raw_path = item.get("path")
                expected_sha = item.get("sha256")
                if not isinstance(raw_path, str) or not isinstance(expected_sha, str):
                    continue
                rel = normalize_relpath(raw_path)
                if not rel.startswith(f"{LEGACY_DIR}/") or rel in planned:
                    continue
                candidate = root / rel
                if candidate.is_file() and sha256_bytes(candidate.read_bytes()) == expected_sha:
                    deletions.add(rel)

    preserved_legacy = [
        rel for rel in _iter_tree_relpaths(root, LEGACY_DIR) if rel not in deletions
    ]
    return deletions, preserved_legacy


def remaining_legacy_files(project_root: Path) -> list[str]:
    """Return any legacy AI_Context files still present on disk."""
    return _iter_tree_relpaths(project_root.resolve(), LEGACY_DIR)


def remaining_v4_legacy_files(project_root: Path) -> list[str]:
    """Return any migrated v4 flat context files staged in Workflow/LegacyV4/."""
    return _iter_tree_relpaths(project_root.resolve(), LEGACY_V4_STAGE_DIR)


def _plan_v4_flat_migration(
    root: Path,
    v4_lock: WorkflowLock | None,
) -> tuple[dict[str, bytes], set[str]]:
    """Stage user-customized v4 flat docs under Workflow/LegacyV4/ and clean obsolete v4 root files."""
    if not (
        (root / LEGACY_V4_PROFILE_PATH).is_file()
        or (root / LEGACY_V4_LOCK_PATH).is_file()
    ):
        return {}, set()

    staged_moves: dict[str, bytes] = {}
    deletions: set[str] = set()

    for rel in (
        LEGACY_V4_PROFILE_PATH,
        LEGACY_V4_LOCK_PATH,
        LEGACY_V4_CONFLICTS_PATH,
        "AgentContext/Evidence/.gitkeep",
    ):
        if (root / rel).is_file():
            deletions.add(rel)

    unmodified_hashes: dict[str, set[str]] = {}
    if v4_lock is not None:
        for seeded in v4_lock.seeded_files:
            unmodified_hashes.setdefault(seeded.path, set()).add(seeded.sha256)
        for managed in v4_lock.files:
            unmodified_hashes.setdefault(managed.path, set()).add(managed.sha256)

    for rel in V4_FLAT_DOCS:
        candidate = root / rel
        if not candidate.is_file():
            continue
        raw = candidate.read_bytes()
        current_sha = sha256_bytes(raw)
        known_shas = unmodified_hashes.get(rel, set())
        deletions.add(rel)
        if current_sha in known_shas:
            continue
        if rel in V4_DIRECT_KNOWLEDGE_DOCS:
            direct_dest = f"AgentContext/Knowledge/{candidate.name}"
            if not (root / direct_dest).is_file():
                staged_moves[direct_dest] = raw
                continue
        dest_rel = f"{LEGACY_V4_STAGE_DIR}/{candidate.name}"
        staged_moves[dest_rel] = raw

    return staged_moves, deletions


def reinstall_workflow(
    *,
    kit_root: Path,
    target_root: Path,
    project_name: str | None = None,
    layers: Iterable[str] = (),
    variables: dict[str, str] | None = None,
    extra_profile_roots: tuple[Path, ...] = (),
    git_track_workflow: bool | None = None,
    git_lfs: bool | None = None,
    accept_protected: bool = False,
    with_seeded: bool = False,
    backup: bool = False,
    backup_to: Path | None = None,
    dry_run: bool = False,
    allow_dirty: bool = False,
) -> tuple[AssemblyResult, Path | None]:
    """Perform a clean reinstall over an existing v5, v4 flat, or legacy AI_Context project."""
    root = target_root.resolve()
    if not root.is_dir():
        raise UsageError(f"目标目录不存在：{root}")

    seed = read_reinstall_seed(root)
    explicit_layers = [item.strip() for item in layers if item.strip()]
    resolved_layers = explicit_layers or (list(seed.layers) if seed and seed.layers else [])
    if not resolved_layers:
        raise UsageError("未检测到已有 WorkflowProfile；请通过 --layers 指定层，或改用 attach")

    resolved_name = (
        project_name.strip()
        if project_name and project_name.strip()
        else (seed.name if seed else root.name)
    )
    resolved_vars = dict(seed.variables if seed else {})
    if variables:
        resolved_vars.update(variables)
    resolved_git_track = (
        git_track_workflow
        if git_track_workflow is not None
        else (seed.git_track_workflow if seed else True)
    )
    resolved_git_lfs = (
        git_lfs if git_lfs is not None else (seed.git_lfs if seed else False)
    )

    if not allow_dirty and not dry_run and git_worktree_dirty(root):
        raise UsageError(
            "检测到 Git 工作区存在未提交改动；请先提交/清理，或传入 --allow-dirty / --dry-run"
        )

    backup_path: Path | None = None
    if backup:
        backup_res = backup_workflow(root, destination=backup_to, dry_run=dry_run)
        backup_path = backup_res.backup_path

    old_lock: WorkflowLock | None = None
    v4_lock: WorkflowLock | None = None
    if (root / LOCK_PATH).is_file():
        old_lock = read_lock(root)
    elif (root / LEGACY_V4_LOCK_PATH).is_file():
        v4_lock = _read_lock_file_best_effort(root / LEGACY_V4_LOCK_PATH)
        old_lock = v4_lock

    v4_moves, v4_deletions = _plan_v4_flat_migration(root, v4_lock)

    result = assemble_project(
        kit_root=kit_root,
        project_root=root,
        layer_ids=resolved_layers,
        name=resolved_name,
        variables=resolved_vars,
        extra_profile_roots=extra_profile_roots,
        mode="reinstall",
        dry_run=dry_run,
        accept_protected=accept_protected,
        allow_dirty=allow_dirty,
        update_seeded=with_seeded,
        git_track_workflow=resolved_git_track,
        git_lfs=resolved_git_lfs,
        old_lock=old_lock,
    )

    planned = set(result.additions) | set(result.updates) | set(result.skipped)
    legacy_deletions, _preserved_legacy = collect_legacy_cleanup_paths(
        root, planned_paths=planned
    )
    obsolete_skill_deletions: set[str] = set()
    for skill_name in OBSOLETE_SKILL_DIRS:
        for rel in _iter_tree_relpaths(root, f".agents/skills/{skill_name}"):
            if rel not in planned:
                obsolete_skill_deletions.add(rel)

    extra_deletions = (legacy_deletions | v4_deletions | obsolete_skill_deletions) - planned
    extra_changes = dict(v4_moves)

    if extra_changes or extra_deletions:
        if not dry_run:
            apply_changes(root, extra_changes, deletions=extra_deletions)
        merged_additions = sorted(set(result.additions) | set(extra_changes))
        merged_removals = sorted(set(result.removals) | extra_deletions)
        merged_changes = sorted(set(result.changes) | set(extra_changes) | extra_deletions)
        result = replace(
            result,
            changes=merged_changes,
            additions=merged_additions,
            removals=merged_removals,
        )

    return result, backup_path
