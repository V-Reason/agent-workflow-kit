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
