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
from .task_id import list_project_tasks, next_task_id
from .validate_handover import _load_profile_identity

_LEVEL_DEFAULTS_RISK: dict[str, str] = {
    "L0": "R0",
    "L1": "R1",
    "L2": "R2",
    "L3": "R3",
}


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _normalize_level(raw: str) -> str:
    cleaned = raw.strip().upper()
    if cleaned in {"0", "1", "2", "3"}:
        cleaned = f"L{cleaned}"
    if cleaned not in _LEVEL_DEFAULTS_RISK:
        raise UsageError(f"--level 非法：{raw!r}（仅支持 L0 / L1 / L2 / L3）")
    return cleaned


def _normalize_risk(raw: str | None, resolved_level: str) -> str:
    if raw is None:
        return _LEVEL_DEFAULTS_RISK[resolved_level]
    cleaned = raw.strip().upper()
    if cleaned in {"0", "1", "2", "3"}:
        cleaned = f"R{cleaned}"
    if cleaned not in {"R0", "R1", "R2", "R3"}:
        raise UsageError(f"--risk 非法：{raw!r}（仅支持 R0 / R1 / R2 / R3）")
    return cleaned


def _resolve_level_and_risk(
    *,
    l0: bool,
    l2: bool,
    level: str | None,
    risk: str | None,
) -> tuple[str, str]:
    chosen: list[str] = []
    if l0:
        chosen.append("L0")
    if l2:
        chosen.append("L2")
    if level is not None:
        chosen.append(_normalize_level(level))
    if len(set(chosen)) > 1:
        raise UsageError(f"任务级别参数冲突：{', '.join(chosen)}；请只指定一个级别")
    resolved_level = chosen[0] if chosen else "L1"
    resolved_risk = _normalize_risk(risk, resolved_level)
    return resolved_level, resolved_risk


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
        errors="replace",
        capture_output=True,
        check=False,
        env=env,
    )
    branch_proc = subprocess.run(
        ["git", "-c", "core.quotepath=false", "-C", str(project_root), "rev-parse", "--abbrev-ref", "HEAD"],
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
        env=env,
    )
    branch = branch_proc.stdout.strip() if branch_proc.returncode == 0 and (branch_proc.stdout or "").strip() else "main"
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
    task_level: str,
    risk_level: str,
    project_profile: str,
    profile_hash: str,
    branch: str,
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
    if re.search(r"^Task Level[:：]", text, re.MULTILINE):
        text = _replace_field_line(
            text, "Task Level", f"{task_level} / Risk Level: {risk_level}"
        )
    if re.search(r"^Branch[:：]", text, re.MULTILINE):
        text = _replace_field_line(text, "Branch", branch)
    else:
        text = re.sub(
            r"^(Profile Hash[:：].*)$",
            rf"\1\nBranch: {branch}",
            text,
            count=1,
            flags=re.MULTILINE,
        )
    if re.search(r"^Base Commit[:：]", text, re.MULTILINE):
        text = _replace_field_line(text, "Base Commit", base_commit)
    else:
        text = re.sub(
            r"^(Branch[:：].*)$",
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


def _format_l0_scope_entry(raw: str) -> str:
    cleaned = raw.strip().strip("`")
    match = re.match(r"^(ALLOW|MODIFY|CREATE|DELETE)\s+(.+)$", cleaned, re.IGNORECASE)
    if match:
        action = match.group(1).upper()
        pattern = match.group(2).strip().strip("`")
        return f"{action} `{pattern}`"
    return f"ALLOW `{cleaned}`"


def _build_l0_brief(
    *,
    task_id: str,
    project_profile: str,
    profile_hash: str,
    branch: str,
    base_commit: str,
    created_at: str,
    title: str | None,
    gate: str | None = None,
    scopes: list[str] | None = None,
    forbidden: list[str] | None = None,
) -> str:
    clean_title = title.strip() if title and title.strip() else ""
    title_suffix = f" — {clean_title}" if clean_title else ""
    clean_gate = gate.strip() if gate and gate.strip() else ""
    if clean_gate:
        if re.match(r"^MANUAL\s*[:：]", clean_gate, re.IGNORECASE):
            acceptance_line = f"CEO_MANUAL_ACCEPTANCE / CEO / {clean_gate}"
        else:
            unquoted = clean_gate.strip("`")
            acceptance_line = f"WORKER_AUTOMATABLE / WORKER / `{unquoted}`"
    elif clean_title:
        acceptance_line = f"CEO_MANUAL_ACCEPTANCE / CEO / MANUAL: {clean_title}"
    else:
        acceptance_line = (
            "CEO_MANUAL_ACCEPTANCE / CEO / MANUAL: <验收标准或改写为 WORKER_AUTOMATABLE / WORKER / `命令`>"
        )

    scope_items = [
        _format_l0_scope_entry(item)
        for item in (scopes or [])
        if item and item.strip()
    ]
    if not scope_items:
        scope_items = ["ALLOW `<path>`"]

    forbid_items = [
        f"FORBIDDEN `{item.strip().strip('`')}`"
        for item in (forbidden or [])
        if item and item.strip()
    ]
    if not forbid_items:
        forbid_items = [
            "FORBIDDEN `AGENTS.md`",
            "FORBIDDEN `scripts/**`",
            "FORBIDDEN `.agents/**`",
        ]

    boundary_parts = [*scope_items, *forbid_items, "Computer-Use Authorization: NONE"]
    return (
        f"# TASK BRIEF (L0) — {task_id}{title_suffix}\n\n"
        f"Task ID: {task_id} / Task Level: L0 / Workflow Version: {WORKFLOW_VERSION} / Branch: {branch} / Base Commit: {base_commit}\n"
        f"Project Profile: {project_profile}\n"
        f"Profile Hash: {profile_hash}\n"
        f"Created At: {created_at}\n"
        f"目标与验收: {acceptance_line}\n"
        f"文件边界: {'; '.join(boundary_parts)}\n"
    )


def create_task(
    project: Path,
    *,
    title: str | None = None,
    l0: bool = False,
    l2: bool = False,
    level: str | None = None,
    risk: str | None = None,
    gate: str | None = None,
    scopes: list[str] | None = None,
    forbidden: list[str] | None = None,
) -> dict[str, object]:
    """Allocate the next tsk-NN directory, write prefilled TaskBrief.md, and register in ProjectBoard.md."""
    resolved_level, resolved_risk = _resolve_level_and_risk(
        l0=l0, l2=l2, level=level, risk=risk
    )
    is_l0 = resolved_level == "L0"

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

    if not is_l0:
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
    if is_l0:
        brief_text = _build_l0_brief(
            task_id=task_id,
            project_profile=project_profile,
            profile_hash=profile_hash,
            branch=branch,
            base_commit=base_commit,
            created_at=created_at,
            title=title,
            gate=gate,
            scopes=scopes,
            forbidden=forbidden,
        )
    else:
        brief_text = _build_standard_brief(
            template_text,
            task_id=task_id,
            task_level=resolved_level,
            risk_level=resolved_risk,
            project_profile=project_profile,
            profile_hash=profile_hash,
            branch=branch,
            base_commit=base_commit,
            created_at=created_at,
            title=title,
        )

    brief_path = task_dir / "TaskBrief.md"
    brief_path.write_text(brief_text, encoding="utf-8")

    # Auto-register in ProjectBoard.md (0-token mechanical ledger)
    l0_modules = "-"
    if is_l0 and scopes:
        clean_scopes = [s.strip().strip("`") for s in scopes if s and s.strip()]
        if clean_scopes:
            preview = ", ".join(clean_scopes[:3])
            l0_modules = preview + (" ..." if len(clean_scopes) > 3 else "")

    upsert_board_ticket(
        root,
        task_id=task_id,
        level=resolved_level,
        status="EXECUTING" if is_l0 else "PLANNING",
        branch=branch,
        plan_version="L0-mini" if is_l0 else "-",
        modules=l0_modules,
        summary=(title.strip() if title and title.strip() else "待补充简报"),
    )

    rel_task_dir = task_dir.relative_to(root).as_posix()
    return {
        "ok": True,
        "task_id": task_id,
        "level": resolved_level,
        "risk": resolved_risk,
        "l0": is_l0,
        "l2": resolved_level == "L2",
        "branch": branch,
        "task_dir": str(task_dir),
        "relative_task_dir": rel_task_dir,
        "brief_path": str(brief_path),
        "base_commit": base_commit,
        "project_profile": project_profile,
        "profile_hash": profile_hash,
        "created_at": created_at,
        "l0_scope_ready": bool(is_l0 and scopes),
    }


def add_new_task_arguments(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Register new-task / task new subcommand arguments."""
    parser.add_argument(
        "project",
        nargs="?",
        default=".",
        help="目标项目根目录（默认当前目录）",
    )
    parser.add_argument("-t", "--title", help="任务标题/目标摘要")
    parser.add_argument(
        "-l",
        "--level",
        help="任务级别 L0|L1|L2|L3（默认 L1；L2 默认开启独立 Watchdog 语义审计）",
    )
    parser.add_argument(
        "-r",
        "--risk",
        help="初始风险级别 R0|R1|R2|R3（默认与任务级别对齐）",
    )
    parser.add_argument(
        "--gate",
        help="L0 单行验证门禁命令（或 MANUAL: ...；未传时 L0 默认按标题生成 MANUAL 验收项）",
    )
    parser.add_argument(
        "--scope",
        action="append",
        help="L0 允许写入路径或 glob（可重复传入，默认生成 ALLOW 边界，允许修改与新建）",
    )
    parser.add_argument(
        "--forbidden",
        action="append",
        help="L0 禁止触碰路径或 glob（可重复传入；未传时使用 AGENTS.md/scripts/**/.agents/** 安全基线）",
    )
    parser.add_argument("--l0", action="store_true", help="创建 L0 mini 任务简报（兼容旧别名）")
    parser.add_argument("--l2", action="store_true", help="创建 L2 复杂任务简报（兼容旧别名）")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    return parser


def run_new_task_args(args: argparse.Namespace) -> int:
    """Execute new-task command from parsed argparse namespace."""
    result = create_task(
        Path(args.project),
        title=args.title,
        l0=bool(args.l0),
        l2=bool(getattr(args, "l2", False)),
        level=getattr(args, "level", None),
        risk=getattr(args, "risk", None),
        gate=getattr(args, "gate", None),
        scopes=getattr(args, "scope", None),
        forbidden=getattr(args, "forbidden", None),
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    rel = result["relative_task_dir"]
    lvl = result["level"]
    rsk = result["risk"]
    print(
        f"已创建 {lvl}/{rsk} 任务：{result['task_id']} -> {rel}/TaskBrief.md"
        f"（Branch: {result['branch']}，已自动登记 ProjectBoard.md）"
    )
    tid = result["task_id"]
    if result["l0"]:
        if result["l0_scope_ready"]:
            print(
                f"下一步（L0 免写 ExecutionReport）：直接施工 -> "
                f"task verify {tid} -l L0 -> task accept {tid} -l L0 -d ACCEPT"
            )
        else:
            print(
                f"下一步（L0）：替换 TaskBrief.md 中 ALLOW `<path>` 为真实路径（或重跑加 --scope）-> "
                f"直接施工 -> task verify {tid} -l L0 -> task accept {tid} -l L0 -d ACCEPT"
            )
    elif result["l2"]:
        print("下一步：填写 TaskBrief.md 后交独立 Planner 出 L2 Plan-v01.md（默认 Verification Mode: AI_WATCHDOG）")
    else:
        print("下一步：填写 TaskBrief.md 后直接交 Planner 出 Plan-v01.md（无需运行 task stage）")
    return 0


def add_task_list_arguments(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Register `task list` subcommand arguments."""
    parser.add_argument(
        "project",
        nargs="?",
        default=".",
        help="目标项目根目录（默认当前目录）",
    )
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    return parser


def run_task_list_args(args: argparse.Namespace) -> int:
    """Execute `task list` command from parsed argparse namespace."""
    project = Path(args.project).expanduser().resolve()
    if not (project / "AgentContext").is_dir():
        raise UsageError(f"未在目标目录检测到 AgentContext/：{project}")
    tasks = list_project_tasks(project)
    if args.json:
        print(
            json.dumps(
                {"status": "ok", "project": str(project), "count": len(tasks), "tasks": tasks},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if not tasks:
        print(f"{project} 暂无 tsk-NN 任务（可用 task new -t \"...\" 创建）")
        return 0
    print(f"任务列表（{project}，共 {len(tasks)} 项）：")
    for item in tasks:
        print(
            f"  {item['task_id']:<8} {item['level']}/{item['risk']:<3}  "
            f"[{item['status']:<16}]  {item['title']}"
        )
    return 0
