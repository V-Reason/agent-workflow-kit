"""Minimal interactive REPL with completion hints and stdlib fallback."""

from __future__ import annotations

import os
import shlex
import sys
from pathlib import Path
from typing import Callable

from . import KIT_VERSION
from .commands import COMMANDS, COMMAND_MAP, render_help
from .lockfile import PROFILE_PATH
from .ui import SYMBOLS, Palette, strip_ansi

_COMMAND_FLAGS: dict[str, tuple[tuple[str, str], ...]] = {
    "create": (
        ("--layers", "指定装配层"),
        ("--name", "项目名称"),
        ("--variable", "模板变量 key=value"),
        ("--dry-run", "仅预览不写入"),
        ("--yes", "跳过确认直接写入"),
        ("--git-init", "初始化 Git"),
        ("--install-python-deps", "运行 uv sync"),
        ("--no-git-track-workflow", "Git 忽略工作流文件"),
        ("--git-track-workflow", "Git 追踪工作流文件"),
        ("--git-lfs", "为 Unity 资产启用 Git LFS"),
        ("--no-git-lfs", "关闭 Unity Git LFS"),
        ("--accept-protected", "允许受保护配置合并"),
        ("--json", "输出 JSON"),
    ),
    "attach": (
        ("--layers", "指定装配层"),
        ("--add-layers", "增量追加非 starter 层"),
        ("--name", "项目名称"),
        ("--variable", "模板变量 key=value"),
        ("--dry-run", "仅预览不写入"),
        ("--yes", "跳过确认直接写入"),
        ("--allow-dirty", "允许脏工作区"),
        ("--accept-protected", "允许受保护配置合并"),
        ("--no-git-track-workflow", "Git 忽略工作流文件"),
        ("--git-track-workflow", "Git 追踪工作流文件"),
        ("--git-lfs", "为 Unity 资产启用 Git LFS"),
        ("--no-git-lfs", "关闭 Unity Git LFS"),
        ("--json", "输出 JSON"),
    ),
    "sync": (
        ("--check", "仅检查不写入"),
        ("--apply", "应用安全更新"),
        ("--diff", "预览文本差异"),
        ("--update-seeded", "更新未修改的 SEEDED 模板"),
        ("--from", "指定 kit 根目录"),
        ("--allow-dirty", "允许脏工作区"),
        ("--accept-protected", "允许受保护配置合并"),
        ("--json", "输出 JSON"),
    ),
    "reinstall": (
        ("--layers", "覆盖层组合"),
        ("--name", "项目名"),
        ("--with-seeded", "覆盖核心 SEEDED 模板"),
        ("--backup", "重装前先备份"),
        ("--backup-to", "备份输出路径"),
        ("--from", "指定 kit 根目录"),
        ("--git-track", "让 Git 追踪工作流文件"),
        ("--no-git-track", "不让 Git 追踪工作流文件"),
        ("--git-lfs", "启用 Unity Git LFS"),
        ("--no-git-lfs", "不启用 Unity Git LFS"),
        ("--dry-run", "只预演不写入"),
        ("--allow-dirty", "允许脏工作区"),
        ("--yes", "跳过确认直接执行"),
        ("--json", "输出 JSON"),
    ),
    "backup": (
        ("--to", "备份输出 zip 或目录"),
        ("--dry-run", "只预览不写入"),
        ("--json", "输出 JSON"),
    ),
    "remove": (
        ("--keep-context", "保留任务台账与上下文文档"),
        ("--backup", "删除前先备份"),
        ("--backup-to", "备份输出路径"),
        ("--dry-run", "只预览不删除"),
        ("--allow-dirty", "允许脏工作区"),
        ("--yes", "跳过确认直接执行"),
        ("--json", "输出 JSON"),
    ),
    "status": (("--json", "输出 JSON"),),
    "doctor": (("--json", "输出 JSON"),),
    "profile": (
        ("--profile-root", "外部 profile 目录"),
        ("--id", "新 profile ID"),
        ("--json", "输出 JSON"),
    ),
    "stage": (
        ("--chat", "导出网页端 Chat 投喂包（必传）"),
        ("--role", "目标角色 planner|secretary|worker|watchdog"),
        ("--advisors", "叠加顾问技能"),
        ("--files", "加入 L3 源文件"),
        ("--from-list", "从文件清单读取路径"),
        ("--append", "追加 NeedFiles 补料轮"),
        ("--reason", "记录本轮未知项"),
        ("--no-chat-safe", "保留冷门后缀"),
        ("--git-diff", "近期 Git log 条数"),
        ("--budget-limit", "Token 警告阈值"),
        ("--json", "输出 JSON"),
    ),
    "validate": (
        ("--for", "模式 planner|worker|watchdog|archive"),
        ("--l0", "L0 快速通道"),
        ("--list", "列出必查件"),
        ("--json", "输出 JSON"),
    ),
    "new-task": (
        ("--title", "任务标题/目标摘要"),
        ("--l0", "创建 L0 mini 简报"),
        ("--json", "输出 JSON"),
    ),
    "approve": (
        ("--plan", "指定 Plan 版本（必须最新）"),
        ("--conditions", "附加审批约束"),
        ("--approver", "指定批准人"),
        ("--watchdog", "强制开启 L2 独立 Watchdog（AI_WATCHDOG）"),
        ("--no-watchdog", "免独立 Watchdog，仅机器门禁（MACHINE_GATE）"),
        ("--force", "覆盖已有 ApprovalRecord"),
        ("--yes", "跳过交互确认"),
        ("--json", "输出 JSON"),
    ),
    "verify": (
        ("--l0", "L0 快速通道"),
        ("--timeout", "单条命令超时秒数"),
        ("--dry-run", "仅解析不执行"),
        ("--json", "输出 JSON"),
    ),
    "accept": (
        ("--decision", "ACCEPT|ACCEPT_WITH_FOLLOW_UP|REJECT"),
        ("--note", "验收备注或后续动作"),
        ("--ac", "覆盖 CEO 执行项结果"),
        ("--l0", "L0 快速通道"),
        ("--force", "覆盖已有决定"),
        ("--yes", "跳过交互确认"),
        ("--json", "输出 JSON"),
    ),
}

