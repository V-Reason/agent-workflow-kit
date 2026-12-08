"""Data-driven REPL command registry and minimal /help renderer."""

from __future__ import annotations

from dataclasses import dataclass

from .ui import Palette


@dataclass(frozen=True)
class Command:
    """Single REPL slash-command specification."""

    name: str
    description: str
    aliases: tuple[str, ...] = ()
    arg_hint: str = ""


COMMANDS: tuple[Command, ...] = (
    Command("help", "显示命令列表", ("?", "h")),
    Command("project", "查看或绑定项目目录", ("cd",), "[dir]"),
    Command("create", "新建项目或空 Unity 工程", (), "[dir]"),
    Command("attach", "装配现有项目或追加层", (), "[dir]"),
    Command("sync", "检查或同步套件更新", (), "[dir]"),
    Command("reinstall", "清理并重装工作流文件", (), "[dir]"),
    Command("backup", "备份当前工作流文件", (), "[dir]"),
    Command("remove", "移除项目中的工作流文件", (), "[dir]"),
    Command("profile", "管理声明式 profile", (), "<list|validate|init>"),
    Command("wizard", "极简引导装配"),
    Command("new-task", "新建 tsk-NN 任务目录并生成简报", (), "[dir]"),
    Command("stage", "生成 FeedDrop 与补料轮", (), "<task_dir>"),
    Command("validate", "校验交接包与 Diff 边界", (), "[task_dir]"),
    Command("approve", "CEO 审批最新 Plan 并生成 ApprovalRecord", (), "<task_dir>"),
    Command("accept", "CEO 终审签收并标记人工 AC", (), "<task_dir>"),
    Command("status", "查看托管状态", (), "[dir]"),
    Command("doctor", "离线完整性自检", (), "[dir]"),
    Command("clear", "清屏", ("cls",)),
    Command("quit", "退出 CLI", ("exit", "q")),
)

COMMAND_MAP: dict[str, Command] = {}
for _command in COMMANDS:
    COMMAND_MAP[_command.name] = _command
    for _alias in _command.aliases:
        COMMAND_MAP[_alias] = _command

GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("装配与同步", ("create", "attach", "sync", "reinstall", "backup", "remove", "profile", "wizard")),
    ("任务与门禁", ("new-task", "stage", "validate", "approve", "accept")),
    ("状态与会话", ("project", "status", "doctor", "help", "clear", "quit")),
)


def render_help(palette: Palette) -> str:
    """Render concise grouped /help text."""
    heads = {
        cmd.name: f"/{cmd.name}" + (f" {cmd.arg_hint}" if cmd.arg_hint else "")
        for cmd in COMMANDS
    }
    col_width = max((len(head) for head in heads.values()), default=24) + 2
    lines: list[str] = []
    grouped: set[str] = set()
    for group_name, names in GROUPS:
        section: list[str] = []
        for name in names:
            command = COMMAND_MAP.get(name)
            if command is None or command.name != name or command.name in grouped:
                continue
            grouped.add(command.name)
            head = heads[command.name]
            section.append(f"  {head:<{col_width}}{command.description}")
        if section:
            lines.append(palette.accent(group_name))
            lines.extend(section)
    leftovers = [cmd for cmd in COMMANDS if cmd.name not in grouped]
    if leftovers:
        lines.append(palette.accent("其他"))
        for command in leftovers:
            head = heads[command.name]
            lines.append(f"  {head:<{col_width}}{command.description}")
    return "\n".join(lines)


__all__ = ["Command", "COMMANDS", "COMMAND_MAP", "GROUPS", "render_help"]
