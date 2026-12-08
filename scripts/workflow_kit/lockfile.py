"""Read and write the tracked workflow profile and lock files."""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import LOCK_SCHEMA_VERSION, PROFILE_SCHEMA_VERSION, WORKFLOW_VERSION
from .errors import UsageError

PROFILE_PATH = "AgentContext/Workflow/WorkflowProfile.toml"
LOCK_PATH = "AgentContext/Workflow/WorkflowLock.toml"
CONFLICTS_PATH = "AgentContext/Workflow/WorkflowConflicts.md"
LEGACY_V4_PROFILE_PATH = "AgentContext/WorkflowProfile.toml"
LEGACY_V4_LOCK_PATH = "AgentContext/WorkflowLock.toml"
LEGACY_V4_CONFLICTS_PATH = "AgentContext/WorkflowConflicts.md"
LEGACY_DIR = "AI_Context"
LEGACY_PROFILE_PATH = "AI_Context/WORKFLOW_PROFILE.toml"
LEGACY_LOCK_PATH = "AI_Context/WORKFLOW_LOCK.toml"


def legacy_context_error(project_root: Path) -> str | None:
    """Return an explicit migration hint if an older v4 flat or v3 AI_Context layout is present."""
    if (project_root / PROFILE_PATH).is_file() or (project_root / LOCK_PATH).is_file():
        return None
    if (
        (project_root / LEGACY_V4_PROFILE_PATH).is_file()
        or (project_root / LEGACY_V4_LOCK_PATH).is_file()
    ):
        return (
            "检测到旧版 v4.x 扁平 AgentContext/ 目录布局；v5.0 已切换为四域分层"
            "（AgentContext/Workflow/WorkflowProfile.toml、Knowledge/、Tasks/）。"
            "请先运行 `python scripts/workflow-cli.py reinstall <project> --backup` 升级"
            "（详见 docs/MigrationV4ToV5.md）。"
        )
    if (project_root / "AgentContext" / "Workflow").is_dir():
        return None
    if (
        (project_root / LEGACY_PROFILE_PATH).is_file()
        or (project_root / LEGACY_LOCK_PATH).is_file()
        or (project_root / LEGACY_DIR).is_dir()
    ):
        return (
            "检测到旧版 AI_Context/ 目录布局；v5.0 已切换为四域分层 AgentContext/"
            "（AgentContext/Workflow/WorkflowProfile.toml 等）。"
            "请运行 `python scripts/workflow-cli.py reinstall <project> --backup` 升级"
            "（详见 docs/MigrationV4ToV5.md）。"
        )
    return None


def _toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _toml_array(values: list[str]) -> str:
    return "[" + ", ".join(_toml_string(value) for value in values) + "]"


@dataclass(frozen=True)
class ProjectProfile:
    name: str
    layers: tuple[str, ...]
    variables: dict[str, str] = field(default_factory=dict)
    git_track_workflow: bool = True
    git_lfs: bool = False


@dataclass(frozen=True)
class ManagedFileRecord:
    path: str
    ownership: str
    sha256: str
    fragment_sha256: str | None
    block_id: str | None
    layers: tuple[str, ...]


@dataclass(frozen=True)
class SeededFileRecord:
    """Initial baseline record for a SEEDED template file."""

    path: str
    sha256: str
    layers: tuple[str, ...]


@dataclass(frozen=True)
class WorkflowLock:
    kit_version: str
    workflow_version: str
    project_name: str
    profile_hash: str
    layers: tuple[str, ...]
    layer_versions: tuple[str, ...]
    files: tuple[ManagedFileRecord, ...]
    seeded_files: tuple[SeededFileRecord, ...] = ()


