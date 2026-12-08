"""Create a new tsk-NN task directory, prefill TaskBrief.md with Base Commit, and update ProjectBoard.md."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path

from . import WORKFLOW_VERSION
from .errors import UsageError
from .ledger import upsert_board_ticket
from .lockfile import LOCK_PATH, PROFILE_PATH, legacy_context_error
from .task_id import next_task_id
from .validate_handover import _load_profile_identity


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _detect_base_commit(project_root: Path, created_at: str) -> tuple[str, str]:
    """Return (branch_name, base_commit_or_timestamp)."""
    if not (project_root / ".git").exists():
        return "-", f"{created_at}（非 Git 工作区，可恢复副本时间）"
    env = os.environ.copy()
    env["GIT_OPTIONAL_LOCKS"] = "0"
    head = subprocess.run(
        ["git", "-C", str(project_root), "rev-parse", "HEAD"],
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
        env=env,
    )
    branch_proc = subprocess.run(
        ["git", "-C", str(project_root), "rev-parse", "--abbrev-ref", "HEAD"],
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
        env=env,
    )
    branch = branch_proc.stdout.strip() if branch_proc.returncode == 0 and branch_proc.stdout.strip() else "main"
    commit = head.stdout.strip()
    if head.returncode == 0 and commit:
        return branch, commit
    return branch, f"{created_at}（Git 仓库无提交，可恢复副本时间）"


def _replace_field_line(text: str, key: str, value: str) -> str:
    pattern = re.compile(rf"^({re.escape(key)}[:：][ \t]*).*$", re.MULTILINE)
    if pattern.search(text):
        return pattern.sub(lambda m: f"{m.group(1)}{value}", text, count=1)
    return text


def _build_standard_brief(
    template_text: str,
    *,
    task_id: str,
    project_profile: str,
    profile_hash: str,
    base_commit: str,
    created_at: str,
    title: str | None,
) -> str:
    text = template_text.replace("GD-YYYY-NNNN", task_id)
    text = re.sub(r"\btsk-NN\b", task_id, text)
    text = _replace_field_line(text, "Task ID", task_id)
    text = _replace_field_line(text, "Workflow Version", WORKFLOW_VERSION)
    text = _replace_field_line(text, "Project Profile", project_profile)
    text = _replace_field_line(text, "Profile Hash", profile_hash)
    if re.search(r"^Base Commit[:：]", text, re.MULTILINE):
        text = _replace_field_line(text, "Base Commit", base_commit)
    else:
        text = re.sub(
            r"^(Profile Hash[:：].*)$",
            rf"\1\nBase Commit: {base_commit}",
            text,
            count=1,
            flags=re.MULTILINE,
        )
    if re.search(r"^Created At[:：]", text, re.MULTILINE):
        text = _replace_field_line(text, "Created At", created_at)
    else:
        text = re.sub(
            r"^(Base Commit[:：].*)$",
            rf"\1\nCreated At: {created_at}",
            text,
            count=1,
            flags=re.MULTILINE,
        )
    if title:
        clean_title = title.strip()
        text = re.sub(
            r"^(#\s+TASK BRIEF[^\n]*)$",
            rf"\1 — {clean_title}",
            text,
            count=1,
            flags=re.MULTILINE,
        )
        text = text.replace("<可观察行为描述的期望结果>", clean_title, 1)
    return text


def _build_l0_brief(
    *,
    task_id: str,
    project_profile: str,
    profile_hash: str,
    base_commit: str,
    created_at: str,
    title: str | None,
) -> str:
    title_suffix = f" — {title.strip()}" if title and title.strip() else ""
    objective = title.strip() if title and title.strip() else "`<命令>`"
    return (
        f"# TASK BRIEF (L0) — {task_id}{title_suffix}\n\n"
        f"Task ID: {task_id} / Task Level: L0 / Workflow Version: {WORKFLOW_VERSION} / Base Commit: {base_commit}\n"
        f"Project Profile: {project_profile}\n"
        f"Profile Hash: {profile_hash}\n"
        f"Created At: {created_at}\n"
        f"目标与验收: WORKER_AUTOMATABLE / WORKER / {objective}\n"
        "文件边界: MODIFY `<path>`; FORBIDDEN `<path>`; Computer-Use Authorization: NONE\n"
    )


def create_task(
    project: Path,
    *,
    title: str | None = None,
    l0: bool = False,
) -> dict[str, object]:
    """Allocate the next tsk-NN directory, write prefilled TaskBrief.md, and register in ProjectBoard.md."""
    root = project.resolve()
    if not root.is_dir():
        raise UsageError(f"项目目录不存在：{root}")
    if (legacy_msg := legacy_context_error(root)) is not None:
        raise UsageError(legacy_msg)

    tasks_dir = root / "AgentContext" / "Tasks"
    identity = _load_profile_identity(tasks_dir)
    if identity is None:
        raise UsageError(
            f"项目缺少合法 {WORKFLOW_VERSION} {PROFILE_PATH} / {LOCK_PATH}，请先运行 create 或 attach"
        )
    project_profile, profile_hash = identity

    if not l0:
        template_path = tasks_dir / "Templates" / "TaskBrief.md"
        if not template_path.is_file():
            raise UsageError(f"缺少任务模板：{template_path}（请先运行 doctor 或 sync）")
        template_text = template_path.read_text(encoding="utf-8")
    else:
        template_text = ""

    tasks_dir.mkdir(parents=True, exist_ok=True)
    task_id = next_task_id(tasks_dir)
    task_dir = tasks_dir / task_id
    try:
        task_dir.mkdir(exist_ok=False)
    except FileExistsError as exc:
        raise UsageError(f"任务目录已存在（并发冲突）：{task_dir}") from exc

    created_at = _now_iso()
    branch, base_commit = _detect_base_commit(root, created_at)
    if l0:
        brief_text = _build_l0_brief(
            task_id=task_id,
            project_profile=project_profile,
            profile_hash=profile_hash,
            base_commit=base_commit,
            created_at=created_at,
            title=title,
        )
    else:
        brief_text = _build_standard_brief(
            template_text,
            task_id=task_id,
            project_profile=project_profile,
            profile_hash=profile_hash,
            base_commit=base_commit,
            created_at=created_at,
            title=title,
        )

    brief_path = task_dir / "TaskBrief.md"
    brief_path.write_text(brief_text, encoding="utf-8")

    # Auto-register in ProjectBoard.md (0-token mechanical ledger)
    upsert_board_ticket(
        root,
        task_id=task_id,
        level="L0" if l0 else "L1",
        status="EXECUTING" if l0 else "PLANNING",
        branch=branch if l0 else f"ai/{task_id}",
        plan_version="L0-mini" if l0 else "-",
        modules="-",
        summary=(title.strip() if title and title.strip() else "待补充简报"),
    )

    rel_task_dir = task_dir.relative_to(root).as_posix()
    return {
        "ok": True,
        "task_id": task_id,
        "l0": l0,
        "task_dir": str(task_dir),
        "relative_task_dir": rel_task_dir,
        "brief_path": str(brief_path),
        "base_commit": base_commit,
        "project_profile": project_profile,
        "profile_hash": profile_hash,
        "created_at": created_at,
    }


def add_new_task_arguments(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Register new-task subcommand arguments."""
    parser.add_argument(
        "project",
        nargs="?",
        default=".",
        help="目标项目根目录（默认当前目录）",
    )
    parser.add_argument("--title", help="任务标题/目标摘要")
    parser.add_argument("--l0", action="store_true", help="创建 L0 mini 任务简报")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    return parser


def run_new_task_args(args: argparse.Namespace) -> int:
    """Execute new-task command from parsed argparse namespace."""
    result = create_task(
        Path(args.project),
        title=args.title,
        l0=bool(args.l0),
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    rel = result["relative_task_dir"]
    print(f"已创建任务：{result['task_id']} -> {rel}/TaskBrief.md（已自动登记 ProjectBoard.md）")
    if result["l0"]:
        print(f"下一步：补充文件边界后派 Worker 施工，完成后运行 verify {rel} --l0")
    else:
        print(f"下一步：填写 TaskBrief.md 后直接交 Planner 出 Plan-v01.md（无需运行 stage）")
    return 0
