"""Unified CLI and minimal wizard dispatcher for Agent Workflow Kit v5.0."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

from . import KIT_VERSION, PROFILE_SCHEMA_VERSION, WORKFLOW_VERSION
from .assembly import assemble_project, write_conflict_report
from .command_specs import (
    COMMAND_SPEC_MAP,
    DOMAIN_ACTION_MAP,
    DOMAIN_SUMMARIES,
    CommandSpec,
    render_command_card,
)
from .errors import DoctorError, UsageError, WorkflowError
from .lifecycle import (
    backup_workflow,
    collect_workflow_artifacts,
    read_reinstall_seed,
    reinstall_workflow,
    remaining_legacy_files,
    remaining_v4_legacy_files,
    remove_workflow,
)
from .lockfile import PROFILE_PATH, legacy_context_error, read_lock, read_profile
from .merge import git_worktree_dirty, has_git_lfs
from .profile import discover_profiles, expand_layers, load_profile
from .repl import BUILTIN_LAYERS, WorkflowRepl
from .signoff import (
    add_accept_arguments,
    add_approve_arguments,
    run_accept_args,
    run_approve_args,
)
from .stage_context import add_stage_arguments, run_stage_args
from .status import doctor_project, project_status
from .task_delete import add_delete_task_arguments, run_delete_task_args
from .task_new import (
    add_new_task_arguments,
    add_task_list_arguments,
    run_new_task_args,
    run_task_list_args,
)
from .ui import Palette, resolve_enabled
from .validate_handover import add_validate_arguments, run_validate_args
from .verify import add_verify_arguments, run_verify_args


def _render_domain_help(domain: str, palette: Palette) -> str:
    summary = DOMAIN_SUMMARIES.get(domain, "")
    lines = [
        f"{palette.bold(f'workflow-cli {domain}')} — {summary}",
        f"{palette.meta('用法:')} workflow-cli {domain} <动作> [目标] [选项]",
        "",
        palette.meta("可用动作:"),
    ]
    for spec in DOMAIN_ACTION_MAP.get(domain, ()):
        pos = " ".join(p.metavar for p in spec.positionals)
        sig = f"{spec.action} {pos}".strip()
        lines.append(f"  {palette.info(f'{sig:<28}')} {spec.summary}")
    lines.append("")
    lines.append(palette.muted(f"查看子命令参数明细：workflow-cli {domain} <动作> --help"))
    return "\n".join(lines) + "\n"


def _render_root_help(palette: Palette) -> str:
    lines = [
        f"{palette.bold('workflow-cli.py')} ({KIT_VERSION} / {WORKFLOW_VERSION}) — 统一项目与任务治理工具",
        f"{palette.meta('用法:')} workflow-cli <域> <动作> [目标] [选项]  （无参数进入交互 REPL）",
    ]
    for domain in ("project", "task", "profile"):
        lines.append("")
        lines.append(f"{palette.meta(f'[{domain}]')} {DOMAIN_SUMMARIES[domain]}")
        for spec in DOMAIN_ACTION_MAP.get(domain, ()):
            pos = " ".join(p.metavar for p in spec.positionals)
            cmd_str = f"{domain} {spec.action} {pos}".strip()
            lines.append(f"  {palette.info(f'{cmd_str:<32}')} {spec.summary}")
    lines.extend(
        [
            "",
            palette.meta("高频快捷入口 & 兼容支持:"),
            f"  {palette.info('status / doctor [path]'.ljust(32))} 等价于 project status / project doctor",
            f"  {palette.muted('兼容旧平铺命令'.ljust(26))} create, attach, sync, new-task, rm-task, stage, validate, approve, verify, accept",
            "",
            palette.muted("查看单条命令完整参数含义：workflow-cli <域> <动作> --help"),
        ]
    )
    return "\n".join(lines) + "\n"


class _CliParser(argparse.ArgumentParser):
    """Raise UsageError with structured Chinese parameter hints on invalid arguments."""

    def __init__(
        self,
        *args: Any,
        command_spec: CommandSpec | None = None,
        domain_name: str | None = None,
        is_root: bool = False,
        **kwargs: Any,
    ) -> None:
        self.command_spec = command_spec
        self.domain_name = domain_name
        self.is_root = is_root
        super().__init__(*args, **kwargs)

    def format_help(self) -> str:
        pal = _make_palette()
        if self.command_spec is not None:
            return render_command_card(self.command_spec, pal) + "\n"
        if self.domain_name is not None:
            return _render_domain_help(self.domain_name, pal)
        if self.is_root:
            return _render_root_help(pal)
        return super().format_help()

    def error(self, message: str) -> None:  # type: ignore[override]
        pal = _make_palette()
        hint: str | None = None
        if self.command_spec is not None:
            flag_match = re.search(r"(--?[A-Za-z0-9-]+)", message)
            highlight = flag_match.group(1) if flag_match else None
            hint = render_command_card(self.command_spec, pal, highlight_flag=highlight)
        elif self.domain_name is not None:
            hint = _render_domain_help(self.domain_name, pal).rstrip()
        elif self.is_root:
            hint = _render_root_help(pal).rstrip()
        raise UsageError(message, hint=hint)


def _kit_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _make_palette() -> Palette:
    enabled = resolve_enabled("auto", sys.stdout) and resolve_enabled("auto", sys.stderr)
    return Palette(enabled=enabled)


def _split_layers(values: list[str] | None) -> list[str]:
    if not values:
        return []
    result: list[str] = []
    for value in values:
        result.extend(part.strip() for part in value.split(",") if part.strip())
    return result


def _parse_variables(values: list[str] | None) -> dict[str, str]:
    result: dict[str, str] = {}
    for item in values or []:
        if "=" not in item:
            raise UsageError(f"--variable 需要 key=value，收到：{item}")
        key, value = item.split("=", 1)
        key = key.strip()
        if not key or not key.replace("_", "").isalnum():
            raise UsageError(f"变量名无效：{key!r}")
        result[key] = value
    return result


def _emit(
    payload: dict[str, Any],
    as_json: bool,
    palette: Palette | None = None,
    *,
    brief: bool = False,
) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    pal = palette or Palette(enabled=False)
    if payload.get("profiles"):
        for profile in payload["profiles"]:
            req = f" ({','.join(profile['requires'])})" if profile["requires"] else ""
            print(f"  {pal.info(profile['id'])}@{profile['version']:<8} {profile['display_name']}{req}")
        return
    if "counts" in payload:
        layers_str = ", ".join(payload.get("layer_versions", payload["layers"]))
        state_fn = pal.ok if payload["status"] == "ok" else pal.warn
        print(state_fn(f"{payload['project_name']} · {layers_str}"))
        counts = payload["counts"]
        print(
            pal.meta(
                f"托管 clean={counts['clean']} modified={counts['modified']} "
                f"missing={counts['missing']} invalid={counts['invalid']}"
            )
        )
        seeded = payload.get("seeded_counts")
        if seeded and sum(seeded.values()) > 0:
            print(
                pal.meta(
                    f"模板 clean={seeded['clean']} customized={seeded['customized']} missing={seeded['missing']}"
                )
            )
        for item in payload["files"]:
            if item["state"] != "clean":
                print(f"  {item['state']}: {item['path']}")
        return
    if "errors" in payload:
        status = payload["status"].upper()
        printer = pal.ok if status == "OK" else (pal.warn if status == "WARN" else pal.err)
        print(printer(f"doctor {status}"))
        for error in payload["errors"]:
            print("  " + pal.err(error))
        for warning in payload["warnings"]:
            print("  " + pal.warn(warning))
        return
    if payload.get("status") in {"ok", "dry-run", "blocked", "error"}:
        status = payload["status"]
        layers_str = ", ".join(
            item.get("label", item.get("id", "")) for item in payload.get("layers", [])
        )
        project_label = (
            payload.get("project_name")
            or payload.get("project")
            or (Path(payload["project_root"]).name if payload.get("project_root") else "workflow")
        )
        title = f"{project_label} · {status}"
        if layers_str:
            title += f" · {layers_str}"
        printer = pal.ok if status in {"ok", "dry-run"} else pal.err
        print(printer(title))
        if payload.get("git_track_workflow") is False:
            print(pal.meta("Git 忽略工作流文件（.gitignore）"))
        if payload.get("git_lfs") is True:
            print(pal.meta("Git LFS：已启用（.gitattributes）"))
        if "file_count" in payload and payload.get("backup_path"):
            print(pal.meta(f"备份路径：{payload['backup_path']}（{payload['file_count']} 个文件）"))
            if payload.get("dry_run"):
                for path in payload.get("files") or []:
                    print(f"  + {path}")
        elif payload.get("backup_path"):
            print(pal.meta(f"已备份至：{payload['backup_path']}"))
        additions = payload.get("additions") or []
        updates = payload.get("updates") or []
        removals = payload.get("removals") or []
        if brief and (additions or updates or removals):
            summary = []
            if additions:
                summary.append(f"+{len(additions)}")
            if updates:
                summary.append(f"~{len(updates)}")
            if removals:
                summary.append(f"-{len(removals)}")
            print(pal.meta("已应用：" + "  ".join(summary)))
        elif additions or updates or removals:
            for path in additions:
                print(f"  + {path}")
            for path in updates:
                print(f"  ~ {path}")
            for path in removals:
                print(f"  - {path}")
        elif payload.get("changes"):
            for path in payload["changes"]:
                print(f"  ~ {path}")
        elif (
            status in {"ok", "dry-run"}
            and not payload.get("seeded_updates")
            and "file_count" not in payload
            and not payload.get("preserved")
        ):
            print(pal.meta("已是最新"))
        if payload.get("preserved"):
            print(pal.meta(f"保留 {len(payload['preserved'])} 个上下文文件"))
        if payload.get("legacy_preserved"):
            print(
                pal.warn(
                    f"旧版 AI_Context/ 仍有 {len(payload['legacy_preserved'])} 个自定义文件已保留，请按需迁移"
                )
            )
        if payload.get("v4_migrated_legacy"):
            print(
                pal.warn(
                    f"旧版 v4 自定义文档已移入 AgentContext/Workflow/LegacyV4/（{len(payload['v4_migrated_legacy'])} 个），"
                    "请按 docs/MigrationV4ToV5.md 回填至 AgentContext/Knowledge/ 后清理"
                )
            )
        if payload.get("skipped"):
            print(pal.meta(f"保留 {len(payload['skipped'])} 个已有文件"))
        if payload.get("seeded_updates"):
            print(pal.warn("模板可更新（加 --update-seeded）：" + ", ".join(payload["seeded_updates"])))
        if payload.get("seeded_diverged"):
            print(pal.meta("模板本地已改跳过：" + ", ".join(payload["seeded_diverged"])))
        if payload.get("diffs"):
            for diff_text in payload["diffs"].values():
                print(diff_text, end="" if diff_text.endswith("\n") else "\n")
        if payload.get("seeded_diffs"):
            for diff_text in payload["seeded_diffs"].values():
                print(diff_text, end="" if diff_text.endswith("\n") else "\n")
        if payload.get("dry_run"):
            print(pal.meta("DRY RUN 未写入"))
        for conflict in payload.get("conflicts", []):
            print("  " + pal.err(conflict))
        for item in payload.get("protected", []):
            print("  " + pal.warn(f"受保护变更：{item}"))
        return
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _detect_default_attach_layers(
    project: Path,
    extra_roots: tuple[Path, ...],
) -> list[str]:
    registry = discover_profiles(_kit_root(), extra_roots)
    layers = ["core", "generic"]
    for profile_id in ("python", "node-web", "unity2d"):
        profile = registry.profiles.get(profile_id)
        if profile is not None and profile.detects(project):
            layers.append(profile_id)
    return layers


def _is_unity_empty_project(project: Path) -> bool:
    return (
        (project / "Assets").is_dir()
        and (project / "ProjectSettings" / "ProjectVersion.txt").is_file()
        and (project / "Packages" / "manifest.json").is_file()
    )


def _assemble_command(
    args: argparse.Namespace,
    mode: str,
    palette: Palette,
) -> int:
    if args.json and not args.yes and not args.dry_run:
        raise UsageError("--json 装配输出必须配合 --yes 或 --dry-run")
    add_layers = _split_layers(getattr(args, "add_layers", None))
    if mode == "create" and add_layers:
        raise UsageError("--add-layers 仅可用于 attach")
    if add_layers and args.layers:
        raise UsageError("--layers 与 --add-layers 不能同时使用")

    project = Path(args.path).expanduser().resolve()
    if mode == "create" and project.exists():
        if not project.is_dir():
            raise UsageError(f"目标不是目录：{project}")
        if any(project.iterdir()) and not _is_unity_empty_project(project):
            raise UsageError(
                "create 目标必须不存在、为空目录，或已经是 Unity Hub 空项目"
            )
    if mode == "attach" and not project.is_dir():
        raise UsageError(f"项目目录不存在：{project}")

    extra_roots = tuple(Path(path).expanduser().resolve() for path in args.profile_root)
    old_lock = None
    old_profile = None
    if mode == "attach":
        if (legacy_msg := legacy_context_error(project)) is not None:
            raise UsageError(legacy_msg)
    if mode == "attach" and (project / PROFILE_PATH).is_file():
        old_profile = read_profile(project)
        old_lock = read_lock(project)

    layers = _split_layers(args.layers)
    if add_layers:
        if old_profile is None:
            raise UsageError("项目尚未装配，请直接用 --layers 执行 attach")
        registry = discover_profiles(_kit_root(), extra_roots)
        requested_new = expand_layers(add_layers, registry)
        create_only_added = [profile.id for profile in requested_new if profile.create_only]
        if create_only_added:
            raise UsageError(
                "--add-layers 不支持 create_only starter layer："
                + ", ".join(create_only_added)
            )
        combined = list(old_profile.layers)
        for layer_id in add_layers:
            if layer_id not in combined:
                combined.append(layer_id)
        layers = [profile.id for profile in expand_layers(combined, registry)]
    elif not layers:
        if old_profile is not None:
            layers = list(old_profile.layers)
        elif mode == "create":
            layers = ["core", "generic"]
        else:
            layers = _detect_default_attach_layers(project, extra_roots)

    if (
        old_lock is not None
        and old_lock.workflow_version == WORKFLOW_VERSION
        and old_profile is not None
    ):
        if not add_layers and tuple(layers) != tuple(old_profile.layers):
            raise UsageError(
                "已装配项目重复 attach 须保持相同 layers；追加层请用 `--add-layers`"
            )
        if args.name and args.name != old_profile.name:
            raise UsageError("已装配项目重复 attach 须保持相同项目名")
    if args.install_python_deps and shutil.which("uv") is None:
        raise UsageError("请求了 --install-python-deps，但找不到 uv")
    if args.git_init and shutil.which("git") is None:
        raise UsageError("请求了 --git-init，但找不到 git")

    parsed_variables = _parse_variables(args.variable)
    effective_variables = (
        {**old_profile.variables, **parsed_variables}
        if old_profile is not None
        else parsed_variables
    )
    git_track_workflow = (
        args.git_track_workflow
        if args.git_track_workflow is not None
        else (old_profile.git_track_workflow if old_profile is not None else True)
    )
    git_lfs = (
        args.git_lfs
        if args.git_lfs is not None
        else (old_profile.git_lfs if old_profile is not None else False)
    )

    result = assemble_project(
        kit_root=_kit_root(),
        project_root=project,
        layer_ids=layers,
        name=args.name or (old_profile.name if old_profile else None),
        variables=effective_variables,
        extra_profile_roots=extra_roots,
        mode=mode,
        dry_run=args.dry_run or not args.yes,
        accept_protected=args.accept_protected,
        allow_dirty=args.allow_dirty,
        git_track_workflow=git_track_workflow,
        git_lfs=git_lfs,
        old_lock=old_lock,
    )
    if result.status == "blocked":
        if not args.dry_run:
            report = write_conflict_report(result)
            result.conflicts.append(f"冲突报告：{report}")
        _emit(result.to_dict(), args.json, palette)
        return result.exit_code

    confirmed = not args.yes and not args.dry_run
    if confirmed:
        if not _confirm_changes(
            palette,
            additions=result.additions,
            updates=result.updates,
            removals=result.removals,
        ):
            print(palette.meta("已取消"))
            return 1
        result = assemble_project(
            kit_root=_kit_root(),
            project_root=project,
            layer_ids=layers,
            name=args.name or (old_profile.name if old_profile else None),
            variables=effective_variables,
            extra_profile_roots=extra_roots,
            mode=mode,
            dry_run=False,
            accept_protected=args.accept_protected,
            allow_dirty=args.allow_dirty,
            git_track_workflow=git_track_workflow,
            git_lfs=git_lfs,
            old_lock=old_lock,
        )

    if args.dry_run:
        _emit(result.to_dict(), args.json, palette)
        return 0

    if result.status != "ok":
        _emit(result.to_dict(), args.json, palette)
        return result.exit_code

    if args.git_init and not (project / ".git").exists():
        _run_checked(["git", "init", "-b", "main"], project)
    if args.install_python_deps and "python" in {item["id"] for item in result.layers}:
        uv = shutil.which("uv")
        assert uv is not None
        _run_checked([uv, "sync"], project)
    payload = result.to_dict()
    if git_lfs:
        payload["git_lfs_local_configured"] = _configure_git_lfs(
            project, palette, as_json=args.json
        )
    _emit(payload, args.json, palette, brief=confirmed)
    return 0


def _configure_git_lfs(project: Path, palette: Palette, *, as_json: bool) -> bool:
    if not (project / ".git").exists():
        print(
            palette.warn("项目尚未初始化 .git；已写入 .gitattributes，初始化后请运行 git lfs install --local"),
            file=sys.stderr,
        )
        return False
    if not has_git_lfs():
        print(
            palette.warn("未检测到 git-lfs；已写入 .gitattributes，安装后请运行 git lfs install --local"),
            file=sys.stderr,
        )
        return False
    _run_checked(["git", "lfs", "install", "--local"], project)
    if not as_json:
        print(palette.ok("已启用本地 Git LFS 过滤器（git lfs install --local）"))
    return True


def _run_checked(command: list[str], cwd: Path) -> None:
    result = subprocess.run(
        command,
        cwd=cwd,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise UsageError(
            f"命令失败：{' '.join(command)}\n{result.stdout}{result.stderr}"
        )


def _status_command(args: argparse.Namespace, palette: Palette) -> int:
    payload = project_status(Path(args.path))
    _emit(payload, args.json, palette)
    return 0 if payload["status"] == "ok" else 1


def _doctor_command(args: argparse.Namespace, palette: Palette) -> int:
    payload = doctor_project(Path(args.path))
    _emit(payload, args.json, palette)
    return 0 if payload["status"] in {"ok", "warn"} else 1


def _resolve_kit_root(from_kit: str | None) -> Path:
    if from_kit:
        kit_root = Path(from_kit).expanduser().resolve()
        if not (kit_root / "profiles").is_dir():
            raise UsageError(f"--from 不是有效的 kit 根：{kit_root}")
        return kit_root
    local_root = _kit_root().resolve()
    if (local_root / "profiles").is_dir() and (local_root / "skills").is_dir():
        return local_root
    raise UsageError("当前脚本不在 kit 根内，请传入 --from <kit-root>")


def _delegate_to_kit(kit_root: Path, command_args: list[str]) -> int:
    target_script = (kit_root / "scripts" / "workflow-cli.py").resolve()
    if not target_script.is_file():
        target_script = (kit_root / "scripts" / "workflow.py").resolve()
    env = os.environ.copy()
    env["AWK_SYNC_DELEGATED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    completed = subprocess.run(
        [sys.executable, str(target_script), *command_args],
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        env=env,
        check=False,
    )
    if completed.stdout:
        print(completed.stdout, end="")
    if completed.stderr:
        print(completed.stderr, file=sys.stderr, end="")
    return completed.returncode


def _delegate_sync_to_kit(kit_root: Path, project: Path, args: argparse.Namespace) -> int:
    command = [
        "sync",
        str(project),
        "--from",
        str(kit_root),
        "--apply" if args.apply else "--check",
    ]
    for root in args.profile_root:
        command.extend(["--profile-root", str(root)])
    if args.allow_dirty:
        command.append("--allow-dirty")
    if args.accept_protected:
        command.append("--accept-protected")
    if args.update_seeded:
        command.append("--update-seeded")
    if args.diff:
        command.append("--diff")
    if args.json:
        command.append("--json")
    return _delegate_to_kit(kit_root, command)


def _backup_command(args: argparse.Namespace, palette: Palette) -> int:
    project = Path(args.path).expanduser().resolve()
    destination = Path(args.to_path).expanduser() if args.to_path else None
    result = backup_workflow(project, destination=destination, dry_run=args.dry_run)
    _emit(result.to_dict(), args.json, palette)
    return 0


def _confirm_changes(
    palette: Palette,
    *,
    additions: tuple[str, ...] = (),
    updates: tuple[str, ...] = (),
    removals: tuple[str, ...] = (),
    backup_path: Path | None = None,
) -> bool:
    if backup_path is not None:
        print(palette.meta(f"将先备份至：{backup_path}"))
    if additions or updates or removals:
        print(palette.meta("待变更："))
        for path in additions:
            print(f"  + {path}")
        for path in updates:
            print(f"  ~ {path}")
        for path in removals:
            print(f"  - {path}")
    return input("确认？[y/N] ").strip().lower() in {"y", "yes"}


def _remove_command(args: argparse.Namespace, palette: Palette) -> int:
    if args.json and not args.yes and not args.dry_run:
        raise UsageError("非交互 --json 删除请同时传入 --yes 或 --dry-run")
    project = Path(args.path).expanduser().resolve()
    backup_to = Path(args.backup_to).expanduser() if args.backup_to else None

    preview = remove_workflow(
        project,
        keep_context=args.keep_context,
        backup=args.backup,
        backup_to=backup_to,
        dry_run=True,
        allow_dirty=args.allow_dirty,
    )
    if args.dry_run:
        _emit(preview.to_dict(), args.json, palette)
        return 0
    confirmed = not args.yes and not args.dry_run
    if confirmed and not _confirm_changes(
        palette,
        updates=preview.updates,
        removals=preview.removals,
        backup_path=preview.backup_path,
    ):
        print(palette.meta("已取消"))
        return 1

    result = remove_workflow(
        project,
        keep_context=args.keep_context,
        backup=args.backup,
        backup_to=backup_to,
        dry_run=False,
        allow_dirty=args.allow_dirty,
    )
    _emit(result.to_dict(), args.json, palette, brief=confirmed)
    return 0


def _reinstall_command_args(
    kit_root: Path,
    project: Path,
    args: argparse.Namespace,
    *,
    yes: bool,
    dry_run: bool,
) -> list[str]:
    command = ["reinstall", str(project), "--from", str(kit_root)]
    for item in args.layers:
        command.extend(["--layers", item])
    if args.name:
        command.extend(["--name", args.name])
    for item in args.variable:
        command.extend(["--variable", item])
    for root in args.profile_root:
        command.extend(["--profile-root", str(root)])
    if args.git_track_workflow is True:
        command.append("--git-track-workflow")
    elif args.git_track_workflow is False:
        command.append("--no-git-track-workflow")
    if args.git_lfs is True:
        command.append("--git-lfs")
    elif args.git_lfs is False:
        command.append("--no-git-lfs")
    if args.accept_protected:
        command.append("--accept-protected")
    if args.with_seeded:
        command.append("--with-seeded")
    if args.backup:
        command.append("--backup")
    if args.backup_to:
        command.extend(["--backup-to", str(args.backup_to)])
    if args.allow_dirty:
        command.append("--allow-dirty")
    if dry_run:
        command.append("--dry-run")
    if yes:
        command.append("--yes")
    if args.json:
        command.append("--json")
    return command


def _reinstall_command(args: argparse.Namespace, palette: Palette) -> int:
    if args.json and not args.yes and not args.dry_run:
        raise UsageError("非交互 --json 重装请同时传入 --yes 或 --dry-run")
    project = Path(args.path).expanduser().resolve()
    kit_root = _resolve_kit_root(args.from_kit)
    delegated_target = kit_root / "scripts" / "workflow-cli.py"
    if (
        kit_root != _kit_root().resolve()
        and delegated_target.is_file()
        and os.environ.get("AWK_SYNC_DELEGATED") != "1"
    ):
        if args.yes or args.dry_run:
            return _delegate_to_kit(
                kit_root,
                _reinstall_command_args(kit_root, project, args, yes=args.yes, dry_run=args.dry_run),
            )
        check_code = _delegate_to_kit(
            kit_root,
            _reinstall_command_args(kit_root, project, args, yes=False, dry_run=True),
        )
        if check_code != 0:
            return check_code
        if input("确认？[y/N] ").strip().lower() not in {"y", "yes"}:
            print(palette.meta("已取消"))
            return 1
        return _delegate_to_kit(
            kit_root,
            _reinstall_command_args(kit_root, project, args, yes=True, dry_run=False),
        )

    layers = _split_layers(args.layers)
    variables = _parse_variables(args.variable)
    extra_roots = tuple(Path(path).expanduser().resolve() for path in args.profile_root)
    backup_to = Path(args.backup_to).expanduser() if args.backup_to else None

    preview, preview_backup = reinstall_workflow(
        kit_root=kit_root,
        target_root=project,
        project_name=args.name,
        layers=layers,
        variables=variables,
        extra_profile_roots=extra_roots,
        git_track_workflow=args.git_track_workflow,
        git_lfs=args.git_lfs,
        accept_protected=args.accept_protected,
        with_seeded=args.with_seeded,
        backup=args.backup,
        backup_to=backup_to,
        dry_run=True,
        allow_dirty=args.allow_dirty,
    )
    if args.dry_run:
        payload = preview.to_dict()
        if preview_backup is not None:
            payload["backup_path"] = str(preview_backup)
        _emit(payload, args.json, palette)
        return 0
    if preview.status == "blocked":
        _emit(preview.to_dict(), args.json, palette)
        return preview.exit_code
    confirmed = not args.yes and not args.dry_run
    if confirmed and not _confirm_changes(
        palette,
        additions=preview.additions,
        updates=preview.updates,
        removals=preview.removals,
        backup_path=preview_backup,
    ):
        print(palette.meta("已取消"))
        return 1

    result, actual_backup = reinstall_workflow(
        kit_root=kit_root,
        target_root=project,
        project_name=args.name,
        layers=layers,
        variables=variables,
        extra_profile_roots=extra_roots,
        git_track_workflow=args.git_track_workflow,
        git_lfs=args.git_lfs,
        accept_protected=args.accept_protected,
        with_seeded=args.with_seeded,
        backup=args.backup,
        backup_to=backup_to,
        dry_run=False,
        allow_dirty=args.allow_dirty,
    )
    if result.status == "blocked":
        report = write_conflict_report(result)
        result.conflicts.append(f"冲突报告：{report}")
        _emit(result.to_dict(), args.json, palette)
        return result.exit_code

    payload = result.to_dict()
    if actual_backup is not None:
        payload["backup_path"] = str(actual_backup)
    legacy_preserved = remaining_legacy_files(project)
    if legacy_preserved:
        payload["legacy_preserved"] = legacy_preserved
    v4_migrated = remaining_v4_legacy_files(project)
    if v4_migrated:
        payload["v4_migrated_legacy"] = v4_migrated
    if result.git_lfs:
        payload["git_lfs_local_configured"] = _configure_git_lfs(
            project, palette, as_json=args.json
        )
    _emit(payload, args.json, palette, brief=confirmed)
    return 0


def _sync_command(args: argparse.Namespace, palette: Palette) -> int:
    project = Path(args.path).expanduser().resolve()
    kit_root = _resolve_kit_root(args.from_kit)
    delegated_target = kit_root / "scripts" / "workflow-cli.py"
    if not delegated_target.is_file():
        delegated_target = kit_root / "scripts" / "workflow.py"
    if (
        kit_root != _kit_root().resolve()
        and delegated_target.is_file()
        and os.environ.get("AWK_SYNC_DELEGATED") != "1"
    ):
        return _delegate_sync_to_kit(kit_root, project, args)

    profile = read_profile(project)
    old_lock = read_lock(project)
    extra_roots = tuple(Path(path).expanduser().resolve() for path in args.profile_root)
    result = assemble_project(
        kit_root=kit_root,
        project_root=project,
        layer_ids=list(profile.layers),
        name=profile.name,
        variables=profile.variables,
        extra_profile_roots=extra_roots,
        mode="sync",
        dry_run=args.check,
        accept_protected=args.accept_protected,
        allow_dirty=args.allow_dirty,
        update_seeded=args.update_seeded,
        include_diff=args.diff,
        git_track_workflow=profile.git_track_workflow,
        git_lfs=profile.git_lfs,
        old_lock=old_lock,
    )
    if result.status == "blocked":
        if not args.check:
            report = write_conflict_report(result)
            result.conflicts.append(f"冲突报告：{report}")
        _emit(result.to_dict(), args.json, palette)
        return result.exit_code
    _emit(result.to_dict(), args.json, palette)
    return 0


def _profile_command(args: argparse.Namespace, palette: Palette) -> int:
    if args.profile_action == "list":
        extra_roots = tuple(Path(path).expanduser().resolve() for path in args.profile_root)
        if not (_kit_root() / "profiles").is_dir() and not extra_roots:
            raise UsageError("当前不含内置 profiles/；请在套件仓库运行或加 --profile-root")
        registry = discover_profiles(_kit_root(), extra_roots)
        payload = {
            "status": "ok",
            "profiles": [
                {
                    "id": profile.id,
                    "version": profile.version,
                    "display_name": profile.display_name,
                    "description": profile.description,
                    "requires": list(profile.requires),
                    "create_only": profile.create_only,
                }
                for profile in sorted(registry.profiles.values(), key=lambda item: item.id)
            ],
        }
        _emit(payload, args.json, palette)
        return 0
    if args.profile_action == "validate":
        if not args.path:
            raise UsageError("profile validate 需要目录")
        profile = load_profile(Path(args.path) / "profile.toml")
        _emit(
            {
                "status": "ok",
                "project": str(Path(args.path).resolve()),
                "id": profile.id,
                "version": profile.version,
                "source_hash": profile.source_hash,
            },
            args.json,
            palette,
        )
        return 0
    if args.profile_action == "init":
        if not args.path or not args.id:
            raise UsageError("profile init 需要目录和 --id")
        if re.fullmatch(r"[a-z][a-z0-9-]*", args.id) is None:
            raise UsageError("profile id 必须匹配 ^[a-z][a-z0-9-]*$")
        destination = Path(args.path).expanduser().resolve()
        if destination.exists() and not destination.is_dir():
            raise UsageError(f"profile init 目标不是目录：{destination}")
        if destination.exists() and any(destination.iterdir()):
            raise UsageError(f"profile init 目标必须为空：{destination}")
        destination.mkdir(parents=True, exist_ok=True)
        (destination / "files").mkdir(exist_ok=True)
        content = (
            f"schema_version = {PROFILE_SCHEMA_VERSION}\n"
            f'id = "{args.id}"\n'
            'version = "1.0.0"\n'
            f'display_name = "{args.id}"\n'
            'description = "自定义声明式 profile"\n'
            "requires = []\n"
            "conflicts = []\n"
            "required_paths = []\n"
            "recommended_gates = []\n\n"
            "[detection]\n"
            "all_paths = []\n"
            "any_paths = []\n\n"
            "# [[actions]]\n"
            '# type = "copy_file"\n'
            '# source = "files/example.txt"\n'
            '# target = "example.txt"\n'
            '# ownership = "SEEDED"\n'
        )
        (destination / "profile.toml").write_text(content, encoding="utf-8")
        (destination / "files" / ".gitkeep").write_text("", encoding="utf-8")
        _emit(
            {"status": "ok", "project": str(destination), "profile_id": args.id},
            args.json,
            palette,
        )
        return 0
    raise UsageError(f"未知 profile 子命令：{args.profile_action}")


def _wizard_dirty_check(project_path: Path, palette: Palette) -> tuple[bool, bool]:
    """Prompt for --allow-dirty only when the target git repo has uncommitted edits."""
    if project_path.exists() and git_worktree_dirty(project_path):
        print(palette.warn("检测到目标 Git 工作区存在未提交改动"))
        allow = input("允许脏工作区继续 [y/N]：").strip().lower() in {"y", "yes"}
        if not allow:
            print(palette.meta("已取消"))
            return False, False
        return True, True
    return True, False


def _wizard_prompt_protected(palette: Palette, protected: list[str]) -> bool:
    if not protected:
        return False
    for item in protected:
        print("  " + palette.warn(f"受保护变更：{item}"))
    return input("允许更新受保护配置 [y/N]：").strip().lower() in {"y", "yes"}


def run_wizard(
    palette: Palette,
    *,
    default_project: Path | None = None,
    preset_mode: str | None = None,
    on_project_selected: Callable[[Path], None] | None = None,
) -> int:
    """Minimal interactive setup wizard used by /wizard and bare lifecycle commands."""
    try:
        preset_map = {
            "create": "1",
            "attach": "2",
            "sync": "3",
            "reinstall": "4",
            "backup": "5",
            "remove": "6",
        }
        if preset_mode in preset_map:
            action = preset_map[preset_mode]
        else:
            action = input("1. 新建  2. 装配  3. 更新  4. 重装  5. 备份  6. 删除 [1]：").strip() or "1"
        if action not in {"1", "2", "3", "4", "5", "6"}:
            raise UsageError(f"未知操作选项：{action}")

        default_hint = f" [{default_project}]" if default_project is not None else ""
        path = input(f"路径{default_hint}：").strip()
        if not path and default_project is not None:
            path = str(default_project)
        if not path:
            raise UsageError("路径不能为空")
        project_path = Path(path).expanduser().resolve()
        if on_project_selected is not None and project_path.is_dir():
            on_project_selected(project_path)

        if action == "3":
            existing_profile = read_profile(project_path)
            mode = input("模式 1.仅检查 2.应用更新 [2]：").strip() or "2"
            if mode not in {"1", "2"}:
                raise UsageError(f"未知更新模式：{mode}")
            argv = ["sync", path, "--check" if mode == "1" else "--apply"]
            if mode == "1":
                argv.append("--diff")
            else:
                ok, allow_dirty = _wizard_dirty_check(project_path, palette)
                if not ok:
                    return 1
                if allow_dirty:
                    argv.append("--allow-dirty")
                if input("更新未修改 SEEDED 模板 [y/N]：").strip().lower() in {"y", "yes"}:
                    argv.append("--update-seeded")
                old_lock = read_lock(project_path)
                preview = assemble_project(
                    kit_root=_kit_root(),
                    project_root=project_path,
                    layer_ids=list(existing_profile.layers),
                    name=existing_profile.name,
                    variables=existing_profile.variables,
                    mode="sync",
                    dry_run=True,
                    accept_protected=False,
                    allow_dirty=allow_dirty,
                    git_track_workflow=existing_profile.git_track_workflow,
                    git_lfs=existing_profile.git_lfs,
                    old_lock=old_lock,
                )
                if _wizard_prompt_protected(palette, preview.protected):
                    argv.append("--accept-protected")
            return dispatch_args(argv, in_repl=True, palette=palette)

        if action == "4":
            if not project_path.is_dir():
                raise UsageError(f"目标目录不存在：{project_path}")
            ok, allow_dirty = _wizard_dirty_check(project_path, palette)
            if not ok:
                return 1
            seed = read_reinstall_seed(project_path)
            argv = ["reinstall", path]
            if allow_dirty:
                argv.append("--allow-dirty")
            chosen_layers: list[str] = []
            if seed and seed.layers:
                flags_meta = (
                    f"git-track={'开' if seed.git_track_workflow else '关'} · "
                    f"git-lfs={'开' if seed.git_lfs else '关'}"
                )
                print(
                    palette.meta(
                        f"当前配置：{seed.name} · layers={','.join(seed.layers)} · {flags_meta}"
                    )
                )
                chosen = input(f"重装层 [{','.join(seed.layers)}]：").strip()
                if chosen:
                    argv.extend(["--layers", chosen])
                    chosen_layers = _split_layers([chosen])
                else:
                    chosen_layers = list(seed.layers)
            else:
                detected = _detect_default_attach_layers(project_path, ())
                chosen = input(f"重装层 [{','.join(detected)}]：").strip()
                chosen_layers = _split_layers([chosen]) if chosen else detected
                argv.extend(["--layers", ",".join(chosen_layers)])
            backup_ans = input("重装前先备份 [Y/n]：").strip().lower()
            if backup_ans not in {"n", "no"}:
                argv.append("--backup")
            with_seeded = input("覆盖核心 SEEDED 模板（不改业务代码）[y/N]：").strip().lower() in {
                "y",
                "yes",
            }
            if with_seeded:
                argv.append("--with-seeded")
            preview, _ = reinstall_workflow(
                kit_root=_kit_root(),
                target_root=project_path,
                layers=chosen_layers,
                accept_protected=False,
                with_seeded=with_seeded,
                dry_run=True,
                allow_dirty=allow_dirty,
            )
            if _wizard_prompt_protected(palette, preview.protected):
                argv.append("--accept-protected")
            return dispatch_args(argv, in_repl=True, palette=palette)

        if action == "5":
            if not project_path.is_dir():
                raise UsageError(f"项目目录不存在：{project_path}")
            argv = ["backup", path]
            dest = input("备份路径（回车默认上级目录 zip）：").strip()
            if dest:
                argv.extend(["--to", dest])
            if input("仅预览清单 [y/N]：").strip().lower() in {"y", "yes"}:
                argv.append("--dry-run")
            return dispatch_args(argv, in_repl=True, palette=palette)

        if action == "6":
            if not project_path.is_dir():
                raise UsageError(f"项目目录不存在：{project_path}")
            deletable, host_blocks, _ = collect_workflow_artifacts(project_path)
            if not deletable and not host_blocks:
                raise UsageError(f"未在 {project_path} 检测到可移除的工作流文件")
            ok, allow_dirty = _wizard_dirty_check(project_path, palette)
            if not ok:
                return 1
            argv = ["remove", path]
            if allow_dirty:
                argv.append("--allow-dirty")
            if input("保留任务台账与上下文文档 [y/N]：").strip().lower() in {"y", "yes"}:
                argv.append("--keep-context")
            backup_ans = input("删除前先备份 [Y/n]：").strip().lower()
            if backup_ans not in {"n", "no"}:
                argv.append("--backup")
            return dispatch_args(argv, in_repl=True, palette=palette)

        if action == "2":
            if not project_path.is_dir():
                raise UsageError(f"项目目录不存在：{project_path}")
            if (legacy_msg := legacy_context_error(project_path)) is not None:
                raise UsageError(legacy_msg)
            ok, allow_dirty = _wizard_dirty_check(project_path, palette)
            if not ok:
                return 1
            argv = ["attach", path]
            if allow_dirty:
                argv.append("--allow-dirty")
            default_track = True
            default_lfs = False
            selected_layers: list[str] = []
            existing_profile = None
            existing_lock = None
            if (project_path / PROFILE_PATH).is_file():
                existing_profile = read_profile(project_path)
                existing_lock = read_lock(project_path)
                default_track = existing_profile.git_track_workflow
                default_lfs = existing_profile.git_lfs
                selected_layers = list(existing_profile.layers)
                print(palette.meta(f"已装层：{', '.join(existing_profile.layers)}"))
                added = input("追加非 starter 层（逗号分隔，回车跳过）：").strip()
                if added:
                    argv.extend(["--add-layers", added])
                    selected_layers.extend(_split_layers([added]))
            else:
                detected = _detect_default_attach_layers(project_path, ())
                chosen = input(f"装配层 [{','.join(detected)}]：").strip()
                if chosen:
                    argv.extend(["--layers", chosen])
                    selected_layers = _split_layers([chosen])
                else:
                    selected_layers = detected
            lfs_enabled = default_lfs
            if "unity2d" in selected_layers:
                lfs_hint = "[Y/n]" if default_lfs else "[y/N]"
                lfs_ans = input(f"启用 Git LFS（Unity 二进制资产）{lfs_hint}：").strip().lower()
                lfs_enabled = default_lfs if not lfs_ans else lfs_ans in {"y", "yes"}
                argv.append("--git-lfs" if lfs_enabled else "--no-git-lfs")
            track_hint = "[Y/n]" if default_track else "[y/N]"
            track_ans = input(f"Git 追踪工作流文件 {track_hint}：").strip().lower()
            track_enabled = default_track if not track_ans else track_ans in {"y", "yes"}
            argv.append("--git-track-workflow" if track_enabled else "--no-git-track-workflow")
            preview = assemble_project(
                kit_root=_kit_root(),
                project_root=project_path,
                layer_ids=selected_layers,
                name=existing_profile.name if existing_profile else project_path.name,
                variables=existing_profile.variables if existing_profile else {},
                mode="attach",
                dry_run=True,
                accept_protected=False,
                allow_dirty=allow_dirty,
                git_track_workflow=track_enabled,
                git_lfs=lfs_enabled,
                old_lock=existing_lock,
            )
            if _wizard_prompt_protected(palette, preview.protected):
                argv.append("--accept-protected")
            return dispatch_args(argv, in_repl=True, palette=palette)

        if project_path.exists():
            if not project_path.is_dir():
                raise UsageError(f"目标不是目录：{project_path}")
            if any(project_path.iterdir()) and not _is_unity_empty_project(project_path):
                raise UsageError("目录非空且非 Unity Hub 空工程；请改用 /attach 或 /reinstall")
        ok, allow_dirty = _wizard_dirty_check(project_path, palette)
        if not ok:
            return 1

        name = input(f"名称 [{project_path.name}]：").strip() or project_path.name
        kind = input("类型 1.通用 2.Python 3.Unity [1]：").strip() or "1"
        layers = {
            "1": "core,generic",
            "2": "core,generic,python,python-starter",
            "3": "core,generic,unity2d,unity2d-starter",
        }.get(kind)
        if layers is None:
            raise UsageError("未知类型")
        argv = ["create", path, "--layers", layers, "--name", name]
        if allow_dirty:
            argv.append("--allow-dirty")
        if not (project_path / ".git").exists():
            if input("Git 初始化 [y/N]：").strip().lower() in {"y", "yes"}:
                argv.append("--git-init")
        if kind == "2" and input("uv sync 安装依赖 [y/N]：").strip().lower() in {"y", "yes"}:
            argv.append("--install-python-deps")
        git_lfs = False
        if kind == "3" and input("启用 Git LFS（Unity 二进制资产）[y/N]：").strip().lower() in {
            "y",
            "yes",
        }:
            git_lfs = True
            argv.append("--git-lfs")
        track_ans = input("Git 追踪工作流文件 [Y/n]：").strip().lower()
        git_track = track_ans not in {"n", "no"}
        if not git_track:
            argv.append("--no-git-track-workflow")
        if kind == "3":
            preview = assemble_project(
                kit_root=_kit_root(),
                project_root=project_path,
                layer_ids=_split_layers([layers]),
                name=name,
                variables={},
                mode="create",
                dry_run=True,
                accept_protected=False,
                allow_dirty=allow_dirty,
                git_track_workflow=git_track,
                git_lfs=git_lfs,
            )
            if not preview.conflicts and _wizard_prompt_protected(palette, preview.protected):
                argv.append("--accept-protected")
        rc = dispatch_args(argv, in_repl=True, palette=palette)
        if rc == 0 and on_project_selected is not None and project_path.is_dir():
            on_project_selected(project_path)
        return rc
    except WorkflowError as exc:
        print(palette.err(str(exc)), file=sys.stderr)
        return exc.exit_code


def _add_assembly_options(parser: argparse.ArgumentParser, *, allow_add_layers: bool = False) -> None:
    parser.add_argument("path")
    parser.add_argument("--layers", action="append", help="指定装配层")
    if allow_add_layers:
        parser.add_argument("--add-layers", action="append", help="追加非 starter 层")
    parser.add_argument("--name", help="项目名称")
    parser.add_argument("--variable", action="append", help="模板变量 key=value")
    parser.add_argument("--profile-root", action="append", default=[], help="外部 profile 目录")
    parser.add_argument("-n", "--dry-run", action="store_true", help="仅预览")
    parser.add_argument("-y", "--yes", action="store_true", help="跳过确认")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--allow-dirty", action="store_true", help="允许脏工作区")
    parser.add_argument("--accept-protected", action="store_true", help="允许受保护变更")
    parser.add_argument("--git-init", action="store_true", help="初始化 Git")
    parser.add_argument("--install-python-deps", action="store_true", help="运行 uv sync")
    track_group = parser.add_mutually_exclusive_group()
    track_group.add_argument(
        "--git-track",
        "--git-track-workflow",
        dest="git_track_workflow",
        action="store_true",
        default=None,
        help="Git 追踪工作流文件（默认开启）",
    )
    track_group.add_argument(
        "--no-git-track",
        "--no-git-track-workflow",
        dest="git_track_workflow",
        action="store_false",
        default=None,
        help="不让 Git 追踪工作流文件",
    )
    lfs_group = parser.add_mutually_exclusive_group()
    lfs_group.add_argument(
        "--git-lfs",
        dest="git_lfs",
        action="store_true",
        default=None,
        help="为 Unity 二进制资产启用 Git LFS（默认关闭）",
    )
    lfs_group.add_argument(
        "--no-git-lfs",
        dest="git_lfs",
        action="store_false",
        default=None,
        help="不启用 Unity Git LFS",
    )


def _add_status_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("path", nargs="?", default=".")
    parser.add_argument("--json", action="store_true", help="输出 JSON")


def _add_sync_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("path", nargs="?", default=".")
    parser.add_argument("--kit-root", "--from", dest="from_kit", required=False, help="套件根目录")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true", help="仅检查（默认）")
    action.add_argument("--apply", action="store_true", help="应用更新写入磁盘")
    parser.add_argument("--profile-root", action="append", default=[], help="外部 profile 目录")
    parser.add_argument("--allow-dirty", action="store_true", help="允许脏工作区")
    parser.add_argument("--accept-protected", action="store_true", help="允许受保护变更")
    parser.add_argument(
        "--update-seeded",
        "--with-seeded",
        dest="update_seeded",
        action="store_true",
        help="更新未修改 SEEDED 模板",
    )
    parser.add_argument("--diff", action="store_true", help="预览文本差异")
    parser.add_argument("--json", action="store_true", help="输出 JSON")


def _add_reinstall_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("path")
    parser.add_argument("--layers", action="append", default=[], help="覆盖层组合")
    parser.add_argument("--name", help="项目名")
    parser.add_argument("--variable", action="append", default=[], help="模板变量 key=value")
    parser.add_argument("--profile-root", action="append", default=[], help="外部 profile 目录")
    parser.add_argument("--kit-root", "--from", dest="from_kit", required=False, help="套件根目录")
    reinstall_track = parser.add_mutually_exclusive_group()
    reinstall_track.add_argument(
        "--git-track",
        "--git-track-workflow",
        dest="git_track_workflow",
        action="store_true",
        default=None,
        help="让 Git 追踪工作流文件",
    )
    reinstall_track.add_argument(
        "--no-git-track",
        "--no-git-track-workflow",
        dest="git_track_workflow",
        action="store_false",
        default=None,
        help="不让 Git 追踪工作流文件",
    )
    reinstall_lfs = parser.add_mutually_exclusive_group()
    reinstall_lfs.add_argument(
        "--git-lfs",
        dest="git_lfs",
        action="store_true",
        default=None,
        help="启用 Unity Git LFS",
    )
    reinstall_lfs.add_argument(
        "--no-git-lfs",
        dest="git_lfs",
        action="store_false",
        default=None,
        help="不启用 Unity Git LFS",
    )
    parser.add_argument("--accept-protected", action="store_true", help="允许受保护变更")
    parser.add_argument(
        "--update-seeded",
        "--with-seeded",
        dest="with_seeded",
        action="store_true",
        help="覆盖核心 SEEDED 模板",
    )
    parser.add_argument("--backup", action="store_true", help="重装前先备份")
    parser.add_argument("--backup-to", help="备份输出路径")
    parser.add_argument("-n", "--dry-run", action="store_true", help="仅预演")
    parser.add_argument("--allow-dirty", action="store_true", help="允许脏工作区")
    parser.add_argument("-y", "--yes", action="store_true", help="确认执行")
    parser.add_argument("--json", action="store_true", help="输出 JSON")


def _add_backup_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("path", nargs="?", default=".")
    parser.add_argument("--backup-to", "--to", dest="to_path", help="输出 zip 文件或目录")
    parser.add_argument("-n", "--dry-run", action="store_true", help="仅预览清单")
    parser.add_argument("--json", action="store_true", help="输出 JSON")


def _add_remove_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("path")
    parser.add_argument("--keep-context", action="store_true", help="保留任务台账与上下文文档")
    parser.add_argument("--backup", action="store_true", help="删除前先备份")
    parser.add_argument("--backup-to", "--to", dest="backup_to", help="备份输出路径")
    parser.add_argument("-n", "--dry-run", action="store_true", help="仅预览将删除项")
    parser.add_argument("--allow-dirty", action="store_true", help="允许脏工作区")
    parser.add_argument("-y", "--yes", action="store_true", help="确认执行")
    parser.add_argument("--json", action="store_true", help="输出 JSON")


def _configure_action_parser(parser: argparse.ArgumentParser, domain: str, action: str) -> None:
    if domain == "project":
        if action == "create":
            _add_assembly_options(parser, allow_add_layers=False)
        elif action == "attach":
            _add_assembly_options(parser, allow_add_layers=True)
        elif action in {"status", "doctor"}:
            _add_status_options(parser)
        elif action == "sync":
            _add_sync_options(parser)
        elif action == "reinstall":
            _add_reinstall_options(parser)
        elif action == "backup":
            _add_backup_options(parser)
        elif action == "remove":
            _add_remove_options(parser)
    elif domain == "task":
        if action == "list":
            add_task_list_arguments(parser)
        elif action == "new":
            add_new_task_arguments(parser)
        elif action == "rm":
            add_delete_task_arguments(parser)
        elif action == "stage":
            add_stage_arguments(parser)
        elif action == "validate":
            add_validate_arguments(parser)
        elif action == "approve":
            add_approve_arguments(parser)
        elif action == "verify":
            add_verify_arguments(parser)
        elif action == "accept":
            add_accept_arguments(parser)
    elif domain == "profile":
        if action == "list":
            parser.add_argument("--profile-root", action="append", default=[])
            parser.add_argument("--json", action="store_true")
        elif action == "validate":
            parser.add_argument("path")
            parser.add_argument("--json", action="store_true")
        elif action == "init":
            parser.add_argument("path")
            parser.add_argument("--id", required=True)
            parser.add_argument("--json", action="store_true")
    parser.set_defaults(_canonical=(domain, action), _subparser=parser)


def _build_parser() -> argparse.ArgumentParser:
    parser = _CliParser(
        prog="workflow-cli.py",
        description=f"Agent Workflow Kit {WORKFLOW_VERSION}",
        is_root=True,
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {KIT_VERSION}")
    subparsers = parser.add_subparsers(dest="command")

    # 1. Canonical two-tier `<domain> <action>` parsers
    project_parser = subparsers.add_parser(
        "project",
        domain_name="project",
        help=DOMAIN_SUMMARIES["project"],
    )
    project_sub = project_parser.add_subparsers(dest="project_action")
    for spec in DOMAIN_ACTION_MAP["project"]:
        sub = project_sub.add_parser(
            spec.action,
            aliases=list(spec.aliases),
            command_spec=spec,
            help=spec.summary,
        )
        _configure_action_parser(sub, "project", spec.action)

    task_parser = subparsers.add_parser(
        "task",
        domain_name="task",
        help=DOMAIN_SUMMARIES["task"],
    )
    task_sub = task_parser.add_subparsers(dest="task_action")
    for spec in DOMAIN_ACTION_MAP["task"]:
        sub = task_sub.add_parser(
            spec.action,
            aliases=list(spec.aliases),
            command_spec=spec,
            help=spec.summary,
        )
        _configure_action_parser(sub, "task", spec.action)

    profile_parser = subparsers.add_parser(
        "profile",
        domain_name="profile",
        help=DOMAIN_SUMMARIES["profile"],
    )
    profile_sub = profile_parser.add_subparsers(dest="profile_action")
    for spec in DOMAIN_ACTION_MAP["profile"]:
        sub = profile_sub.add_parser(
            spec.action,
            aliases=list(spec.aliases),
            command_spec=spec,
            help=spec.summary,
        )
        _configure_action_parser(sub, "profile", spec.action)

    # 2. Top-level shortcuts (`status` / `doctor`) & legacy flat compatibility aliases
    for spec in DOMAIN_ACTION_MAP["project"] + DOMAIN_ACTION_MAP["task"]:
        if not spec.legacy_commands:
            continue
        primary_legacy = spec.legacy_commands[0]
        extra_legacy = list(spec.legacy_commands[1:])
        sub = subparsers.add_parser(
            primary_legacy,
            aliases=extra_legacy,
            command_spec=spec,
            help=spec.summary,
        )
        _configure_action_parser(sub, spec.domain, spec.action)

    return parser


def _emit_error(
    exc: WorkflowError,
    argv: list[str],
    palette: Palette,
) -> int:
    as_json = "--json" in argv
    if as_json:
        if isinstance(exc, DoctorError):
            _emit({"status": "fail", "error": str(exc), "errors": [str(exc)]}, True, palette)
        else:
            _emit(
                {"status": "error", "error": str(exc), "exit_code": exc.exit_code},
                True,
                palette,
            )
    else:
        print(palette.err(str(exc)), file=sys.stderr)
        hint = getattr(exc, "hint", None)
        if hint:
            print("", file=sys.stderr)
            print(hint, file=sys.stderr)
    return exc.exit_code


def dispatch_args(
    argv: list[str],
    in_repl: bool = False,
    palette: Palette | None = None,
) -> int:
    """Parse and run one CLI subcommand; safe to call repeatedly from REPL."""
    pal = palette or _make_palette()
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 0
        if not in_repl:
            raise
        return code
    except WorkflowError as exc:
        return _emit_error(exc, argv, pal)

    canonical = getattr(args, "_canonical", None)
    active_parser = getattr(args, "_subparser", parser)
    try:
        if canonical is not None:
            domain, action = canonical
            if domain == "project":
                if action in {"create", "attach"}:
                    return _assemble_command(args, action, pal)
                if action == "status":
                    return _status_command(args, pal)
                if action == "doctor":
                    return _doctor_command(args, pal)
                if action == "sync":
                    if not args.apply and not args.check:
                        args.check = True
                    return _sync_command(args, pal)
                if action == "reinstall":
                    return _reinstall_command(args, pal)
                if action == "backup":
                    return _backup_command(args, pal)
                if action == "remove":
                    return _remove_command(args, pal)
            elif domain == "task":
                if action == "list":
                    return run_task_list_args(args)
                if action == "new":
                    return run_new_task_args(args)
                if action == "rm":
                    return run_delete_task_args(args)
                if action == "stage":
                    return run_stage_args(args)
                if action == "validate":
                    return run_validate_args(args, error_fn=active_parser.error)
                if action == "approve":
                    return run_approve_args(args)
                if action == "verify":
                    return run_verify_args(args)
                if action == "accept":
                    return run_accept_args(args)
            elif domain == "profile":
                return _profile_command(args, pal)
    except DoctorError as exc:
        return _emit_error(exc, argv, pal)
    except WorkflowError as exc:
        return _emit_error(exc, argv, pal)

    if getattr(args, "command", None) in {"project", "task", "profile"}:
        print(_render_domain_help(args.command, pal), end="")
        return 2
    parser.print_help()
    return 2


def _available_layers_meta() -> tuple[tuple[str, str], ...]:
    root = _kit_root()
    if not (root / "profiles").is_dir():
        return ()
    try:
        registry = discover_profiles(root)
        return tuple(
            (p.id, p.description or p.display_name)
            for p in sorted(registry.profiles.values(), key=lambda item: item.id)
        )
    except WorkflowError:
        return ()


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    palette = _make_palette()
    if not argv:
        layers = _available_layers_meta()
        repl = WorkflowRepl(
            kit_root=_kit_root(),
            palette=palette,
            dispatch_fn=lambda cmd_argv, in_repl: dispatch_args(
                cmd_argv, in_repl=in_repl, palette=palette
            ),
            wizard_fn=lambda proj, mode: run_wizard(
                palette,
                default_project=proj,
                preset_mode=mode,
                on_project_selected=repl.remember_project,
            ),
            available_layers=layers or BUILTIN_LAYERS,
        )
        return repl.run()

    return dispatch_args(argv, in_repl=False, palette=palette)