def render_profile(profile: ProjectProfile) -> str:
    lines = [
        f"schema_version = {PROFILE_SCHEMA_VERSION}",
        f"workflow_version = {_toml_string(WORKFLOW_VERSION)}",
        f"name = {_toml_string(profile.name)}",
        f"layers = {_toml_array(list(profile.layers))}",
    ]
    if not profile.git_track_workflow:
        lines.append("git_track_workflow = false")
    if profile.git_lfs:
        lines.append("git_lfs = true")
    lines.extend(
        [
            "",
            "[parameters]",
        ]
    )
    if profile.variables:
        lines.extend(
            f"{key} = {_toml_string(value)}"
            for key, value in sorted(profile.variables.items())
        )
    else:
        lines.append("# 无额外参数")
    return "\n".join(lines) + "\n"


def render_lock(lock: WorkflowLock) -> str:
    lines = [
        f"schema_version = {LOCK_SCHEMA_VERSION}",
        f"kit_version = {_toml_string(lock.kit_version)}",
        f"workflow_version = {_toml_string(lock.workflow_version)}",
        f"project_name = {_toml_string(lock.project_name)}",
        f"profile_hash = {_toml_string(lock.profile_hash)}",
        f"layers = {_toml_array(list(lock.layers))}",
        f"layer_versions = {_toml_array(list(lock.layer_versions))}",
        "",
    ]
    for record in sorted(lock.files, key=lambda item: (item.path, item.block_id or "")):
        lines.append("[[managed_files]]")
        lines.append(f"path = {_toml_string(record.path)}")
        lines.append(f"ownership = {_toml_string(record.ownership)}")
        lines.append(f"sha256 = {_toml_string(record.sha256)}")
        if record.fragment_sha256 is not None:
            lines.append(f"fragment_sha256 = {_toml_string(record.fragment_sha256)}")
        if record.block_id is not None:
            lines.append(f"block_id = {_toml_string(record.block_id)}")
        lines.append(f"layers = {_toml_array(list(record.layers))}")
        lines.append("")
    for seeded in sorted(lock.seeded_files, key=lambda item: item.path):
        lines.append("[[seeded_files]]")
        lines.append(f"path = {_toml_string(seeded.path)}")
        lines.append(f"sha256 = {_toml_string(seeded.sha256)}")
        lines.append(f"layers = {_toml_array(list(seeded.layers))}")
        lines.append("")
    return "\n".join(lines)


def read_profile(project_root: Path) -> ProjectProfile:
    path = project_root / PROFILE_PATH
    if not path.is_file():
        legacy_msg = legacy_context_error(project_root)
        if legacy_msg:
            raise UsageError(legacy_msg)
        raise UsageError(f"项目未装配 {WORKFLOW_VERSION} workflow profile：{path}")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise UsageError(f"WorkflowProfile.toml 无效：{exc}") from exc
    if data.get("schema_version") != PROFILE_SCHEMA_VERSION:
        raise UsageError("WorkflowProfile.toml schema_version 不兼容")
    if data.get("workflow_version") != WORKFLOW_VERSION:
        raise UsageError(
            f"项目 workflow_version 必须是 {WORKFLOW_VERSION}，"
            f"收到 {data.get('workflow_version')!r}"
        )
    name = data.get("name")
    layers = data.get("layers")
    git_track_workflow = data.get("git_track_workflow", True)
    git_lfs = data.get("git_lfs", False)
    parameters = data.get("parameters", {})
    if not isinstance(name, str) or not name.strip():
        raise UsageError("WorkflowProfile.toml name 必须是非空字符串")
    if not isinstance(layers, list) or not all(isinstance(item, str) for item in layers):
        raise UsageError("WorkflowProfile.toml layers 必须是字符串数组")
    if not isinstance(git_track_workflow, bool):
        raise UsageError("WorkflowProfile.toml git_track_workflow 必须是布尔值")
    if not isinstance(git_lfs, bool):
        raise UsageError("WorkflowProfile.toml git_lfs 必须是布尔值")
    if not isinstance(parameters, dict) or not all(
        isinstance(key, str) and isinstance(value, str)
        for key, value in parameters.items()
    ):
        raise UsageError("WorkflowProfile.toml parameters 必须是字符串键值表")
    return ProjectProfile(
        name=name,
        layers=tuple(layers),
        variables=dict(parameters),
        git_track_workflow=git_track_workflow,
        git_lfs=git_lfs,
    )


