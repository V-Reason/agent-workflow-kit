"""Unified REPL command registry and structured help rendering."""

from __future__ import annotations

from dataclasses import dataclass

from .command_specs import (
    COMMAND_SPEC_MAP,
    DOMAIN_ACTION_MAP,
    DOMAIN_SUMMARIES,
    LEGACY_TO_CANONICAL,
    REPL_SESSION_SUMMARIES,
    find_command_spec,
    render_command_card,
    resolve_tokens_to_spec,
)
from .ui import Palette


@dataclass(frozen=True)
class Command:
    """REPL top-level command or legacy shortcut definition."""

    name: str
    description: str
    aliases: tuple[str, ...] = ()
    arg_hint: str = ""
    visible_in_menu: bool = True


COMMANDS: tuple[Command, ...] = (
    Command("project", "项目管理域（或 /project <目录> 绑定默认项目）", arg_hint="[目录|动作]"),
    Command("task", "任务流转域（list/new/rm/stage/validate/approve/verify/accept）", arg_hint="<动作>"),
    Command("profile", "声明式 Profile 域（list/validate/init）", arg_hint="<动作>"),
    Command("status", "等价 /project status：查看当前/目标项目托管状态", arg_hint="[path]"),
    Command("doctor", "等价 /project doctor：运行离线完整性自检", arg_hint="[path]"),
    Command("wizard", "交互式装配/同步/重装/备份/移除引导向导"),
    Command("help", "查看命令总览，或查单条命令参数明细（/help <域> <动作>）", ("?",), arg_hint="[域|命令]"),
    Command("clear", "清屏", ("cls",)),
    Command("quit", "退出 REPL", ("exit", "q")),
)

_LEGACY_SHORTCUTS: tuple[Command, ...] = (
    Command("create", "等价 /project create", arg_hint="<path>", visible_in_menu=False),
    Command("attach", "等价 /project attach", arg_hint="<path>", visible_in_menu=False),
    Command("sync", "等价 /project sync", arg_hint="[path]", visible_in_menu=False),
    Command("reinstall", "等价 /project reinstall", arg_hint="<path>", visible_in_menu=False),
    Command("backup", "等价 /project backup", arg_hint="[path]", visible_in_menu=False),
    Command("remove", "等价 /project remove", arg_hint="<path>", visible_in_menu=False),
    Command("new-task", "等价 /task new", arg_hint="[project]", visible_in_menu=False),
    Command("delete-task", "等价 /task rm", ("rm-task",), arg_hint="<task>", visible_in_menu=False),
    Command("stage", "等价 /task stage", arg_hint="<task>", visible_in_menu=False),
    Command("validate", "等价 /task validate", arg_hint="<task>", visible_in_menu=False),
    Command("approve", "等价 /task approve", arg_hint="<task>", visible_in_menu=False),
    Command("verify", "等价 /task verify", arg_hint="<task>", visible_in_menu=False),
    Command("accept", "等价 /task accept", arg_hint="<task>", visible_in_menu=False),
)

COMMAND_MAP: dict[str, Command] = {}
for _cmd in (*COMMANDS, *_LEGACY_SHORTCUTS):
    COMMAND_MAP[_cmd.name] = _cmd
    for _alias in _cmd.aliases:
        COMMAND_MAP[_alias] = _cmd

GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("项目生命周期（/project · 装配与同步）", ("project create", "project attach", "project status", "project doctor", "project sync", "project reinstall", "project backup", "project remove")),
    ("单任务全流程（/task · 任务与门禁）", ("task list", "task new", "task rm", "task stage", "task validate", "task approve", "task verify", "task accept")),
    ("声明式扩展（/profile）", ("profile list", "profile validate", "profile init")),
    ("快捷入口与会话", ("status", "doctor", "project", "wizard", "help", "clear", "quit")),
)


def _render_domain_overview(domain: str, palette: Palette) -> str:
    lines = [
        f"{palette.bold('/' + domain)} — {DOMAIN_SUMMARIES[domain]}",
        f"{palette.meta('用法:')} /{domain} <动作> [目标] [选项]",
        "",
        palette.meta("可用动作:"),
    ]
    for spec in DOMAIN_ACTION_MAP.get(domain, ()):
        pos = " ".join(p.metavar for p in spec.positionals)
        sig = f"/{domain} {spec.action} {pos}".strip()
        lines.append(f"  {palette.info(f'{sig:<30}')} {spec.summary}")
    lines.append("")
    lines.append(palette.muted(f"查看具体命令参数含义：/help {domain} <动作>  或  /{domain} <动作> ?"))
    return "\n".join(lines)


def render_help(palette: Palette, *, topic: str | None = None) -> str:
    """Render grouped command summary, or a detailed parameter card for one command/domain."""
    if topic and topic.strip():
        raw_tokens = [tok.lstrip("/") for tok in topic.strip().split() if tok.strip()]
        if raw_tokens:
            first = raw_tokens[0].lower()
            if len(raw_tokens) == 1 and first in DOMAIN_SUMMARIES:
                return _render_domain_overview(first, palette)
            spec, domain_only, _ = resolve_tokens_to_spec(raw_tokens)
            if spec is not None:
                return render_command_card(spec, palette, in_repl=True)
            if domain_only in DOMAIN_SUMMARIES:
                return _render_domain_overview(domain_only, palette)
            if first in LEGACY_TO_CANONICAL:
                canon = find_command_spec(*LEGACY_TO_CANONICAL[first])
                if canon is not None:
                    return render_command_card(canon, palette, in_repl=True)
            if first in REPL_SESSION_SUMMARIES:
                usage, desc = REPL_SESSION_SUMMARIES[first]
                return f"{palette.bold(usage)} — {desc}"
            return palette.hint(f"未找到命令 '{topic.strip()}'，输入 /help 查看全部命令")

    lines: list[str] = [
        palette.bold("Agent Workflow Kit 统一命令总览"),
        palette.muted("规范格式：/<域> <动作> [目标] [选项]  │  提示：输入命令后按 [Space] 看底栏参数含义，或输入 <命令> ? 查参数卡"),
    ]
    for title, items in GROUPS:
        lines.append("")
        lines.append(palette.meta(title))
        for item in items:
            parts = item.split()
            if len(parts) == 2 and (spec := find_command_spec(parts[0], parts[1])) is not None:
                pos = " ".join(p.metavar for p in spec.positionals)
                sig = f"/{spec.domain} {spec.action} {pos}".strip()
                lines.append(f"  {palette.info(f'{sig:<34}')} {spec.summary}")
            else:
                usage, desc = REPL_SESSION_SUMMARIES.get(item, (f"/{item}", ""))
                if item in COMMAND_MAP and item not in REPL_SESSION_SUMMARIES:
                    cmd = COMMAND_MAP[item]
                    usage = f"/{cmd.name} {cmd.arg_hint}".strip()
                    desc = cmd.description
                lines.append(f"  {palette.info(f'{usage:<34}')} {desc}")
    lines.append("")
    lines.append(palette.muted("支持旧平铺命令兼容（如 /new-task、/validate --for），任务参数 <task> 支持直传 tsk-01"))
    return "\n".join(lines)
