"""Interactive REPL with unified domain/action completion, live parameter toolbar, and stdlib fallback."""

from __future__ import annotations

import os
import shlex
import sys
from pathlib import Path
from typing import Callable

from . import KIT_VERSION
from .command_specs import (
    COMMAND_SPEC_MAP,
    DOMAIN_ACTION_MAP,
    DOMAIN_SUMMARIES,
    LEGACY_TO_CANONICAL,
    OptionSpec,
    find_command_spec,
    find_option_spec,
    format_toolbar_hint,
    render_command_card,
    resolve_tokens_to_spec,
)
from .commands import COMMANDS, COMMAND_MAP, render_help
from .lockfile import PROFILE_PATH
from .task_id import list_project_tasks
from .ui import SYMBOLS, Palette, strip_ansi

BUILTIN_LAYERS: tuple[tuple[str, str], ...] = (
    ("core", "通用工作流治理内核"),
    ("generic", "通用代码仓规则"),
    ("python", "Python 项目规则"),
    ("python-starter", "Python 示例项目（仅 create）"),
    ("node-web", "Node/TS/React/Vite 前端与全栈规则"),
    ("unity2d", "Unity 2D 规则"),
    ("unity2d-starter", "Unity 2D 引导工程（仅 create）"),
)
_BUILTIN_LAYERS = BUILTIN_LAYERS

_PROJECT_ACTIONS = {s.action for s in DOMAIN_ACTION_MAP["project"]}
_WIZARD_ACTIONS = {"create", "attach", "sync", "reinstall", "backup", "remove"}


def _split_command_line(text: str) -> list[str]:
    if os.name != "nt":
        return shlex.split(text)
    tokens = shlex.split(text, posix=False)
    cleaned: list[str] = []
    for token in tokens:
        if len(token) >= 2 and token[0] == token[-1] and token[0] in {"'", '"'}:
            cleaned.append(token[1:-1])
        else:
            cleaned.append(token)
    return cleaned


def _split_partial_path(raw: str) -> tuple[str, str, str]:
    quote = ""
    if raw.startswith(('"', "'")):
        quote = raw[0]
        raw = raw[1:]
    slash_idx = max(raw.rfind("/"), raw.rfind("\\"))
    if slash_idx >= 0:
        return quote, raw[: slash_idx + 1], raw[slash_idx + 1 :]
    return quote, "", raw