def read_lock(project_root: Path) -> WorkflowLock:
    path = project_root / LOCK_PATH
    if not path.is_file():
        legacy_msg = legacy_context_error(project_root)
        if legacy_msg:
            raise UsageError(legacy_msg)
        raise UsageError(f"项目缺少 workflow lock：{path}")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise UsageError(f"WorkflowLock.toml 无效：{exc}") from exc
    if data.get("schema_version") != LOCK_SCHEMA_VERSION:
        raise UsageError("WorkflowLock.toml schema_version 不兼容")
    profile_hash = data.get("profile_hash")
    if not isinstance(profile_hash, str) or re.fullmatch(
        r"sha256:[0-9a-f]{64}", profile_hash
    ) is None:
        raise UsageError("WorkflowLock.toml profile_hash 非法")
    layers = data.get("layers", [])
    layer_versions = data.get("layer_versions", [])
    if (
        not isinstance(layers, list)
        or not isinstance(layer_versions, list)
        or len(layers) != len(layer_versions)
        or not all(isinstance(value, str) for value in layers + layer_versions)
    ):
        raise UsageError("WorkflowLock.toml layers/layer_versions 不一致")
    files: list[ManagedFileRecord] = []
    for item in data.get("managed_files", []):
        if not isinstance(item, dict):
            raise UsageError("WorkflowLock.toml managed_files 项必须是表")
        files.append(
            ManagedFileRecord(
                path=str(item["path"]),
                ownership=str(item["ownership"]),
                sha256=str(item["sha256"]),
                fragment_sha256=(
                    str(item["fragment_sha256"])
                    if item.get("fragment_sha256") is not None
                    else None
                ),
                block_id=(
                    str(item["block_id"]) if item.get("block_id") is not None else None
                ),
                layers=tuple(str(value) for value in item.get("layers", [])),
            )
        )
    seeded_files: list[SeededFileRecord] = []
    for item in data.get("seeded_files", []):
        if not isinstance(item, dict):
            raise UsageError("WorkflowLock.toml seeded_files 项必须是表")
        seeded_files.append(
            SeededFileRecord(
                path=str(item["path"]),
                sha256=str(item["sha256"]),
                layers=tuple(str(value) for value in item.get("layers", [])),
            )
        )
    return WorkflowLock(
        kit_version=str(data.get("kit_version", "")),
        workflow_version=str(data.get("workflow_version", "")),
        project_name=str(data.get("project_name", "")),
        profile_hash=profile_hash,
        layers=tuple(layers),
        layer_versions=tuple(layer_versions),
        files=tuple(files),
        seeded_files=tuple(seeded_files),
    )


def lock_by_key(lock: WorkflowLock | None) -> dict[tuple[str, str], ManagedFileRecord]:
    if lock is None:
        return {}
    return {
        (record.path, record.block_id or ""): record
        for record in lock.files
    }


def seeded_by_path(lock: WorkflowLock | None) -> dict[str, SeededFileRecord]:
    """Return seeded baseline records indexed by normalized relative path."""
    if lock is None:
        return {}
    return {record.path: record for record in lock.seeded_files}


def lock_to_dict(lock: WorkflowLock) -> dict[str, Any]:
    return {
        "kit_version": lock.kit_version,
        "workflow_version": lock.workflow_version,
        "project_name": lock.project_name,
        "profile_hash": lock.profile_hash,
        "layers": list(lock.layers),
        "layer_versions": list(lock.layer_versions),
        "files": [record.__dict__ for record in lock.files],
        "seeded_files": [record.__dict__ for record in lock.seeded_files],
    }
