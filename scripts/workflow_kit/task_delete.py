"""Safely delete a tsk-NN (or legacy GD-YYYY-NNNN) task directory and clean ledgers."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from .errors import UsageError
from .ledger import (
    clear_board_attention,
    remove_board_ticket,
    remove_metrics_row,
)
from .lockfile import legacy_context_error
from .task_id import TASK_ID_HINT, classify_task_id


def _find_project_root(task_dir: Path) -> Path | None:
    resolved = task_dir.resolve()
    for candidate in resolved.parents:
        if (candidate / "AgentContext").is_dir():
            return candidate
    return None


def _resolve_task_target(
    task_arg: str,
    *,
    project: Path | None = None,
) -> tuple[Path, Path]:
    raw_input = task_arg.strip()
    if not raw_input:
        raise UsageError("任务目录或 Task ID 不能为空")

    candidate = Path(raw_input).expanduser()
    if project is not None:
        proj_root = project.expanduser().resolve()
        if not candidate.is_absolute():
            candidate_by_id = proj_root / "AgentContext" / "Tasks" / raw_input
            candidate_by_rel = proj_root / candidate
            if candidate_by_rel.exists() or candidate_by_rel.is_symlink():
                candidate = candidate_by_rel
            elif candidate_by_id.exists() or candidate_by_id.is_symlink():
                candidate = candidate_by_id
            else:
                candidate = candidate_by_rel
    elif not candidate.exists() and not candidate.is_symlink() and not candidate.is_absolute():
        cwd_by_id = Path.cwd() / "AgentContext" / "Tasks" / raw_input
        if cwd_by_id.exists() or cwd_by_id.is_symlink():
            candidate = cwd_by_id

    if candidate.is_symlink():
        raise UsageError(f"拒绝删除符号链接：{candidate}")
    if not candidate.exists():
        raise UsageError(f"任务目录不存在：{task_arg}")
    if not candidate.is_dir():
        raise UsageError(f"目标不是目录：{task_arg}")

    resolved_task = candidate.resolve()
    project_root = project.expanduser().resolve() if project is not None else _find_project_root(resolved_task)
    if project_root is None:
        raise UsageError(f"无法定位项目根目录（须位于 AgentContext/Tasks/ 下）：{resolved_task}")
    if (legacy_msg := legacy_context_error(project_root)) is not None:
        raise UsageError(legacy_msg)

    tasks_root = (project_root / "AgentContext" / "Tasks").resolve()
    try:
        rel = resolved_task.relative_to(tasks_root)
    except ValueError as exc:
        raise UsageError(
            f"安全限制：只能删除 {tasks_root} 下的任务目录，拒绝：{resolved_task}"
        ) from exc

    if len(rel.parts) != 1 or classify_task_id(resolved_task.name) is None:
        raise UsageError(
            f"安全限制：目标必须直接位于 AgentContext/Tasks/ 下且命名为 {TASK_ID_HINT}（或旧格式 GD-YYYY-NNNN），拒绝：{resolved_task.name}"
        )
    return project_root, resolved_task


def _collect_task_files(task_dir: Path, project_root: Path) -> list[str]:
    files: list[str] = []
    for path in sorted(task_dir.rglob("*")):
        if path.is_symlink():
            raise UsageError(f"任务目录包含符号链接，请人工清理：{path}")
        if path.is_file():
            files.append(path.relative_to(project_root).as_posix())
    return files


def _confirm_delete(summary_lines: list[str], *, yes: bool) -> None:
    if yes:
        return
    try:
        interactive = bool(sys.stdin.isatty())
    except (AttributeError, OSError, ValueError):
        interactive = False
    if not interactive:
        raise UsageError("非交互环境执行 delete-task 必须显式传入 --yes 或 --dry-run")
    print("\n".join(summary_lines))
    try:
        answer = input("确认永久删除该任务目录及看板条目？[y/N]: ").strip().casefold()
    except (EOFError, KeyboardInterrupt) as exc:
        raise UsageError("已取消 delete-task，未删除任何文件") from exc
    if answer not in {"y", "yes"}:
        raise UsageError("已取消 delete-task，未删除任何文件")


def delete_task(
    task_arg: str,
    *,
    project: Path | None = None,
    keep_metrics: bool = False,
    dry_run: bool = False,
    yes: bool = False,
    as_json: bool = False,
) -> int:
    """Delete a task directory under AgentContext/Tasks/ and clean corresponding ledger rows."""
    project_root, task_dir = _resolve_task_target(task_arg, project=project)
    task_id = task_dir.name
    rel_task_dir = task_dir.relative_to(project_root).as_posix()
    files = _collect_task_files(task_dir, project_root)
    has_acceptance = (task_dir / "Acceptance.md").is_file()

    if not dry_run:
        summary = [
            f"=== 删除任务确认：{task_id} ===",
            f"目标目录     : {rel_task_dir}（共 {len(files)} 个文件）",
            f"已含验收记录 : {'是（Acceptance.md 存在）' if has_acceptance else '否'}",
            f"台账清理     : 移除 ProjectBoard.md 中的 Ticket Index 与 Attention Queue 行",
            f"度量清理     : {'保留 Workflow/Metrics.md 记录 (--keep-metrics)' if keep_metrics else '同步移除 Workflow/Metrics.md 中对应行'}",
        ]
        _confirm_delete(summary, yes=yes)

        shutil.rmtree(task_dir)
        ticket_removed = remove_board_ticket(project_root, task_id)
        attention_removed = clear_board_attention(project_root, task_id)
        metrics_removed = False if keep_metrics else remove_metrics_row(project_root, task_id)
    else:
        ticket_removed = False
        attention_removed = False
        metrics_removed = False

    payload: dict[str, object] = {
        "ok": True,
        "action": "delete-task",
        "status": "dry-run" if dry_run else "ok",
        "task_id": task_id,
        "task_dir": str(task_dir),
        "relative_task_dir": rel_task_dir,
        "removed_files": files,
        "file_count": len(files),
        "had_acceptance": has_acceptance,
        "board_ticket_removed": ticket_removed,
        "board_attention_removed": attention_removed,
        "metrics_removed": metrics_removed,
        "keep_metrics": keep_metrics,
        "dry_run": dry_run,
    }
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        if dry_run:
            print(f"[DRY RUN] 将删除任务 {task_id}（{rel_task_dir}，共 {len(files)} 个文件）并清理 ProjectBoard.md")
        else:
            print(f"已删除任务：{task_id}（{rel_task_dir}，共 {len(files)} 个文件），并已同步清理台账")
    return 0


def add_delete_task_arguments(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Register delete-task / task rm subcommand arguments."""
    parser.add_argument(
        "task_dir",
        help="任务 ID（如 tsk-01）或任务目录路径",
    )
    parser.add_argument(
        "-p",
        "--project",
        help="可选项目根目录（传入纯 Task ID 时用于定位）",
    )
    parser.add_argument(
        "--keep-metrics",
        action="store_true",
        help="保留 Workflow/Metrics.md 中该任务的历史统计行",
    )
    parser.add_argument("-n", "--dry-run", action="store_true", help="仅预览将删除的文件，不实际删除")
    parser.add_argument("-y", "--yes", action="store_true", help="跳过交互确认直接删除")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    return parser


def run_delete_task_args(args: argparse.Namespace) -> int:
    """Execute delete-task command from parsed argparse namespace."""
    project_path = Path(args.project) if getattr(args, "project", None) else None
    return delete_task(
        args.task_dir,
        project=project_path,
        keep_metrics=bool(args.keep_metrics),
        dry_run=bool(args.dry_run),
        yes=bool(args.yes),
        as_json=bool(args.json),
    )
