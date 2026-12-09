#!/usr/bin/env python3
"""On-demand web-Chat context exporter (`stage --chat`) and append-only NeedFiles rounds (v5.0)."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

try:
    from . import WORKFLOW_VERSION
    from .lockfile import LOCK_PATH, PROFILE_PATH, legacy_context_error
    from .task_id import TASK_ID_HINT, classify_task_id, legacy_warning, resolve_task_dir_arg
except ImportError:  # pragma: no cover - direct script execution fallback
    if str(Path(__file__).resolve().parents[1]) not in sys.path:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from workflow_kit import WORKFLOW_VERSION
    from workflow_kit.lockfile import LOCK_PATH, PROFILE_PATH, legacy_context_error
    from workflow_kit.task_id import (
        TASK_ID_HINT,
        classify_task_id,
        legacy_warning,
        resolve_task_dir_arg,
    )

ROUND_DIR_PATTERN = re.compile(r"^Round(\d{2})$")
MANIFEST_ENTRY_RE = re.compile(
    r"^\|\s*`(?P<staged>[^`]+)`\s*\|\s*(?P<layer>L[0123])\s*\|"
    r"\s*`(?P<source>[^`]+)`\s*\|\s*(?P<tokens>\d+)\s*\|"
    r"\s*(?P<sha256>[0-9a-f]{64})\s*\|$"
)
ROLE_SKILL_MAP: dict[str, str] = {
    "planner": "planner-orchestrator",
    "secretary": "secretary-router",
    "worker": "worker-engine",
    "watchdog": "watchdog-inspector",
}
CHAT_SAFE_SUFFIXES = {
    ".c",
    ".cpp",
    ".cs",
    ".h",
    ".hpp",
    ".json",
    ".md",
    ".py",
    ".toml",
    ".txt",
    ".yaml",
    ".yml",
}
TREE_EXCLUDED_NAMES = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "FeedDrop",
    "NeedFiles",
    "Library",
    "Logs",
    "Temp",
    "logs",
    "tmp",
}


class StageError(RuntimeError):
    """A user-actionable staging failure."""


@dataclass(frozen=True, slots=True)
class AutoFile:
    source: str
    staged: str
    layer: str
    required: bool


@dataclass(frozen=True, slots=True)
class StagedFile:
    staged: str
    layer: str
    source: str
    source_path: Path
    tokens: int
    sha256: str

    def to_json(self) -> dict[str, str | int]:
        return {
            "staged": self.staged,
            "layer": self.layer,
            "source": self.source,
            "tokens": self.tokens,
            "sha256": self.sha256,
        }


@dataclass(frozen=True, slots=True)
class ManifestEntry:
    staged: str
    layer: str
    source: str
    tokens: int
    sha256: str


AUTO_FILES = (
    AutoFile("AGENTS.md", "L0-AGENTS.md", "L0", True),
    AutoFile("AgentContext/Knowledge/Architecture.md", "L1-Architecture.md", "L1", True),
    AutoFile("AgentContext/Knowledge/BuildAndTest.md", "L1-BuildAndTest.md", "L1", True),
    AutoFile("AgentContext/ProjectBoard.md", "L2-ProjectBoard.md", "L2", False),
    AutoFile("AgentContext/Knowledge/ModuleMap.md", "L2-ModuleMap.md", "L2", True),
    AutoFile("AgentContext/Knowledge/Dependencies.md", "L2-Dependencies.md", "L2", False),
    AutoFile("AgentContext/Knowledge/DecisionLog.md", "L2-DecisionLog.md", "L2", False),
    AutoFile("AgentContext/Knowledge/KnownIssues.md", "L2-KnownIssues.md", "L2", False),
)


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _find_project_root(task_dir: Path) -> Path:
    task_dir = task_dir.resolve()
    for candidate in (task_dir, *task_dir.parents):
        if (
            (candidate / "AgentContext").is_dir()
            or (candidate / "AI_Context").is_dir()
            or (candidate / ".git").exists()
        ):
            return candidate
    raise StageError("无法从任务目录向上定位项目根（须存在 AgentContext/ 或 .git）")


def _validate_task_dir(task_dir: Path, root: Path) -> Path:
    if (legacy_msg := legacy_context_error(root)) is not None:
        raise StageError(legacy_msg)
    resolved = task_dir.resolve()
    tasks_root = (root / "AgentContext" / "Tasks").resolve()
    try:
        relative = resolved.relative_to(tasks_root)
    except ValueError as exc:
        raise StageError(f"任务目录必须位于 {root / 'AgentContext' / 'Tasks'} 内") from exc
    if len(relative.parts) != 1 or classify_task_id(resolved.name) is None:
        raise StageError(
            f"任务目录必须直接位于 AgentContext/Tasks/ 下，并命名为 {TASK_ID_HINT}（兼容旧格式 GD-YYYY-NNNN）"
        )
    return resolved


def _is_sensitive(relative: Path) -> bool:
    folded_parts = [part.casefold() for part in relative.parts]
    name = folded_parts[-1]
    if name == ".env.example":
        return False
    if name == ".env" or name.startswith(".env."):
        return True
    if relative.suffix.casefold() in {".key", ".pem"}:
        return True
    return any(
        "secret" in part.replace("secretary", "") or "credential" in part
        for part in folded_parts
    )


def _resolve_source(root: Path, raw: str) -> tuple[Path, str]:
    raw_path = Path(raw)
    if ".." in raw_path.parts:
        raise StageError(f"拒绝包含 '..' 的路径：{raw}")
    candidate = raw_path if raw_path.is_absolute() else root / raw_path
    try:
        resolved = candidate.resolve(strict=True)
    except FileNotFoundError as exc:
        raise StageError(f"源文件不存在：{raw}") from exc
    try:
        relative = resolved.relative_to(root)
    except ValueError as exc:
        raise StageError(f"拒绝仓库外路径：{raw}") from exc
    if _is_sensitive(relative):
        raise StageError(f"拒绝敏感文件：{relative.as_posix()}")
    if not resolved.is_file():
        raise StageError(f"源路径不是普通文件：{relative.as_posix()}")
    return resolved, relative.as_posix()


def _manual_staged_name(source: str, chat_safe: bool) -> str:
    flattened = source.replace("\\", "-").replace("/", "-")
    staged = f"L3-{flattened}"
    if chat_safe and Path(source).suffix.casefold() not in CHAT_SAFE_SUFFIXES:
        staged += ".txt"
    return staged


def _estimate_tokens_text(text: str) -> int:
    cjk = 0
    other = 0
    for char in text:
        codepoint = ord(char)
        if (
            0x3400 <= codepoint <= 0x4DBF
            or 0x4E00 <= codepoint <= 0x9FFF
            or 0xF900 <= codepoint <= 0xFAFF
            or 0x3040 <= codepoint <= 0x30FF
            or 0xAC00 <= codepoint <= 0xD7AF
        ):
            cjk += 1
        elif not char.isspace():
            other += 1
    return cjk + math.ceil(other / 4)


def _estimate_tokens(path: Path) -> int:
    return _estimate_tokens_text(path.read_text(encoding="utf-8", errors="replace"))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_source_list(path_argument: str) -> list[str]:
    path = Path(path_argument).resolve()
    if not path.is_file():
        raise StageError(f"文件清单不存在：{path_argument}")
    entries: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        value = line.strip()
        if value and not value.startswith("#"):
            entries.append(value)
    return entries


def _require_current_manifest(manifest: Path) -> str:
    if not manifest.is_file():
        raise StageError("--append 要求现有的 00-ContextManifest.md（请先运行 stage --chat）")
    text = manifest.read_text(encoding="utf-8")
    version_match = re.search(r"^- Workflow Version:\s*(\S+)\s*$", text, re.MULTILINE)
    if version_match is None or version_match.group(1) != WORKFLOW_VERSION:
        raise StageError(
            f"--append 要求 Workflow Version {WORKFLOW_VERSION} 的任务清单；"
            "请先重新运行 stage --chat 生成基线"
        )
    return text


def _round_directories(task_dir: Path) -> list[tuple[int, Path]]:
    root = task_dir / "NeedFiles"
    if not root.exists():
        return []
    if root.is_symlink() or not root.is_dir():
        raise StageError(f"NeedFiles 必须是普通目录：{root}")
    rounds: list[tuple[int, Path]] = []
    for child in root.iterdir():
        if not child.is_dir():
            raise StageError(f"NeedFiles 只能包含 RoundNN 目录：{child.name}")
        match = ROUND_DIR_PATTERN.fullmatch(child.name)
        if match is None:
            raise StageError(f"非法补料轮目录：{child.name}")
        if child.is_symlink():
            raise StageError(f"拒绝符号链接补料目录：{child}")
        rounds.append((int(match.group(1)), child))
    rounds.sort()
    expected = list(range(1, len(rounds) + 1))
    actual = [number for number, _ in rounds]
    if actual != expected:
        raise StageError(f"补料轮次必须从 Round01 连续编号，当前为 {actual}")
    return rounds


def _run_git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["GIT_OPTIONAL_LOCKS"] = "0"
    return subprocess.run(
        ["git", "-c", "core.quotepath=false", "-C", str(root), *args],
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
        env=environment,
    )


def _git_head(root: Path) -> str:
    result = _run_git(root, "rev-parse", "HEAD")
    if result.returncode == 0 and result.stdout.strip():
        return result.stdout.strip()
    return "NO_GIT_HEAD"


def _manifest_round_count(manifest: Path) -> int:
    text = manifest.read_text(encoding="utf-8")
    version_match = re.search(r"^- Workflow Version:\s*(\S+)\s*$", text, re.MULTILINE)
    if version_match is None or version_match.group(1) != WORKFLOW_VERSION:
        raise StageError(
            f"检测到非 {WORKFLOW_VERSION} 任务清单；请用 stage --chat 重建导出包"
        )
    count_match = re.search(
        r"^- Need Files Rounds:[ \t]*(\d+)[ \t]*$",
        text,
        re.MULTILINE,
    )
    if count_match is None:
        raise StageError("现有 Manifest 缺少 Need Files Rounds 字段")
    return int(count_match.group(1))


def _manifest_base_commit(text: str) -> str:
    match = re.search(r"^- Base Commit:\s*(.+?)\s*$", text, re.MULTILINE)
    if match is None or not match.group(1).strip():
        raise StageError("现有 Manifest 缺少 Base Commit")
    return match.group(1).strip()


def _manifest_field(text: str, key: str) -> str:
    match = re.search(
        rf"^- {re.escape(key)}:\s*(.+?)\s*$",
        text,
        re.MULTILINE,
    )
    if match is None or not match.group(1).strip():
        raise StageError(f"现有 Manifest 缺少 {key}")
    return match.group(1).strip()


def _assert_manifest_profile(
    manifest_text: str,
    project_profile: str,
    profile_hash: str,
) -> None:
    if _manifest_field(manifest_text, "Project Profile") != project_profile:
        raise StageError(
            f"Project Profile 已变化；禁止跨 profile 漂移，请创建新的 {WORKFLOW_VERSION} 任务"
        )
    if _manifest_field(manifest_text, "Profile Hash") != profile_hash:
        raise StageError(
            f"Profile Hash 已变化；禁止跨 profile 漂移，请创建新的 {WORKFLOW_VERSION} 任务"
        )


def _profile_identity(root: Path) -> tuple[str, str]:
    if (legacy_msg := legacy_context_error(root)) is not None:
        raise StageError(legacy_msg)
    profile_path = root / PROFILE_PATH
    lock_path = root / LOCK_PATH
    if not profile_path.is_file() or not lock_path.is_file():
        raise StageError(
            f"{WORKFLOW_VERSION} 任务要求 {PROFILE_PATH} 与 {LOCK_PATH}；"
            "请先用 scripts/workflow-cli.py 装配项目"
        )
    try:
        profile = tomllib.loads(profile_path.read_text(encoding="utf-8"))
        lock = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise StageError(f"读取 workflow profile/lock 失败：{exc}") from exc
    if profile.get("workflow_version") != WORKFLOW_VERSION:
        raise StageError(
            f"WorkflowProfile.toml 必须声明 workflow_version = {WORKFLOW_VERSION}"
        )
    if lock.get("workflow_version") != WORKFLOW_VERSION:
        raise StageError(
            f"WorkflowLock.toml 必须声明 workflow_version = {WORKFLOW_VERSION}"
        )
    profile_hash = lock.get("profile_hash")
    if not isinstance(profile_hash, str) or not re.fullmatch(
        r"sha256:[0-9a-f]{64}", profile_hash
    ):
        raise StageError("WorkflowLock.toml 缺少合法 profile_hash")
    layer_versions = lock.get("layer_versions")
    if (
        not isinstance(layer_versions, list)
        or not layer_versions
        or not all(isinstance(item, str) and "@" in item for item in layer_versions)
    ):
        raise StageError("WorkflowLock.toml 缺少合法 layer_versions")
    return " + ".join(layer_versions), profile_hash


def _base_commit(root: Path, generated_at: str) -> tuple[str, list[str]]:
    warnings: list[str] = []
    if not (root / ".git").exists():
        return (
            f"{generated_at}（非 Git 工作区，可恢复副本时间）",
            ["非 Git 工作区，上下文基线与近期历史不可用。"],
        )
    result = _run_git(root, "rev-parse", "HEAD")
    commit = result.stdout.strip()
    if result.returncode == 0 and commit:
        return commit, warnings
    warnings.append("Git 仓库尚无可用 HEAD，已改用生成时间作为恢复基线。")
    return f"{generated_at}（Git 仓库无提交，可恢复副本时间）", warnings


def _git_recent_context(root: Path, limit: int) -> tuple[str, list[str]]:
    if limit == 0:
        return "", []
    warnings: list[str] = []
    if not (root / ".git").exists():
        return "非 Git 工作区：已跳过近期 Git 上下文。\n", warnings
    head = _run_git(root, "rev-parse", "--verify", "HEAD")
    if head.returncode != 0:
        return "Git 仓库尚无提交：已跳过近期 Git 上下文。\n", warnings
    log = _run_git(
        root,
        "log",
        f"-n{limit}",
        "--stat",
        "--decorate",
        "--date=iso-strict",
        "--format=commit %H%nAuthorDate: %ad%nSubject: %s",
    )
    if log.returncode != 0:
        warnings.append(f"读取近期 Git 历史失败：{log.stderr.strip()}")
        return "近期 Git 上下文读取失败，详见清单警告。\n", warnings
    status = _run_git(root, "status", "--short")
    parts = [log.stdout.rstrip(), ""]
    parts.append("工作区状态（git status --short）：")
    parts.append(status.stdout.rstrip() if status.returncode == 0 and status.stdout.strip() else "(clean)")
    return "\n".join(parts).rstrip() + "\n", warnings


def _project_tree(root: Path) -> tuple[list[str], bool]:
    entries: list[str] = []
    truncated = False
    for current, directories, files in os.walk(root):
        current_path = Path(current)
        relative = current_path.relative_to(root)
        depth = len(relative.parts)
        directories[:] = sorted(
            name
            for name in directories
            if name not in TREE_EXCLUDED_NAMES
            and not name.startswith(".")
            and not _is_sensitive(Path(name))
        )
        if depth >= 3:
            directories.clear()
        for directory in directories:
            entries.append(f"{(relative / directory).as_posix()}/")
            if len(entries) >= 200:
                return sorted(entries), True
        if depth < 3:
            for file_name in sorted(files):
                if (
                    file_name in TREE_EXCLUDED_NAMES
                    or file_name == "00-ContextManifest.md"
                    or _is_sensitive(Path(file_name))
                ):
                    continue
                entries.append((relative / file_name).as_posix())
                if len(entries) >= 200:
                    return sorted(entries), True
    return sorted(entries), truncated


def _manifest_text(
    *,
    task_id: str,
    root: Path,
    generated_at: str,
    base_commit: str,
    chat_safe: bool,
    mode: str,
    role: str,
    files: list[StagedFile],
    totals: dict[str, int],
    budget_limit: int,
    warnings: list[str],
    project_profile: str,
    profile_hash: str,
) -> str:
    tree, truncated = _project_tree(root)
    lines = [
        f"# 00-ContextManifest — {task_id}",
        "",
        f"- Workflow Version: {WORKFLOW_VERSION}",
        f"- Project Profile: {project_profile}",
        f"- Profile Hash: {profile_hash}",
        f"- Task ID: {task_id}",
        f"- Target Chat Role: {role}",
        f"- Base Commit: {base_commit}",
        f"- Baseline Generated At: {generated_at}",
        f"- Baseline Generation Mode: {mode}",
        f"- Chat Safe: {'ON' if chat_safe else 'OFF'}",
        f"- Budget Limit: {budget_limit}",
        "- Need Files Rounds: 0",
        "",
        "## Token Budget",
        "",
        "| 层级 | 估算 Token | 预算/状态 |",
        "| --- | ---: | --- |",
        f"| L0 | {totals['L0']} | 宪法与角色技能前缀 |",
        f"| L1 | {totals['L1']} | 核心静态架构与门禁 |",
        f"| L2 | {totals['L2']} | 知识域与看板建议 ≤ 30,000 |",
        f"| L3 | {totals['L3']} | 源码层建议 ≤ 100,000 |",
        f"| Total | {totals['Total']} | {'超过' if totals['Total'] > budget_limit else '未超过'} {budget_limit} |",
        "",
        "> Token 为启发式估算：每个 CJK 字符计 1，其余非空白字符合计 ÷ 4 后向上取整。",
        "",
        "## File Mapping",
        "",
        "| 暂存名 | 层级 | 原路径 | 估算 Token | SHA-256 |",
        "| --- | --- | --- | ---: | --- |",
    ]
    for item in files:
        lines.append(
            f"| `{item.staged}` | {item.layer} | `{item.source}` | "
            f"{item.tokens} | {item.sha256} |"
        )
    lines.extend(
        [
            "",
            "## Project Tree Summary",
            "",
            "```text",
            *tree,
            "```",
            "",
            "> 目录摘要最多深度 3、最多 200 项；达到上限时尾部内容被截断。"
            if truncated
            else "> 目录摘要已按深度 3、最多 200 项过滤生成。",
            "",
            "## Explicit Exclusions",
            "",
            "- `.git/`、`.venv/`、各类缓存、`Library/`、`Temp/`、`Logs/`、`logs/`、`tmp/`",
            "- 所有 `FeedDrop/`、`NeedFiles/` 网页导出箱及本 Manifest 自身",
            "- 未通过 `--files` / `--from-list` 选择的业务文件",
            "- `.env`、`.env.*`（`.env.example` 除外）、`*.key`、`*.pem` 与名称含 secret/credential 的文件",
        ]
    )
    if warnings:
        lines.extend(["", "## Warnings", ""])
        lines.extend(f"- {warning}" for warning in warnings)
    lines.extend(["", "## NeedFiles Round Index"])
    return "\n".join(lines).rstrip() + "\n"


def _round_section_text(
    *,
    round_number: int,
    created_at: str,
    reason: str,
    source_commit: str,
    files: list[StagedFile],
) -> str:
    lines = [
        f"### Round{round_number:02d}",
        "",
        f"- Created At: {created_at}",
        f"- Reason: {reason}",
        f"- Source Commit: {source_commit}",
        f"- Round Manifest: `NeedFiles/Round{round_number:02d}/RoundManifest.md`",
        "",
        "| 暂存名 | 层级 | 原路径 | 估算 Token | SHA-256 |",
        "| --- | --- | --- | ---: | --- |",
    ]
    for item in files:
        lines.append(
            f"| `{item.staged}` | {item.layer} | `{item.source}` | "
            f"{item.tokens} | {item.sha256} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def _round_manifest_text(
    *,
    task_id: str,
    round_number: int,
    created_at: str,
    reason: str,
    source_commit: str,
    chat_safe: bool,
    files: list[StagedFile],
    project_profile: str,
    profile_hash: str,
) -> str:
    lines = [
        f"# NeedFiles Round{round_number:02d} — {task_id}\n\n"
        f"- Workflow Version: {WORKFLOW_VERSION}\n"
        f"- Project Profile: {project_profile}\n"
        f"- Profile Hash: {profile_hash}\n"
        f"- Task ID: {task_id}\n"
        f"- Created At: {created_at}\n"
        f"- Reason: {reason}\n"
        f"- Source Commit: {source_commit}\n"
        f"- Chat Safe: {'ON' if chat_safe else 'OFF'}\n\n"
        "> 本轮只收录直接决定设计或验收的必需文件；候选文件不进入补料目录。",
        "",
        "| 暂存名 | 层级 | 原路径 | 估算 Token | SHA-256 |",
        "| --- | --- | --- | ---: | --- |",
    ]
    for item in files:
        lines.append(
            f"| `{item.staged}` | {item.layer} | `{item.source}` | "
            f"{item.tokens} | {item.sha256} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def _manifest_entries_from_text(text: str) -> list[ManifestEntry]:
    entries: list[ManifestEntry] = []
    for line in text.splitlines():
        match = MANIFEST_ENTRY_RE.match(line)
        if match:
            entries.append(
                ManifestEntry(
                    staged=match.group("staged"),
                    layer=match.group("layer"),
                    source=match.group("source"),
                    tokens=int(match.group("tokens")),
                    sha256=match.group("sha256"),
                )
            )
    return entries


def _updated_manifest_text(
    existing: str,
    *,
    round_number: int,
    round_section: str,
    new_files: list[StagedFile],
) -> str:
    entries = _manifest_entries_from_text(existing)
    all_entries = entries + [
        ManifestEntry(
            staged=item.staged,
            layer=item.layer,
            source=item.source,
            tokens=item.tokens,
            sha256=item.sha256,
        )
        for item in new_files
    ]
    totals = {
        layer: sum(entry.tokens for entry in all_entries if entry.layer == layer)
        for layer in ("L0", "L1", "L2", "L3")
    }
    total = sum(totals.values())
    budget_match = re.search(r"^- Budget Limit:\s*(\d+)\s*$", existing, re.MULTILINE)
    budget_limit = int(budget_match.group(1)) if budget_match else 150000

    updated = re.sub(
        r"^- Need Files Rounds:[ \t]*\d+[ \t]*$",
        f"- Need Files Rounds: {round_number}",
        existing,
        count=1,
        flags=re.MULTILINE,
    )
    budget_rows = {
        "L0": f"| L0 | {totals['L0']} | 宪法与角色技能前缀；含累计统计 |",
        "L1": f"| L1 | {totals['L1']} | 核心静态架构与门禁；含累计统计 |",
        "L2": f"| L2 | {totals['L2']} | 知识域与看板；含累计统计 |",
        "L3": f"| L3 | {totals['L3']} | 基线 + {round_number} 轮补料 |",
        "Total": (
            f"| Total | {total} | "
            f"{'超过' if total > budget_limit else '未超过'} {budget_limit} |"
        ),
    }
    for layer, replacement in budget_rows.items():
        updated = re.sub(
            rf"^\| {layer} \| \d+ \|.*$",
            replacement,
            updated,
            count=1,
            flags=re.MULTILINE,
        )
    marker = "## NeedFiles Round Index"
    if marker not in updated:
        raise StageError("现有 Manifest 缺少 NeedFiles Round Index 段")
    return updated.rstrip() + "\n\n" + round_section.rstrip() + "\n"


def _resolve_skill_source(root: Path, name: str) -> tuple[str, Path, str]:
    skill_dir = ROLE_SKILL_MAP.get(name.strip().lower(), name.strip())
    rel = f".agents/skills/{skill_dir}/SKILL.md"
    resolved, normalized = _resolve_source(root, rel)
    staged_name = f"L0-SKILL-{skill_dir}.md"
    return staged_name, resolved, normalized


def _stage_round(
    *,
    task_dir: Path,
    root: Path,
    files: list[str],
    from_list: str | None,
    reason: str | None,
    chat_safe: bool,
    budget_limit: int,
) -> tuple[dict[str, object], list[str]]:
    reason_value = (reason or "").strip()
    if not reason_value:
        raise StageError("--append 必须用 --reason 说明本轮直接解决的未知项")
    manifest_path = task_dir / "00-ContextManifest.md"
    project_profile, profile_hash = _profile_identity(root)
    existing_manifest = _require_current_manifest(manifest_path)
    _assert_manifest_profile(existing_manifest, project_profile, profile_hash)
    base_commit = _manifest_base_commit(existing_manifest)
    feed_drop = task_dir / "FeedDrop"
    if not feed_drop.is_dir() or not any(path.is_file() for path in feed_drop.iterdir()):
        raise StageError("--append 要求现有的非空 FeedDrop 基线")

    selected = list(files)
    if from_list:
        selected.extend(_read_source_list(from_list))
    if not selected:
        raise StageError("--append 至少需要一个 --files 或 --from-list 条目")

    existing_entries = _manifest_entries_from_text(existing_manifest)
    known_hashes = {(entry.source, entry.sha256) for entry in existing_entries}
    added_specs: list[tuple[str, str, Path, int, str]] = []
    duplicates: list[str] = []
    seen_staged: dict[str, str] = {}
    for raw in sorted(set(selected)):
        resolved, relative = _resolve_source(root, raw)
        digest = _sha256(resolved)
        if (relative, digest) in known_hashes:
            duplicates.append(relative)
            continue
        staged_name = _manual_staged_name(relative, chat_safe)
        prior_source = seen_staged.get(staged_name)
        if prior_source is not None and prior_source != relative:
            raise StageError(f"扁平化暂存名冲突：{staged_name}")
        seen_staged[staged_name] = relative
        added_specs.append(
            (staged_name, "L3", resolved, _estimate_tokens(resolved), digest)
        )
    if not added_specs:
        raise StageError("本轮没有新文件；重复内容已全部跳过")

    rounds = _round_directories(task_dir)
    declared_rounds = _manifest_round_count(manifest_path)
    if declared_rounds != len(rounds):
        raise StageError(
            f"Manifest 轮次数 {declared_rounds} 与目录数 {len(rounds)} 不一致；拒绝追加"
        )
    round_number = len(rounds) + 1
    if round_number > 99:
        raise StageError("补料轮次超过 Round99，请拆分任务")
    need_files = task_dir / "NeedFiles"
    need_files.mkdir(exist_ok=True)
    round_dir = need_files / f"Round{round_number:02d}"
    if round_dir.exists():
        raise StageError(f"补料轮目录已存在：{round_dir.name}")

    created_at = _now()
    source_commit = _git_head(root)
    warnings: list[str] = []
    if classify_task_id(task_dir.name) == "legacy":
        warnings.append(legacy_warning(task_dir.name))
    staged_files: list[StagedFile] = []
    temporary_round = Path(tempfile.mkdtemp(prefix=f".Round{round_number:02d}_", dir=need_files))
    manifest_written = False
    try:
        for staged_name, layer, source_path, tokens, digest in added_specs:
            target = temporary_round / staged_name
            shutil.copyfile(source_path, target)
            staged_files.append(
                StagedFile(
                    staged=staged_name,
                    layer=layer,
                    source=source_path.relative_to(root).as_posix(),
                    source_path=source_path,
                    tokens=tokens,
                    sha256=digest,
                )
            )
        round_manifest = _round_manifest_text(
            task_id=task_dir.name,
            round_number=round_number,
            created_at=created_at,
            reason=reason_value,
            source_commit=source_commit,
            chat_safe=chat_safe,
            files=staged_files,
            project_profile=project_profile,
            profile_hash=profile_hash,
        )
        (temporary_round / "RoundManifest.md").write_text(
            round_manifest, encoding="utf-8"
        )
        temporary_round.replace(round_dir)
        temporary_round = None

        round_section = _round_section_text(
            round_number=round_number,
            created_at=created_at,
            reason=reason_value,
            source_commit=source_commit,
            files=staged_files,
        )
        updated_manifest = _updated_manifest_text(
            existing_manifest,
            round_number=round_number,
            round_section=round_section,
            new_files=staged_files,
        )
        temporary_manifest = task_dir / ".00-ContextManifest.md.tmp"
        temporary_manifest.write_text(updated_manifest, encoding="utf-8")
        temporary_manifest.replace(manifest_path)
        manifest_written = True

        all_entries = existing_entries + [
            ManifestEntry(
                staged=item.staged,
                layer=item.layer,
                source=item.source,
                tokens=item.tokens,
                sha256=item.sha256,
            )
            for item in staged_files
        ]
        totals = {
            layer: sum(entry.tokens for entry in all_entries if entry.layer == layer)
            for layer in ("L0", "L1", "L2", "L3")
        }
        totals["Total"] = sum(totals.values())
        if totals["Total"] > budget_limit:
            warnings.append(
                f"上下文预算警告：累计 Total {totals['Total']} 超过限制 {budget_limit}。"
            )
    except Exception:
        if not manifest_written and round_dir.exists():
            shutil.rmtree(round_dir)
        raise
    finally:
        if temporary_round is not None and temporary_round.exists():
            shutil.rmtree(temporary_round)

    result: dict[str, object] = {
        "ok": True,
        "task_id": task_dir.name,
        "base_commit": base_commit,
        "mode": "need-files",
        "round": round_number,
        "manifest": manifest_path.relative_to(root).as_posix(),
        "round_manifest": (round_dir / "RoundManifest.md").relative_to(root).as_posix(),
        "feed_drop": feed_drop.relative_to(root).as_posix(),
        "files": [item.to_json() for item in staged_files],
        "duplicates": duplicates,
        "tokens": {
            "l0": totals["L0"],
            "l1": totals["L1"],
            "l2": totals["L2"],
            "l3": totals["L3"],
            "total": totals["Total"],
        },
        "warnings": warnings,
        "error": None,
    }
    return result, warnings


def stage(
    task_dir_arg: str,
    *,
    chat: bool = False,
    role: str = "planner",
    advisors: list[str] | None = None,
    files: list[str] = (),
    from_list: str | None = None,
    append: bool = False,
    reason: str | None = None,
    chat_safe: bool = True,
    git_diff: int = 5,
    budget_limit: int = 150000,
) -> tuple[dict[str, object], list[str]]:
    if not chat and not append:
        raise StageError(
            f"{WORKFLOW_VERSION} Agent 模式默认零拷贝直读仓库，无需运行 stage；"
            "如需导出网页端 Chat 投喂包，请传入 `--chat`（可选 `--role planner|secretary|worker|watchdog`）"
        )
    if reason is not None and not append:
        raise StageError("--reason 只能配合 --append 使用")
    task_input = Path(task_dir_arg)
    root = _find_project_root(task_input)
    project_profile, profile_hash = _profile_identity(root)
    task_dir = _validate_task_dir(task_input, root)
    task_dir.mkdir(parents=True, exist_ok=True)
    if append:
        return _stage_round(
            task_dir=task_dir,
            root=root,
            files=list(files),
            from_list=from_list,
            reason=reason,
            chat_safe=chat_safe,
            budget_limit=budget_limit,
        )

    manifest_path = task_dir / "00-ContextManifest.md"
    if manifest_path.is_file():
        _manifest_round_count(manifest_path)
        _assert_manifest_profile(
            manifest_path.read_text(encoding="utf-8"),
            project_profile,
            profile_hash,
        )
    manifest_rounds = _manifest_round_count(manifest_path) if manifest_path.is_file() else 0
    if _round_directories(task_dir) or manifest_rounds > 0:
        raise StageError("已有 NeedFiles 补料轮，禁止重建基线；请新建任务或使用 --append")

    feed_drop = task_dir / "FeedDrop"
    selected = list(files)
    if from_list:
        selected.extend(_read_source_list(from_list))

    warnings: list[str] = []
    if classify_task_id(task_dir.name) == "legacy":
        warnings.append(legacy_warning(task_dir.name))
    generated_at = _now()
    base_commit, base_warnings = _base_commit(root, generated_at)
    warnings.extend(base_warnings)

    staged_specs: list[tuple[str, str, Path]] = []
    seen_sources: set[str] = set()

    # 1. Fixed L0/L1/L2 knowledge & constitution files
    for auto in AUTO_FILES:
        source_path = root / auto.source
        if not source_path.exists():
            if auto.required:
                raise StageError(f"缺少必需固定层文件：{auto.source}")
            continue
        resolved, relative = _resolve_source(root, auto.source)
        if relative in seen_sources:
            continue
        seen_sources.add(relative)
        staged_specs.append((auto.staged, auto.layer, resolved))

    # 2. Target role SKILL.md (+ optional advisors) bundled at L0 for web Chat self-sufficiency
    role_staged, role_path, role_rel = _resolve_skill_source(root, role)
    if role_rel not in seen_sources:
        seen_sources.add(role_rel)
        staged_specs.insert(1, (role_staged, "L0", role_path))
    for adv in advisors or []:
        adv_staged, adv_path, adv_rel = _resolve_skill_source(root, adv)
        if adv_rel not in seen_sources:
            seen_sources.add(adv_rel)
            staged_specs.insert(2, (adv_staged, "L0", adv_path))

    # 3. Manual L3 source files
    manual_specs: list[tuple[str, str, Path]] = []
    for raw in sorted(set(selected)):
        resolved, relative = _resolve_source(root, raw)
        if relative in seen_sources:
            continue
        seen_sources.add(relative)
        manual_specs.append((_manual_staged_name(relative, chat_safe), "L3", resolved))

    all_specs = staged_specs + manual_specs
    seen_staged: dict[str, str] = {}
    for staged_name, _, source_path in all_specs:
        prior = seen_staged.get(staged_name)
        if prior is not None and prior != source_path.as_posix():
            raise StageError(f"扁平化暂存名冲突：{staged_name}")
        seen_staged[staged_name] = source_path.as_posix()

    if feed_drop.exists() and feed_drop.is_symlink():
        raise StageError(f"拒绝替换符号链接目录：{feed_drop}")
    temporary_feed = Path(tempfile.mkdtemp(prefix=".FeedDrop_", dir=task_dir))
    try:
        staged_files: list[StagedFile] = []
        for staged_name, layer, source_path in all_specs:
            target = temporary_feed / staged_name
            shutil.copyfile(source_path, target)
            relative_source = source_path.relative_to(root).as_posix()
            staged_files.append(
                StagedFile(
                    staged=staged_name,
                    layer=layer,
                    source=relative_source,
                    source_path=source_path,
                    tokens=_estimate_tokens(target),
                    sha256=_sha256(target),
                )
            )

        recent_text, recent_warnings = _git_recent_context(root, git_diff)
        warnings.extend(recent_warnings)
        if recent_text:
            recent_path = temporary_feed / "L3-git-recent-context.txt"
            recent_path.write_text(recent_text, encoding="utf-8")
            staged_files.append(
                StagedFile(
                    staged=recent_path.name,
                    layer="L3",
                    source="git:recent",
                    source_path=recent_path,
                    tokens=_estimate_tokens(recent_path),
                    sha256=_sha256(recent_path),
                )
            )

        totals = {
            layer: sum(item.tokens for item in staged_files if item.layer == layer)
            for layer in ("L0", "L1", "L2", "L3")
        }
        totals["Total"] = sum(totals.values())
        if totals["Total"] > budget_limit:
            warnings.append(
                f"上下文预算警告：Total {totals['Total']} 超过限制 {budget_limit}，请拆分任务或减少 L3 文件。"
            )

        manifest = _manifest_text(
            task_id=task_dir.name,
            root=root,
            generated_at=generated_at,
            base_commit=base_commit,
            chat_safe=chat_safe,
            mode="chat-export",
            role=role,
            files=staged_files,
            totals=totals,
            budget_limit=budget_limit,
            warnings=warnings,
            project_profile=project_profile,
            profile_hash=profile_hash,
        )

        if feed_drop.exists():
            shutil.rmtree(feed_drop)
        temporary_feed.replace(feed_drop)
        temporary_feed = None
        manifest_path.write_text(manifest, encoding="utf-8")
    finally:
        if temporary_feed is not None and temporary_feed.exists():
            shutil.rmtree(temporary_feed)

    result: dict[str, object] = {
        "ok": True,
        "task_id": task_dir.name,
        "base_commit": base_commit,
        "mode": "chat-export",
        "role": role,
        "round": None,
        "manifest": manifest_path.relative_to(root).as_posix(),
        "round_manifest": None,
        "feed_drop": feed_drop.relative_to(root).as_posix(),
        "files": [item.to_json() for item in staged_files],
        "duplicates": [],
        "tokens": {
            "l0": totals["L0"],
            "l1": totals["L1"],
            "l2": totals["L2"],
            "l3": totals["L3"],
            "total": totals["Total"],
        },
        "warnings": warnings,
        "error": None,
    }
    return result, warnings


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("必须为正整数")
    return parsed


def _non_negative_int(value: str) -> int:
    parsed = int(value)
    if parsed < 0:
        raise argparse.ArgumentTypeError("必须为非负整数")
    return parsed


def add_stage_arguments(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Register stage / task stage subcommand arguments onto parser."""
    parser.add_argument("task_dir", help="任务 ID（如 tsk-01）或任务目录路径")
    parser.add_argument("-p", "--project", help="可选项目根目录（传入纯 Task ID 时用于定位）")
    parser.add_argument(
        "--chat",
        action="store_true",
        help="显式导出网页端 Chat 投喂包（自动附带 AGENTS.md、角色 SKILL.md 与 Knowledge/）",
    )
    parser.add_argument(
        "--role",
        default="planner",
        help="网页端目标角色（planner|secretary|worker|watchdog，默认 planner）",
    )
    parser.add_argument(
        "--advisors",
        nargs="+",
        default=[],
        help="可选叠加顾问技能（如 software-architect / unity2d-architect）",
    )
    parser.add_argument("--files", nargs="+", default=[], help="加入 L3 的源文件")
    parser.add_argument("--from-list", help="源文件清单文本")
    parser.add_argument(
        "--append",
        action="store_true",
        help="追加下一个 NeedFiles/RoundNN 补料轮",
    )
    parser.add_argument("--reason", help="配合 --append 记录本轮未知项")
    parser.add_argument(
        "--no-chat-safe",
        action="store_true",
        help="保留冷门扩展名，不加 .txt 后缀",
    )
    parser.add_argument(
        "--git-diff",
        type=_non_negative_int,
        default=5,
        metavar="N",
        help="近期 Git log 条数（默认 5，0 关闭）",
    )
    parser.add_argument(
        "--budget-limit",
        type=_positive_int,
        default=150000,
        metavar="N",
        help="总 Token 告警阈值（默认 150000）",
    )
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    return parser


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="按需导出网页端 Chat 投喂包（--chat）与 NeedFiles 补料轮"
    )
    return add_stage_arguments(parser)