_ACCEPT_DECISIONS: tuple[tuple[str, str], ...] = (
    ("ACCEPT", "验收通过"),
    ("ACCEPT_WITH_FOLLOW_UP", "附后续任务通过"),
    ("REJECT", "驳回重做"),
)

_VALIDATE_MODES: tuple[tuple[str, str], ...] = (
    ("planner", "规划阶段检查"),
    ("worker", "施工阶段检查"),
    ("watchdog", "门禁验收检查"),
    ("archive", "归档完整检查"),
)

BUILTIN_LAYERS: tuple[tuple[str, str], ...] = (
    ("core", "工作流底座与技能"),
    ("generic", "通用项目骨架"),
    ("python", "Python 规范与门禁"),
    ("python-starter", "Python 四层 starter"),
    ("unity2d", "Unity 2D 规则与审计"),
    ("unity2d-starter", "Unity 空项目 starter"),
)

_BUILTIN_LAYERS = BUILTIN_LAYERS

_PROFILE_SUBCOMMANDS: tuple[tuple[str, str], ...] = (
    ("list", "列出可用 profile"),
    ("validate", "校验 profile 目录"),
    ("init", "初始化自定义 profile"),
)


def _split_command_line(text: str) -> list[str]:
    """Split REPL command input while preserving Windows backslashes."""
    if os.name == "nt":
        raw_tokens = shlex.split(text, posix=False)
        cleaned: list[str] = []
        for token in raw_tokens:
            if len(token) >= 2 and (
                (token.startswith('"') and token.endswith('"'))
                or (token.startswith("'") and token.endswith("'"))
            ):
                cleaned.append(token[1:-1])
            else:
                cleaned.append(token)
        return cleaned
    return shlex.split(text, posix=True)


