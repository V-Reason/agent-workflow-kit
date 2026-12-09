"""Shared Task ID rules, legacy GD compatibility, and sequence allocation."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

TASK_ID_PATTERN = re.compile(r"^tsk-(\d{2,})$")
LEGACY_TASK_ID_PATTERN = re.compile(r"^GD-\d{4}-\d{4}$")
TASK_ID_HINT = "tsk-NN（如 tsk-01）"


def classify_task_id(name: str) -> Literal["current", "legacy"] | None:
    """Classify a task directory name as current (tsk-NN), legacy (GD-YYYY-NNNN), or invalid."""
    if TASK_ID_PATTERN.fullmatch(name):
        return "current"
    if LEGACY_TASK_ID_PATTERN.fullmatch(name):
        return "legacy"
    return None


def is_valid_task_id(name: str) -> bool:
    """Return True if name matches either current or legacy task ID formats."""
    return classify_task_id(name) is not None


def legacy_warning(name: str) -> str:
    """Return a consistent warning message for legacy GD-YYYY-NNNN task directories."""
    return f"任务目录 {name} 为旧格式，新任务请使用 {TASK_ID_HINT}"


def next_task_id(tasks_dir: Path) -> str:
    """Allocate the next sequential tsk-NN identifier under tasks_dir."""
    max_num = 0
    if tasks_dir.is_dir():
        for entry in tasks_dir.iterdir():
            if not entry.is_dir():
                continue
            match = TASK_ID_PATTERN.fullmatch(entry.name)
            if match is not None:
                num = int(match.group(1))
                if num > max_num:
                    max_num = num
    return f"tsk-{max_num + 1:02d}"


def task_id_in_text(task_id: str, text: str) -> bool:
    """Match task_id on token boundaries so tsk-01 does not match tsk-012."""
    pattern = re.compile(rf"(?<![A-Za-z0-9_-]){re.escape(task_id)}(?![A-Za-z0-9_-])")
    return bool(pattern.search(text))


def resolve_task_dir_arg(task_arg: str, *, project: str | Path | None = None) -> Path:
    """Resolve either a short task ID (tsk-01) or explicit task directory path."""
    raw = task_arg.strip()
    if not raw:
        return Path(task_arg)
    candidate = Path(raw).expanduser()
    is_single_segment = "/" not in raw and "\\" not in raw and raw not in {".", ".."}
    if project is not None and not candidate.is_absolute():
        proj_root = Path(project).expanduser().resolve()
        rel_candidate = proj_root / candidate
        id_candidate = proj_root / "AgentContext" / "Tasks" / raw
        if rel_candidate.exists() or rel_candidate.is_symlink():
            return rel_candidate
        if is_single_segment and (
            id_candidate.exists()
            or id_candidate.is_symlink()
            or classify_task_id(raw) is not None
        ):
            return id_candidate
        return rel_candidate
    if (
        project is None
        and not candidate.is_absolute()
        and not candidate.exists()
        and not candidate.is_symlink()
        and is_single_segment
        and classify_task_id(raw) is not None
    ):
        cwd_id = Path.cwd() / "AgentContext" / "Tasks" / raw
        if cwd_id.exists() or cwd_id.is_symlink():
            return cwd_id
    return candidate


def _extract_field(text: str, field: str) -> str:
    match = re.search(
        rf"^\s*(?:-\s*)?(?:\*\*)?{re.escape(field)}(?:\*\*)?\s*:\s*(.+?)\s*$",
        text,
        re.MULTILINE,
    )
    return match.group(1).strip().strip("`") if match else ""


def _board_status_map(project_root: Path) -> dict[str, tuple[str, str, str]]:
    board = project_root / "AgentContext" / "ProjectBoard.md"
    if not board.is_file():
        return {}
    text = board.read_text(encoding="utf-8", errors="ignore")
    section_match = re.search(r"^##\s+Ticket Index\s*$([\s\S]*?)(?:^##\s+|\Z)", text, re.MULTILINE)
    body = section_match.group(1) if section_match else text
    mapping: dict[str, tuple[str, str, str]] = {}
    for line in body.splitlines():
        stripped = line.strip()
        if not (stripped.startswith("|") and stripped.endswith("|")):
            continue
        cells = [c.strip().strip("`") for c in stripped.strip("|").split("|")]
        if len(cells) >= 7 and classify_task_id(cells[0]) is not None:
            level = cells[1]
            status = cells[2]
            title = cells[6]
            mapping[cells[0]] = (level, status, title)
    return mapping


def list_project_tasks(project_root: Path) -> list[dict[str, str]]:
    """Collect task metadata under AgentContext/Tasks for `task list` and REPL completion."""
    root = project_root.expanduser().resolve()
    tasks_dir = root / "AgentContext" / "Tasks"
    if not tasks_dir.is_dir():
        return []
    board_map = _board_status_map(root)
    items: list[dict[str, str]] = []
    for entry in sorted(tasks_dir.iterdir(), key=lambda p: p.name):
        if not entry.is_dir() or classify_task_id(entry.name) is None:
            continue
        brief_file = entry / "TaskBrief.md"
        brief_text = brief_file.read_text(encoding="utf-8", errors="ignore") if brief_file.is_file() else ""
        board_level, board_status, board_title = board_map.get(entry.name, ("", "", ""))
        lvl_match = re.search(r"Task Level\s*:\s*(L[0-3])", brief_text, re.IGNORECASE)
        risk_match = re.search(r"Risk Level\s*:\s*(R[0-3])", brief_text, re.IGNORECASE)
        level = (lvl_match.group(1).upper() if lvl_match else "") or board_level or "-"
        risk = risk_match.group(1).upper() if risk_match else "-"
        title = board_title or _extract_field(brief_text, "Title") or _extract_field(brief_text, "Goal")
        if not title:
            heading = re.search(r"^#\s+[^\n]*?[—-]\s*(.+)$", brief_text, re.MULTILINE)
            if heading:
                title = heading.group(1).strip()
        status = board_status
        if not status:
            if (entry / "Acceptance.md").is_file():
                acc_text = (entry / "Acceptance.md").read_text(encoding="utf-8", errors="ignore")
                status = _extract_field(acc_text, "Final Decision") or _extract_field(acc_text, "Status") or "VERIFYING"
            elif (entry / "ApprovalRecord.md").is_file():
                status = "APPROVED"
            elif any(entry.glob("Plan-v*.md")):
                status = "PLANNED"
            else:
                status = "BRIEF"
        items.append(
            {
                "task_id": entry.name,
                "path": f"AgentContext/Tasks/{entry.name}",
                "level": level,
                "risk": risk,
                "status": status,
                "title": title or "(未命名)",
            }
        )
    return items


def resolve_l0_flag(l0_flag: bool, level: str | None, *, error_fn=None) -> bool:
    """Resolve unified --level (and legacy --l0) into a boolean L0 channel indicator."""
    if not level:
        return bool(l0_flag)
    normalized = level.strip().upper()
    if normalized not in {"L0", "L1", "L2", "L3"}:
        msg = f"--level 仅支持 L0/L1/L2/L3，收到 {level}"
        if error_fn is not None:
            error_fn(msg)
        raise ValueError(msg)
    if l0_flag and normalized != "L0":
        msg = f"--l0 与 --level {normalized} 冲突"
        if error_fn is not None:
            error_fn(msg)
        raise ValueError(msg)
    return normalized == "L0"