def _path_candidates(
    current: str,
    base_dir: Path,
    *,
    dirs_only: bool = False,
) -> list[tuple[str, int, str]]:
    quote, head_prefix, prefix = _split_partial_path(current)
    start = -len(current) if current else 0

    if not head_prefix:
        directory = base_dir
    else:
        raw_dir = Path(head_prefix).expanduser()
        directory = raw_dir if raw_dir.is_absolute() else (base_dir / raw_dir)

    if not directory.is_dir():
        return []

    results: list[tuple[str, int, str]] = []
    try:
        entries = sorted(directory.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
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


def _task_id_candidates(current: str, base_dir: Path) -> list[tuple[str, int, str]]:
    start = -len(current) if current else 0
    tasks = list_project_tasks(base_dir)
    matches: list[tuple[str, int, str]] = []
    for item in tasks:
        tid = item["task_id"]
        if not current or tid.lower().startswith(current.lower()):
            meta = f"[{item['level']}/{item['status']}] {item['title']}"
            matches.append((tid, start, meta))
    return matches


def _option_flag_candidates(
    options: tuple[OptionSpec, ...],
    current: str,
    start: int,
) -> list[tuple[str, int, str]]:
    results: list[tuple[str, int, str]] = []
    seen: set[str] = set()
    for opt in options:
        for flag in opt.flags:
            if flag in seen:
                continue
            if flag.startswith(current.lower()):
                seen.add(flag)
                tag = "[必填] " if opt.required else ""
                results.append((flag, start, f"{tag}{opt.summary}"))
    return results


def completion_candidates(
    text: str,
    *,
    base_dir: Path | None = None,
    layer_ids: tuple[tuple[str, str], ...] = BUILTIN_LAYERS,
) -> list[tuple[str, int, str]]:
    """Return (text, start_position, description) tuples for interactive completion."""
    working_dir = (base_dir or Path.cwd()).resolve()
    stripped = text.lstrip()
    leading_ws = len(text) - len(stripped)
    if leading_ws > 0 and not stripped:
        return []

    # 1. Root command completion (`/`)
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
                    matches.append((f"/{alias}", start, f"别名 → /{command.name}"))
        return matches

    trailing_space = text.endswith(" ")
    tokens = stripped.split()
    head = tokens[0].lstrip("/").lower()

    # 2. `/help <domain> [action]` completion
    if head == "help":
        sub_tokens = tokens[1:]
        cur = "" if trailing_space else (sub_tokens[-1] if sub_tokens else "")
        start = -len(cur) if cur else 0
        if len(sub_tokens) == 0 or (len(sub_tokens) == 1 and not trailing_space):
            out: list[tuple[str, int, str]] = []
            for dom, desc in DOMAIN_SUMMARIES.items():
                if dom.startswith(cur.lower()):
                    out.append((dom, start, desc))
            return out
        dom = sub_tokens[0].lower()
        if dom in DOMAIN_ACTION_MAP and (len(sub_tokens) == 1 or (len(sub_tokens) == 2 and not trailing_space)):
            return [
                (spec.action, start, spec.summary)
                for spec in DOMAIN_ACTION_MAP[dom]
                if spec.action.startswith(cur.lower())
            ]
        return []

    # 3. Domain subcommand completion (`project <action>`, `task <action>`, `profile <action>`)
    if head in DOMAIN_SUMMARIES:
        if len(tokens) == 1 or (len(tokens) == 2 and not trailing_space):
            cur = "" if trailing_space else tokens[1]
            start = -len(cur) if cur else 0
            if cur.startswith((".", "/", "\\", "~")) or os.sep in cur:
                if head == "project":
                    return _path_candidates(cur, working_dir, dirs_only=True)
                return []
            action_cands = [
                (spec.action, start, spec.summary)
                for spec in DOMAIN_ACTION_MAP[head]
                if spec.action.startswith(cur.lower())
            ]
            if head == "project" and (not cur or not action_cands):
                dir_cands = _path_candidates(cur, working_dir, dirs_only=True)
                return [*action_cands, *dir_cands]
            return action_cands

    spec, _, rest = resolve_tokens_to_spec(tokens)
    if spec is None:
        if head == "project":
            cur = "" if trailing_space else (tokens[-1] if len(tokens) > 1 else "")
            return _path_candidates(cur, working_dir, dirs_only=True)
        return []

    if trailing_space:
        current = ""
        prev = rest[-1] if rest else ""
    else:
        current = rest[-1] if rest else ""
        prev = rest[-2] if len(rest) >= 2 else ""

    start = -len(current) if current else 0

    # 4. Option value completion (choices, layers, paths)
    if prev.startswith("-"):
        opt = find_option_spec(spec, prev)
        if opt is not None and opt.takes_value:
            if opt.value_kind == "layers":
                if "," in current:
                    head_layer, tail = current.rsplit(",", 1)
                    used = set(head_layer.split(","))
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
            if opt.choices:
                return [
                    (c.value, start, c.summary)
                    for c in opt.choices
                    if c.value.lower().startswith(current.lower())
                ]
            if opt.value_kind in {"dir", "path"}:
                return _path_candidates(
                    current,
                    working_dir,
                    dirs_only=(opt.value_kind == "dir"),
                )
            return []

    # 5. Option flag completion (`-` / `--`)
    if current.startswith("-"):
        return _option_flag_candidates(spec.options, current, start)

    # 6. Multi-value file option completion (`--files a b`)
    if "--files" in rest and spec.canonical_name == "task stage":
        last_flag = next((tok for tok in reversed(rest[:-1] if not trailing_space else rest) if tok.startswith("-")), "")
        if last_flag in {"--files", "--advisors"}:
            return _path_candidates(current, working_dir, dirs_only=False)

    # 7. Positional argument completion (`<task>` vs `<path>`)
    if spec.positionals:
        primary_pos = spec.positionals[0]
        if primary_pos.value_kind == "task":
            id_cands = _task_id_candidates(current, working_dir)
            if "/" in current or "\\" in current:
                return _path_candidates(current, working_dir, dirs_only=True)
            path_cands = _path_candidates(
                current or "AgentContext/Tasks/",
                working_dir,
                dirs_only=True,
            )
            if not current:
                # Merge short IDs first, then directory paths (preserving start=0 for empty token).
                dir_only = [(cand, 0, meta) for cand, _s, meta in path_cands]
                seen_text = {c[0] for c in id_cands}
                merged = list(id_cands)
                for cand, st, meta in dir_only:
                    if cand not in seen_text:
                        merged.append((cand, st, meta))
                return merged
            return [*id_cands, *_path_candidates(current, working_dir, dirs_only=True)]
        if primary_pos.value_kind == "dir":
            return _path_candidates(current, working_dir, dirs_only=True)

    return []


class WorkflowRepl:
    """Interactive command shell with unified domain/action grammar and live parameter hints."""

    def __init__(
        self,
        *,
        kit_root: Path,
        palette: Palette,
        dispatch_fn: Callable[[list[str], bool], int],
        wizard_fn: Callable[[Path | None, str | None], int],
        available_layers: tuple[tuple[str, str], ...] = BUILTIN_LAYERS,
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
            if (cwd / PROFILE_PATH).is_file() or (cwd / "AgentContext").is_dir():
                self.project = cwd
        self._recent_project: Path | None = self.project
        self._prompt_session = None
        self._ansi_formatter = None
        self._get_app = None

    def remember_project(self, path: Path) -> None:
        resolved = path.expanduser().resolve()
        if resolved.is_dir():
            self._recent_project = resolved

    def _active_dir(self) -> Path:
        return self.project or Path.cwd().resolve()

    def _wizard_default_project(self) -> Path | None:
        return self.project or self._recent_project

    def _prompt_text(self) -> str:
        if self.project is not None:
            label = f"workflow({self.project.name})>"
        else:
            label = "workflow>"
        return f"{self.palette.info(label)} "

    def _toolbar_text(self):
        text = ""
        if self._get_app is not None:
            try:
                app = self._get_app()
                text = app.current_buffer.document.text_before_cursor
            except Exception:
                text = ""
        hint = format_toolbar_hint(text)
        styled = self.palette.muted(f" {hint} ")
        if self._ansi_formatter is not None:
            return self._ansi_formatter(styled)
        return strip_ansi(styled)

    def _build_prompt_session(self):
        if self._prompt_session is not None:
            return self._prompt_session
        try:
            if not (sys.stdin.isatty() and sys.stdout.isatty()):
                return None
        except (AttributeError, OSError, ValueError):
            return None
        try:
            from prompt_toolkit import PromptSession
            from prompt_toolkit.application import get_app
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
            self._get_app = get_app
            self._ansi_formatter = ANSI
            self._prompt_session = PromptSession(
                history=InMemoryHistory(),
                completer=_ReplCompleter(),
                complete_while_typing=True,
                bottom_toolbar=self._toolbar_text,
            )
        except (OSError, ValueError):
            self._prompt_session = None
        return self._prompt_session

    def _read_line(self, prompt_text: str) -> str:
        session = self._build_prompt_session()
        if session is not None and self._ansi_formatter is not None:
            return session.prompt(self._ansi_formatter(prompt_text))
        return input(strip_ansi(prompt_text))

    def _print_banner(self) -> None:
        target = str(self.project) if self.project is not None else str(Path.cwd().resolve())
        print(self.palette.bold(f"workflow-cli {KIT_VERSION}") + " " + self.palette.meta(target))
        print(
            self.palette.muted(
                "[/] 命令  [Tab] 补全  [Space] 实时参数提示  [<命令> ?] 参数卡  [/help] 手册  [/quit] 退出"
            )
        )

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

    def _resolve_task_or_project_args(
        self,
        domain: str,
        action: str,
        args: list[str],
    ) -> list[str]:
        if self.project is None:
            return args
        if (domain == "project" and action in {
            "status",
            "doctor",
            "sync",
            "attach",
            "reinstall",
            "backup",
            "remove",
        }) or (domain == "task" and action in {"new", "list"}):
            has_positional = any(not token.startswith("-") for token in args)
            if not has_positional:
                return [str(self.project), *args]
            return args
        if domain == "task" and action in {"rm", "stage", "validate", "approve", "verify", "accept"}:
            has_proj_flag = any(
                tok == "-p" or tok == "--project" or tok.startswith("--project=")
                for tok in args
            )
            if not has_proj_flag:
                return [*args, "--project", str(self.project)]
        return args

    def _handle_line(self, text: str) -> bool:
        if text in {"/", "?"}:
            print(render_help(self.palette))
            return True
        try:
            tokens = _split_command_line(text)
        except ValueError as exc:
            print(self.palette.warn(f"输入语法有误：{exc}"))
            return True
        if not tokens:
            return True

        # Trigger inline parameter meaning card when trailing token is `?` (e.g. `/task approve ?` or `/validate ?`)
        if len(tokens) >= 2 and tokens[-1] == "?":
            spec, domain_only, _ = resolve_tokens_to_spec(tokens[:-1])
            if spec is not None:
                print(render_command_card(spec, self.palette, in_repl=True))
                return True
            if domain_only in DOMAIN_SUMMARIES:
                print(render_help(self.palette, topic=domain_only))
                return True
            print(self.palette.hint("未识别命令前缀，输入 /help 查看全部命令"))
            return True

        head = tokens[0]
        rest = tokens[1:]
        raw_name = head[1:] if head.startswith("/") else head
        cmd_lower = raw_name.lower()

        if cmd_lower in {"help", "?"}:
            print(render_help(self.palette, topic=" ".join(rest) if rest else None))
            return True
        if cmd_lower in {"quit", "exit", "q"}:
            return False
        if cmd_lower in {"clear", "cls"}:
            if os.name == "nt":
                os.system("cls")
            else:
                sys.stdout.write("\x1b[2J\x1b[H")
                sys.stdout.flush()
            return True
        if cmd_lower == "wizard":
            self._wizard(self._wizard_default_project(), None)
            return True

        # Distinguish `/project <dir>` (session bind) vs `/project <action>` (project subcommand)
        if cmd_lower == "project":
            if not rest or rest[0].lower() not in _PROJECT_ACTIONS:
                self._cmd_project(rest)
                return True
            action = rest[0].lower()
            action_args = rest[1:]
            if action in _WIZARD_ACTIONS and not action_args:
                self._wizard(self._wizard_default_project(), action)
                return True
            resolved_args = self._resolve_task_or_project_args("project", action, action_args)
            rc = self._dispatch(["project", action, *resolved_args], True)
            if rc == 0 and action != "remove":
                self._remember_project_from_args(resolved_args)
            return True

        # Canonical two-tier `<domain> <action>` (`task` / `profile`)
        if cmd_lower in {"task", "profile"}:
            if not rest:
                print(render_help(self.palette, topic=cmd_lower))
                return True
            action = rest[0].lower()
            spec = find_command_spec(cmd_lower, action)
            if spec is None:
                available = ", ".join(s.action for s in DOMAIN_ACTION_MAP[cmd_lower])
                print(self.palette.hint(f"/{cmd_lower} 未知动作 {action}；可用：{available}"))
                return True
            action_args = rest[1:]
            resolved_args = self._resolve_task_or_project_args(cmd_lower, spec.action, action_args)
            rc = self._dispatch([cmd_lower, action, *resolved_args], True)
            if rc == 0 and cmd_lower == "task" and spec.action == "new":
                self._remember_project_from_args(resolved_args)
            return True

        # Legacy flat command / top-level shortcut (`status`, `doctor`, `stage`, `validate`, `new-task`, ...)
        command = COMMAND_MAP.get(cmd_lower)
        if command is None:
            all_names = [cmd.name for cmd in COMMANDS] + list(LEGACY_TO_CANONICAL.keys())
            matches = sorted({f"/{name}" for name in all_names if name.startswith(cmd_lower)})
            hint = f"；相近：{', '.join(matches[:6])}" if matches else ""
            print(self.palette.hint(f"未知命令 /{raw_name}，输入 /help 查看全部{hint}"))
            return True

        name = command.name
        if name in _WIZARD_ACTIONS and not rest:
            self._wizard(self._wizard_default_project(), name)
            return True

        canon = LEGACY_TO_CANONICAL.get(name)
        if canon is not None:
            resolved_args = self._resolve_task_or_project_args(canon[0], canon[1], rest)
        else:
            resolved_args = rest
        argv = [name, *resolved_args]
        rc = self._dispatch(argv, True)
        if rc == 0 and canon in {
            ("project", "create"),
            ("project", "attach"),
            ("project", "sync"),
            ("project", "reinstall"),
            ("project", "backup"),
            ("project", "status"),
            ("project", "doctor"),
            ("task", "new"),
        }:
            self._remember_project_from_args(resolved_args)
        return True

    def _remember_project_from_args(self, args: list[str]) -> None:
        first_pos = next((t for t in args if not t.startswith("-")), None)
        if first_pos is not None:
            cand = Path(first_pos).expanduser()
            if not cand.is_absolute():
                cand = (self._active_dir() / cand).resolve()
            self.remember_project(cand)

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