def _path_candidates(
    partial: str,
    base_dir: Path,
    *,
    dirs_only: bool = False,
) -> list[tuple[str, int, str]]:
    """Suggest local files or directories relative to base_dir."""
    quote = ""
    raw_partial = partial
    if raw_partial.startswith(('"', "'")):
        quote = raw_partial[0]
        raw_partial = raw_partial[1:]
    normalized = raw_partial.replace("\\", "/")
    if "/" in normalized:
        parent_str, prefix = normalized.rsplit("/", 1)
        search_dir = (base_dir / parent_str) if parent_str else base_dir
        head_prefix = parent_str + "/"
    else:
        prefix = normalized
        search_dir = base_dir
        head_prefix = ""
    if not search_dir.is_dir():
        return []
    start = -len(partial) if partial else 0
    results: list[tuple[str, int, str]] = []
    try:
        entries = sorted(search_dir.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    except OSError:
        return []
    for entry in entries:
        if entry.name.startswith(".") and not prefix.startswith("."):
            continue
        if dirs_only and not entry.is_dir():
            continue
        if not entry.name.lower().startswith(prefix.lower()):
            continue
        suffix = "/" if entry.is_dir() else ""
        candidate = f"{quote}{head_prefix}{entry.name}{suffix}"
        meta = "目录" if entry.is_dir() else "文件"
        results.append((candidate, start, meta))
        if len(results) >= 12:
            break
    return results


def completion_candidates(
    text: str,
    *,
    base_dir: Path | None = None,
    layer_ids: tuple[tuple[str, str], ...] = _BUILTIN_LAYERS,
) -> list[tuple[str, int, str]]:
    """Return (text, start_position, description) tuples for interactive completion."""
    working_dir = (base_dir or Path.cwd()).resolve()
    stripped = text.lstrip()
    leading_ws = len(text) - len(stripped)
    if leading_ws > 0 and not stripped:
        return []

    if " " not in stripped:
        has_slash = stripped.startswith("/")
        prefix = stripped[1:].lower() if has_slash else stripped.lower()
        start = -len(stripped)
        matches: list[tuple[str, int, str]] = []
        for command in COMMANDS:
            if command.name.startswith(prefix):
                matches.append((f"/{command.name}", start, command.description))
            for alias in command.aliases:
                if alias.startswith(prefix) and not alias.startswith("?"):
                    matches.append(
                        (f"/{alias}", start, f"别名 → /{command.name}")
                    )
        return matches

    raw_cmd, _, rest = stripped.partition(" ")
    cmd_key = raw_cmd[1:].lower() if raw_cmd.startswith("/") else raw_cmd.lower()
    command = COMMAND_MAP.get(cmd_key)
    cmd_name = command.name if command is not None else cmd_key

    trailing_space = rest.endswith(" ")
    tokens = rest.split()
    if trailing_space:
        current = ""
        prev = tokens[-1] if tokens else ""
    else:
        current = tokens[-1] if tokens else ""
        prev = tokens[-2] if len(tokens) >= 2 else ""

    start = -len(current) if current else 0

    if prev == "--for" and cmd_name == "validate":
        return [
            (mode, start, desc)
            for mode, desc in _VALIDATE_MODES
            if mode.startswith(current.lower())
        ]

    if prev == "--decision" and cmd_name == "accept":
        return [
            (decision, start, desc)
            for decision, desc in _ACCEPT_DECISIONS
            if decision.lower().startswith(current.lower())
        ]

    if prev in {"--layers", "--add-layers"} and cmd_name in {"create", "attach", "reinstall"}:
        if "," in current:
            head, tail = current.rsplit(",", 1)
            used = set(head.split(","))
            tail_start = -len(tail) if tail else 0
            return [
                (layer_id, tail_start, desc)
                for layer_id, desc in layer_ids
                if layer_id not in used and layer_id.startswith(tail.lower())
            ]
        return [
            (layer_id, start, desc)
            for layer_id, desc in layer_ids
            if layer_id.startswith(current.lower())
        ]

    if cmd_name == "profile" and (len(tokens) == 0 or (len(tokens) == 1 and not trailing_space)):
        if not current.startswith("-"):
            return [
                (sub, start, desc)
                for sub, desc in _PROFILE_SUBCOMMANDS
                if sub.startswith(current.lower())
            ]

    if current.startswith("-"):
        flags = _COMMAND_FLAGS.get(cmd_name, ())
        return [
            (flag, start, desc)
            for flag, desc in flags
            if flag.startswith(current.lower())
        ]

    if cmd_name in {"stage", "validate", "approve", "verify", "accept"}:
        tasks_dir = working_dir / "AgentContext" / "Tasks"
        if not current and tasks_dir.is_dir():
            # Empty current token: pure insertion (start_position=0) so command prefix stays intact.
            task_matches = [
                (cand, 0, meta)
                for cand, _start, meta in _path_candidates(
                    "AgentContext/Tasks/", working_dir, dirs_only=True
                )
            ]
            if task_matches:
                return task_matches
        return _path_candidates(current, working_dir, dirs_only=(prev not in {"--files", "--from-list"}))

    if prev in {"--from", "--to", "--backup-to"}:
        return _path_candidates(current, working_dir, dirs_only=(prev == "--from"))

    if cmd_name in {
        "project",
        "create",
        "attach",
        "sync",
        "reinstall",
        "backup",
        "remove",
        "status",
        "doctor",
        "new-task",
    }:
        return _path_candidates(current, working_dir, dirs_only=True)

    return []


class WorkflowRepl:
    """Interactive command shell modeled on Vanitas-AGENT's clean REPL pattern."""

    def __init__(
        self,
        *,
        kit_root: Path,
        palette: Palette,
        dispatch_fn: Callable[[list[str], bool], int],
        wizard_fn: Callable[[Path | None, str | None], int],
        available_layers: tuple[tuple[str, str], ...] = _BUILTIN_LAYERS,
        initial_project: Path | None = None,
    ) -> None:
        self.kit_root = kit_root.resolve()
        self.palette = palette
        self._dispatch = dispatch_fn
        self._wizard = wizard_fn
        self._layers = available_layers
        self.project: Path | None = initial_project
        if self.project is None:
            cwd = Path.cwd().resolve()
            if (cwd / PROFILE_PATH).is_file():
                self.project = cwd
        self._recent_project: Path | None = self.project
        self._prompt_session = None
        self._prompt_ready = False
        self._ansi_formatter = None

    def remember_project(self, path: Path | None) -> None:
        if path is not None and path.is_dir():
            self._recent_project = path.resolve()

    def _wizard_default_project(self) -> Path | None:
        return self.project or self._recent_project

    def _active_dir(self) -> Path:
        return self.project if self.project is not None else Path.cwd().resolve()

    def _prompt_text(self) -> str:
        label = "workflow"
        if self.project is not None:
            label = f"workflow({self.project.name})"
        return f"{self.palette.accent(label)} {self.palette.info(SYMBOLS['prompt'])} "

    def _read_line(self, prompt: str) -> str:
        try:
            interactive = bool(sys.stdin.isatty())
        except (AttributeError, OSError, ValueError):
            interactive = False
        session = self._get_prompt_session() if interactive else None
        if session is not None:
            formatter = self._ansi_formatter
            formatted = formatter(prompt) if formatter is not None else strip_ansi(prompt)
            return session.prompt(formatted)
        plain = strip_ansi(prompt)
        try:
            sys.stderr.write(plain)
            sys.stderr.flush()
        except (AttributeError, OSError, ValueError):
            pass
        return input()

    def _get_prompt_session(self):
        if self._prompt_ready:
            return self._prompt_session
        self._prompt_ready = True
        try:
            from prompt_toolkit import PromptSession
            from prompt_toolkit.completion import Completer, Completion
            from prompt_toolkit.formatted_text import ANSI
            from prompt_toolkit.history import InMemoryHistory
        except ImportError:
            return None

        repl_ref = self

        class _ReplCompleter(Completer):
            def get_completions(self, document, complete_event):
                for text, start, meta in completion_candidates(
                    document.text_before_cursor,
                    base_dir=repl_ref._active_dir(),
                    layer_ids=repl_ref._layers,
                ):
                    yield Completion(text, start_position=start, display_meta=meta)

        try:
            self._prompt_session = PromptSession(
                history=InMemoryHistory(),
                completer=_ReplCompleter(),
                complete_while_typing=True,
            )
            self._ansi_formatter = ANSI
        except (OSError, ValueError):
            self._prompt_session = None
        return self._prompt_session

    def _print_banner(self) -> None:
        target = str(self.project) if self.project is not None else str(Path.cwd().resolve())
        print(self.palette.bold(f"workflow-cli {KIT_VERSION}") + " " + self.palette.meta(target))
        print(self.palette.muted("[/] 命令  [Tab] 补全  [/help] 帮助  [/quit] 退出"))

    def run(self) -> int:
        self._print_banner()
        while True:
            try:
                line = self._read_line(self._prompt_text())
            except KeyboardInterrupt:
                print()
                continue
            except EOFError:
                print()
                break
            text = line.strip()
            if not text:
                continue
            if not self._handle_line(text):
                break
        return 0

    def _resolve_task_or_project_args(self, cmd_name: str, args: list[str]) -> list[str]:
        if cmd_name in {
            "status",
            "doctor",
            "sync",
            "attach",
            "reinstall",
            "backup",
            "remove",
            "new-task",
        }:
            has_positional = any(not token.startswith("-") for token in args)
            if not has_positional and self.project is not None:
                return [str(self.project), *args]
            return args
        if cmd_name in {"stage", "validate", "approve", "verify", "accept"} and self.project is not None:
            resolved: list[str] = []
            replaced = False
            for token in args:
                if not replaced and not token.startswith("-"):
                    candidate = Path(token)
                    if not candidate.is_absolute() and not candidate.exists():
                        project_candidate = self.project / candidate
                        if project_candidate.exists() or cmd_name == "stage":
                            token = str(project_candidate)
                    replaced = True
                resolved.append(token)
            return resolved
        return args

    def _handle_line(self, text: str) -> bool:
        if text == "/":
            print(render_help(self.palette))
            return True
        if text == "?":
            print(render_help(self.palette))
            return True
        try:
            tokens = _split_command_line(text)
        except ValueError as exc:
            print(self.palette.warn(f"输入语法有误：{exc}"))
            return True
        if not tokens:
            return True

        head = tokens[0]
        rest = tokens[1:]
        raw_name = head[1:] if head.startswith("/") else head
        if rest and rest[0] == "?":
            hints = completion_candidates(
                f"/{raw_name} ",
                base_dir=self._active_dir(),
                layer_ids=self._layers,
            )
            if hints:
                for cand, _pos, desc in hints:
                    print(f"  {cand:<24}{self.palette.muted(desc)}")
            else:
                print(self.palette.hint(f"无更多参数提示，输入 /help 查看命令"))
            return True

        command = COMMAND_MAP.get(raw_name.lower())
        if command is None:
            matches = [
                f"/{cmd.name}"
                for cmd in COMMANDS
                if cmd.name.startswith(raw_name.lower())
            ]
            hint = f"；相近：{', '.join(matches)}" if matches else ""
            print(self.palette.hint(f"未知命令 /{raw_name}，输入 /help 查看全部{hint}"))
            return True

        name = command.name
        if name == "help":
            print(render_help(self.palette))
            return True
        if name == "quit":
            return False
        if name == "clear":
            if os.name == "nt":
                os.system("cls")
            else:
                sys.stdout.write("\x1b[2J\x1b[H")
                sys.stdout.flush()
            return True
        if name == "project":
            self._cmd_project(rest)
            return True
        if name == "wizard":
            self._wizard(self._wizard_default_project(), None)
            return True
        if name in {"create", "attach", "sync", "reinstall", "backup", "remove"} and not rest:
            self._wizard(self._wizard_default_project(), name)
            return True

        resolved_args = self._resolve_task_or_project_args(name, rest)
        argv = [name, *resolved_args]
        rc = self._dispatch(argv, True)
        if rc == 0 and name in {
            "create",
            "attach",
            "sync",
            "reinstall",
            "backup",
            "status",
            "doctor",
            "new-task",
        }:
            first_pos = next((t for t in resolved_args if not t.startswith("-")), None)
            if first_pos is not None:
                cand = Path(first_pos).expanduser()
                if not cand.is_absolute():
                    cand = (self._active_dir() / cand).resolve()
                self.remember_project(cand)
        return True

    def _cmd_project(self, rest: list[str]) -> None:
        if not rest:
            print(self.palette.meta(f"当前目录：{self._active_dir()}"))
            return
        raw = rest[0]
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            candidate = (self._active_dir() / candidate).resolve()
        else:
            candidate = candidate.resolve()
        if not candidate.is_dir():
            print(self.palette.err(f"目录不存在：{candidate}"))
            return
        self.project = candidate
        self._recent_project = candidate
        print(self.palette.ok(f"已绑定项目：{self.project}"))