def run_stage_args(args: argparse.Namespace) -> int:
    """Execute stage command from parsed argparse namespace."""
    try:
        resolved_task_arg = str(
            resolve_task_dir_arg(args.task_dir, project=getattr(args, "project", None))
        )
        result, warnings = stage(
            resolved_task_arg,
            chat=bool(args.chat),
            role=args.role,
            advisors=list(args.advisors or []),
            files=args.files,
            from_list=args.from_list,
            append=args.append,
            reason=args.reason,
            chat_safe=not args.no_chat_safe,
            git_diff=args.git_diff,
            budget_limit=args.budget_limit,
        )
    except (OSError, StageError, UnicodeError, ValueError) as exc:
        if args.json:
            print(
                json.dumps(
                    {
                        "ok": False,
                        "task_id": Path(args.task_dir).name,
                        "base_commit": None,
                        "mode": "need-files" if args.append else "chat-export",
                        "round": None,
                        "manifest": None,
                        "round_manifest": None,
                        "feed_drop": None,
                        "files": [],
                        "duplicates": [],
                        "tokens": {"l0": 0, "l1": 0, "l2": 0, "l3": 0, "total": 0},
                        "warnings": [],
                        "error": str(exc),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            print(f"✗ stage 失败：{exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(
            f"✓ {result['feed_drop']} · {result['manifest']} · "
            f"{result['tokens']['total']} tokens"
        )
        for warning in warnings:
            print(f"⚠ {warning}", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return run_stage_args(args)


if __name__ == "__main__":
    sys.exit(main())
