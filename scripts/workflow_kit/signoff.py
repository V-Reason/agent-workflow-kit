"""CEO-only signoff commands: approve (Plan -> ApprovalRecord) and accept (Acceptance + Ledger)."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from . import WORKFLOW_VERSION
from .errors import UsageError
from .ledger import (
    BOARD_RELPATH,
    METRICS_RELPATH,
    append_metrics_row,
    clear_board_attention,
    upsert_board_attention,
    upsert_board_ticket,
)
from .lockfile import LOCK_PATH
from .task_id import TASK_ID_HINT, classify_task_id, resolve_l0_flag, resolve_task_dir_arg
from .validate_handover import (
    ACCEPTANCE_DECISIONS,
    AC_RESULTS,
    EXEC_REPORT_PATTERN,
    PLAN_FILE_PATTERN,
    TASK_LEVEL_FIELD_RE,
    VERIFICATION_MODES,
    Report,
    _effective_verification_mode,
    _extract_ceo_decision,
    _field_value,
    _find_latest,
    _is_placeholder_value,
    _normalize_value,
    _parse_acceptance_contract,
    _parse_forbidden_item,
    _parse_l0_scope,
    _parse_plan_blueprint,
    _parse_scope_item,
    _plan_blueprint_mode,
    _plan_verification_mode,
    _read,
    _section_text,
    _subheading_bullets,
    audit_git_diff,
    validate,
)


def _now_display() -> str:
    now = datetime.now().astimezone()
    tz_label = now.strftime("%z")
    if len(tz_label) == 5:
        tz_label = f"UTC{tz_label[:3]}:{tz_label[3:]}"
    else:
        tz_label = now.tzname() or "LOCAL"
    return f"{now.strftime('%Y-%m-%d %H:%M')} ({tz_label})"


def _default_approver(project_root: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "config", "user.name"],
            cwd=project_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
        name = proc.stdout.strip()
        if proc.returncode == 0 and name:
            return name
    except (OSError, subprocess.SubprocessError):
        pass
    return "CEO"


def _detect_current_branch(project_root: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=project_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
        branch = (proc.stdout or "").strip()
        if proc.returncode == 0 and branch and branch != "HEAD":
            return branch
    except (OSError, subprocess.SubprocessError):
        pass
    return "main"


def _extract_branch_from_field(branch_base_commit: str, project_root: Path) -> str:
    parts = re.split(r"\s+/\s+", branch_base_commit.strip(), maxsplit=1)
    if len(parts) == 2 and parts[0].strip():
        return parts[0].strip()
    return _detect_current_branch(project_root)


def _project_root_hint(task_dir: Path) -> Path:
    for candidate in (task_dir, *task_dir.parents):
        if (candidate / LOCK_PATH).is_file() or (candidate / ".git").exists():
            return candidate
    return task_dir


def _confirm_or_abort(summary_lines: list[str], *, yes: bool, action_label: str) -> None:
    if yes:
        return
    try:
        interactive = bool(sys.stdin.isatty())
    except (AttributeError, OSError, ValueError):
        interactive = False
    if not interactive:
        raise UsageError(f"非交互环境执行 {action_label} 必须显式传入 --yes")
    print("\n".join(summary_lines))
    try:
        answer = input(f"确认执行 {action_label}？[y/N]: ").strip().casefold()
    except (EOFError, KeyboardInterrupt) as exc:
        raise UsageError(f"已取消 {action_label}，未写入任何文件") from exc
    if answer not in {"y", "yes"}:
        raise UsageError(f"已取消 {action_label}，未写入任何文件")


def _snapshot_files(paths: list[Path]) -> dict[Path, bytes | None]:
    return {
        path: (path.read_bytes() if path.is_file() else None)
        for path in paths
    }


def _restore_files(snapshots: dict[Path, bytes | None]) -> None:
    for path, content in snapshots.items():
        if content is None:
            if path.exists():
                path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)


def _ordered_scope_from_plan(plan_text: str) -> tuple[list[str], list[str]]:
    section = _section_text(plan_text, "3. File Scope")
    writes = [
        parsed
        for value in _subheading_bullets(section, "Write Boundaries")
        if (parsed := _parse_scope_item(value)) is not None
    ]
    forbidden = [
        parsed
        for value in _subheading_bullets(section, "Forbidden")
        if (parsed := _parse_forbidden_item(value)) is not None
    ]
    return writes, forbidden


def _normalize_plan_version(value: str | None) -> str | None:
    if value is None:
        return None
    match = re.fullmatch(r"v?(\d{2})", value.strip(), re.IGNORECASE)
    if match is None:
        raise UsageError(f"--plan 格式非法：{value!r}（应为 v01 等两位版本号）")
    return match.group(1)


def _update_plan_for_approval(plan_text: str) -> str:
    return re.sub(
        r"(Status[:：][ \t]*)(?:DRAFT|IN_REVIEW|APPROVED)\b",
        r"\1APPROVED",
        plan_text,
        count=1,
        flags=re.IGNORECASE,
    )


def _render_approval_record(
    *,
    task_id: str,
    plan_ver: str,
    workflow_version: str,
    decision: str,
    verification_mode: str,
    writes: list[str],
    forbidden: list[str],
    computer_use: str,
    blueprint_line: str | None,
    conditions: str,
    branch_base_commit: str,
    approver: str,
    approval_time: str,
) -> str:
    write_lines = "\n".join(f"- {item}" for item in writes)
    forbidden_lines = "\n".join(f"- {item}" for item in forbidden)
    lines = [
        f"# APPROVAL RECORD — {task_id}",
        "",
        "> 由 CEO 通过 `workflow-cli.py approve` 自动生成并锁定；Worker/Planner/Secretary/Watchdog 严禁代写。",
        "",
        f"Task ID / Approved Plan: {task_id} / v{plan_ver}",
        f"Workflow Version: {workflow_version}",
        f"Decision: {decision}",
        f"Verification Mode: {verification_mode}",
        "Approved Write Boundaries:",
        write_lines,
        "Explicitly Forbidden:",
        forbidden_lines,
        f"Computer-Use Authorization: {computer_use}",
    ]
    if blueprint_line is not None:
        lines.append(f"Core Code Blueprint: {blueprint_line}")
    lines.extend(
        [
            f"Conditions: {conditions}",
            f"Branch / Base Commit: {branch_base_commit}",
            f"Approver: {approver}",
            f"Approval Time: {approval_time}",
            "",
        ]
    )
    return "\n".join(lines)


def _emit_report(report: Report, *, as_json: bool, rolled_back: bool = False) -> None:
    if as_json:
        payload = json.loads(report.to_json())
        payload["rolled_back"] = rolled_back
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    if rolled_back:
        print("校验未通过，已将修改文件回滚至操作前状态：\n", file=sys.stderr)
    print(report.render())


def _modules_summary(writes: list[str]) -> str:
    paths = [item.split(" ", 1)[1] for item in writes if " " in item]
    if not paths:
        return "-"
    preview = ", ".join(paths[:3])
    return preview + (" ..." if len(paths) > 3 else "")


def approve_task(
    task_dir: Path,
    *,
    plan: str | None = None,
    conditions: str | None = None,
    approver: str | None = None,
    watchdog_override: bool | None = None,
    force: bool = False,
    yes: bool = False,
    as_json: bool = False,
) -> int:
    """Approve the latest Plan-vNN.md, generate ApprovalRecord.md, update ProjectBoard.md, and validate for worker."""
    resolved_dir = task_dir.resolve()
    if not resolved_dir.is_dir():
        raise UsageError(f"任务目录不存在：{task_dir}")
    if classify_task_id(resolved_dir.name) is None:
        raise UsageError(
            f"任务目录名非法：{resolved_dir.name}（应为 {TASK_ID_HINT} 或兼容旧格式 GD-YYYY-NNNN）"
        )

    latest_plan, _ = _find_latest(resolved_dir, PLAN_FILE_PATTERN)
    if latest_plan is None:
        raise UsageError(f"目录内缺少 Plan-vNN.md：{resolved_dir}")
    latest_ver = PLAN_FILE_PATTERN.match(latest_plan.name).group(1)  # type: ignore[union-attr]

    requested_ver = _normalize_plan_version(plan)
    if requested_ver is not None and requested_ver != latest_ver:
        raise UsageError(
            f"指定版本 v{requested_ver} 不是最新版本 v{latest_ver}（校验器始终校验最新 Plan）"
        )

    plan_text = _read(latest_plan)
    raw_status = _normalize_value(_field_value(plan_text, "Status") or "").upper()
    if raw_status == "NEED_INVESTIGATION":
        raise UsageError(f"{latest_plan.name} 当前 Status 为 NEED_INVESTIGATION，需先补料并定稿")
    if raw_status == "APPROVED" and not force:
        raise UsageError(f"{latest_plan.name} 已是 APPROVED；如需重新签批请传入 --force")
    if raw_status not in {"DRAFT", "IN_REVIEW", "APPROVED"}:
        raise UsageError(f"{latest_plan.name} Status 非法：{raw_status or '缺失'}")

    approval_path = resolved_dir / "ApprovalRecord.md"
    if approval_path.exists() and not force:
        raise UsageError("ApprovalRecord.md 已存在；如需覆盖请传入 --force")

    precheck = validate(resolved_dir, "planner")
    if not precheck.ok:
        if as_json:
            print(precheck.to_json())
        else:
            print(precheck.render())
        return 1

    writes, forbidden = _ordered_scope_from_plan(plan_text)
    workflow_version = _normalize_value(
        _field_value(plan_text, "Workflow Version") or WORKFLOW_VERSION
    )
    computer_use = _normalize_value(
        _field_value(plan_text, "Computer-Use Authorization") or "NONE"
    )
    branch_base_commit = _normalize_value(
        _field_value(plan_text, "Base Commit") or ""
    )
    project_root = _project_root_hint(resolved_dir)
    branch_name = _extract_branch_from_field(branch_base_commit, project_root)
    level_match = TASK_LEVEL_FIELD_RE.search(plan_text)
    task_level = f"L{level_match.group(1)}" if level_match else "L1"

    plan_ver_mode = _plan_verification_mode(plan_text)
    if watchdog_override is True:
        verification_mode = "AI_WATCHDOG"
    elif watchdog_override is False:
        verification_mode = "MACHINE_GATE"
    elif plan_ver_mode in VERIFICATION_MODES:
        verification_mode = plan_ver_mode
    else:
        verification_mode = "AI_WATCHDOG" if task_level in {"L2", "L3"} else "MACHINE_GATE"

    bp_mode = _plan_blueprint_mode(plan_text)
    blueprint_line: str | None = None
    if bp_mode == "LOCKED":
        bp_units, _, _ = _parse_plan_blueprint(plan_text)
        unit_list = ", ".join(unit["Unit"] for unit in bp_units)
        blueprint_line = f"LOCKED ({unit_list})"

    clean_conditions = conditions.strip() if conditions and conditions.strip() else "无"
    decision = "APPROVED WITH CONDITIONS" if clean_conditions != "无" else "APPROVED"
    final_approver = (
        approver.strip()
        if approver and approver.strip()
        else _default_approver(project_root)
    )
    approval_time = _now_display()

    summary = [
        f"=== 审批摘要：{resolved_dir.name} / v{latest_ver} ===",
        f"Decision         : {decision}",
        f"Verification Mode: {verification_mode}",
        f"Approver         : {final_approver}",
        f"Base Commit      : {branch_base_commit}",
        f"Computer-Use     : {computer_use}",
        f"Conditions       : {clean_conditions}",
        "Write Boundaries:",
        *[f"  - {item}" for item in writes],
        "Explicitly Forbidden:",
        *[f"  - {item}" for item in forbidden],
    ]
    if blueprint_line is not None:
        summary.append(f"Core Blueprint   : {blueprint_line}")
    _confirm_or_abort(summary, yes=yes, action_label="approve")

    board_path = project_root / BOARD_RELPATH
    snapshots = _snapshot_files([latest_plan, approval_path, board_path])
    updated_plan = _update_plan_for_approval(plan_text)
    approval_content = _render_approval_record(
        task_id=resolved_dir.name,
        plan_ver=latest_ver,
        workflow_version=workflow_version,
        decision=decision,
        verification_mode=verification_mode,
        writes=writes,
        forbidden=forbidden,
        computer_use=computer_use,
        blueprint_line=blueprint_line,
        conditions=clean_conditions,
        branch_base_commit=branch_base_commit,
        approver=final_approver,
        approval_time=approval_time,
    )

    try:
        latest_plan.write_text(updated_plan, encoding="utf-8")
        approval_path.write_text(approval_content, encoding="utf-8")

        post_report = validate(resolved_dir, "worker")
        if not post_report.ok:
            _restore_files(snapshots)
            _emit_report(post_report, as_json=as_json, rolled_back=True)
            return 1

        upsert_board_ticket(
            project_root,
            task_id=resolved_dir.name,
            level=task_level,
            status="EXECUTING",
            branch=branch_name,
            plan_version=f"v{latest_ver}",
            modules=_modules_summary(writes),
            summary=f"已批准 v{latest_ver}（{verification_mode}），施工中",
        )
        clear_board_attention(project_root, resolved_dir.name)
    except Exception:
        _restore_files(snapshots)
        raise

    if as_json:
        payload = json.loads(post_report.to_json())
        payload.update(
            {
                "action": "approve",
                "task_id": resolved_dir.name,
                "plan_version": f"v{latest_ver}",
                "decision": decision,
                "verification_mode": verification_mode,
                "approver": final_approver,
                "approval_time": approval_time,
                "approval_record": str(approval_path),
            }
        )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(post_report.render())
        print(
            f"\n已批准 {resolved_dir.name} / v{latest_ver}（{decision} · {verification_mode}）"
            "并生成 ApprovalRecord.md、刷新 ProjectBoard.md"
        )
    return 0


def _normalize_decision(raw: str) -> str:
    collapsed = re.sub(r"\s+", " ", raw.strip().replace("_", " ")).upper()
    if collapsed == "ACCEPT WITH FOLLOW UP":
        collapsed = "ACCEPT WITH FOLLOW-UP"
    if collapsed not in ACCEPTANCE_DECISIONS:
        raise UsageError(
            f"--decision 非法：{raw!r}（必须为 ACCEPT / ACCEPT_WITH_FOLLOW_UP / REJECT）"
        )
    return collapsed


def _parse_ac_overrides(values: list[str] | None) -> dict[str, str]:
    overrides: dict[str, str] = {}
    for item in values or []:
        if "=" not in item:
            raise UsageError(f"--ac 格式非法：{item!r}（应为 AC-02=PASS）")
        ac_id, result = item.split("=", 1)
        ac_key = ac_id.strip().upper()
        res_val = result.strip().upper()
        if not re.fullmatch(r"AC-\d{2,}", ac_key):
            raise UsageError(f"--ac 中 AC ID 非法：{ac_key!r}")
        if res_val not in AC_RESULTS:
            raise UsageError(
                f"--ac 结果非法：{res_val!r}（允许 {' / '.join(sorted(AC_RESULTS))}）"
            )
        overrides[ac_key] = res_val
    return overrides


def _update_acceptance_ac_table(
    text: str,
    updates: dict[str, str],
) -> tuple[str, list[tuple[str, str, str]]]:
    if not updates:
        return text, []
    marker = "## Diff & Boundary Audit"
    if marker in text:
        head, tail = text.split(marker, 1)
        has_marker = True
    else:
        head, tail = text, ""
        has_marker = False

    lines = head.splitlines(keepends=True)
    header_cols: list[str] | None = None
    ac_idx = -1
    res_idx = -1
    summary_idx = -1
    changes: list[tuple[str, str, str]] = []
    out_lines: list[str] = []

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|"):
            ending = line[len(line.rstrip("\r\n")) :]
            raw_cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            norm_cells = [_normalize_value(c) for c in raw_cells]
            if header_cols is None:
                if {"AC", "Result"}.issubset(norm_cells):
                    header_cols = norm_cells
                    ac_idx = norm_cells.index("AC")
                    res_idx = norm_cells.index("Result")
                    if "Output Summary" in norm_cells:
                        summary_idx = norm_cells.index("Output Summary")
                out_lines.append(line)
                continue
            if all(re.fullmatch(r":?-{3,}:?", c.replace(" ", "")) for c in norm_cells):
                out_lines.append(line)
                continue
            if len(raw_cells) == len(header_cols):
                ac_id = _normalize_value(raw_cells[ac_idx])
                if ac_id in updates:
                    old_val = _normalize_value(raw_cells[res_idx])
                    new_val = updates[ac_id]
                    raw_cells[res_idx] = new_val
                    if summary_idx >= 0:
                        current_summary = _normalize_value(raw_cells[summary_idx])
                        if current_summary in {"待 CEO 签收", "待 GUI/人工核验", "-", ""}:
                            raw_cells[summary_idx] = (
                                "CEO 已签收（PASS）"
                                if new_val == "PASS"
                                else f"CEO 复核（{new_val}）"
                            )
                    changes.append((ac_id, old_val, new_val))
                    out_lines.append("| " + " | ".join(raw_cells) + " |" + ending)
                    continue
        out_lines.append(line)

    new_head = "".join(out_lines)
    return (new_head + marker + tail if has_marker else new_head), changes


def _upsert_signoff_section(
    text: str,
    *,
    decision: str,
    signed_at: str,
    signer: str,
    note: str,
    changes: list[tuple[str, str, str]],
) -> str:
    section_lines = [
        "## CEO Final Sign-off",
        "",
        f"- Decision: {decision}",
        f"- Signed At: {signed_at}",
        f"- Signer: {signer}",
        f"- Note: {note}",
    ]
    if changes:
        section_lines.extend(
            [
                "",
                "| AC | Old | New | Time |",
                "| --- | --- | --- | --- |",
                *[
                    f"| {ac_id} | {old} | {new} | {signed_at} |"
                    for ac_id, old, new in changes
                ],
            ]
        )
    section_block = "\n".join(section_lines) + "\n"
    pattern = re.compile(r"^##\s*CEO Final Sign-off\b.*?(?=^##\s+|\Z)", re.MULTILINE | re.DOTALL)
    if pattern.search(text):
        return pattern.sub(section_block, text, count=1)
    return text.rstrip() + "\n\n" + section_block


_DEPENDENCY_MANIFEST_NAMES = frozenset(
    {
        "pyproject.toml",
        "uv.lock",
        "requirements.txt",
        "package.json",
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "cargo.toml",
        "go.mod",
        "manifest.json",
    }
)
_BUILD_CONFIG_NAMES = frozenset(
    {
        "pyproject.toml",
        "package.json",
        "vite.config.ts",
        "vite.config.js",
        "tsconfig.json",
        "makefile",
        "justfile",
        "pytest.ini",
        "ruff.toml",
    }
)
_SOURCE_ROOT_PREFIXES = (
    "src/",
    "frontend/src/",
    "app/",
    "lib/",
    "pkg/",
    "assets/scripts/",
)
_KNOWLEDGE_INIT_MARKERS: dict[str, tuple[str, ...]] = {
    "AgentContext/Knowledge/Architecture.md": ("<待填写>", "<用可观察行为描述核心定位。>"),
    "AgentContext/Knowledge/ModuleMap.md": ("`<path>`", "`<module>`"),
}


def _detect_knowledge_sync_hints(
    project_root: Path,
    business_changes: list[tuple[str, str]],
) -> list[dict[str, str]]:
    """0-token deterministic advisor flagging which AgentContext/Knowledge/ files may need syncing."""
    hints: list[dict[str, str]] = []
    seen_targets: set[str] = set()

    def _add(target: str, reason: str) -> None:
        if target not in seen_targets:
            seen_targets.add(target)
            hints.append({"file": target, "reason": reason})

    dep_hits: list[str] = []
    created_modules: list[str] = []
    build_hits: list[str] = []
    for status, rel_path in business_changes:
        norm = rel_path.replace("\\", "/")
        lower_name = Path(norm).name.lower()
        lower_path = norm.lower()
        if lower_name in _DEPENDENCY_MANIFEST_NAMES or lower_path.endswith("packages/manifest.json"):
            dep_hits.append(norm)
        if lower_name in _BUILD_CONFIG_NAMES:
            build_hits.append(norm)
        if status == "A" and any(lower_path.startswith(p) for p in _SOURCE_ROOT_PREFIXES):
            created_modules.append(norm)

    if dep_hits:
        _add(
            "AgentContext/Knowledge/Dependencies.md",
            f"检测到依赖清单变更（{', '.join(sorted(set(dep_hits))[:3])}）",
        )
    if created_modules:
        _add(
            "AgentContext/Knowledge/ModuleMap.md",
            f"新增 {len(created_modules)} 个源码模块（如 {created_modules[0]}）",
        )
        if len(created_modules) >= 3:
            _add(
                "AgentContext/Knowledge/Architecture.md",
                f"本次新增 {len(created_modules)} 个源码模块，建议核对分层与主数据流是否变化",
            )
    if build_hits:
        _add(
            "AgentContext/Knowledge/BuildAndTest.md",
            f"构建/测试配置变更（{', '.join(sorted(set(build_hits))[:3])}），建议核对门禁真值命令",
        )

    for rel, markers in _KNOWLEDGE_INIT_MARKERS.items():
        path = project_root / rel
        if not path.is_file():
            continue
        content = path.read_text(encoding="utf-8", errors="replace")
        if any(m in content for m in markers):
            _add(rel, "仍为空白初始化模板占位符，建议首次回填以避免 Planner 重复全仓扫描")

    return hints


def _extract_violations_count(acceptance_text: str) -> int:
    total = 0
    for key in ("Boundary Violations", "Forbidden Hits"):
        val = _normalize_value(_field_value(acceptance_text, key) or "0")
        match = re.search(r"\d+", val)
        if match:
            total += int(match.group(0))
    return total


def accept_task(
    task_dir: Path,
    *,
    decision: str,
    note: str | None = None,
    ac_overrides: list[str] | None = None,
    l0: bool = False,
    force: bool = False,
    yes: bool = False,
    as_json: bool = False,
) -> int:
    """Record CEO final decision in Acceptance.md, run archive validation, and update ProjectBoard + Metrics."""
    resolved_dir = task_dir.resolve()
    if not resolved_dir.is_dir():
        raise UsageError(f"任务目录不存在：{task_dir}")
    if classify_task_id(resolved_dir.name) is None:
        raise UsageError(
            f"任务目录名非法：{resolved_dir.name}（应为 {TASK_ID_HINT} 或兼容旧格式 GD-YYYY-NNNN）"
        )

    canonical_decision = _normalize_decision(decision)
    acceptance_path = resolved_dir / "Acceptance.md"
    if not acceptance_path.is_file():
        raise UsageError(f"缺少 Acceptance.md（请先运行 workflow-cli.py verify）：{acceptance_path}")

    text = _read(acceptance_path)
    existing_decision = _extract_ceo_decision(text)
    if (
        existing_decision is not None
        and "/" not in existing_decision
        and not _is_placeholder_value(existing_decision)
        and existing_decision.upper() in ACCEPTANCE_DECISIONS
        and not force
    ):
        raise UsageError(
            f"Acceptance.md 已有 CEO 决定（{existing_decision}）；如需覆盖请传入 --force"
        )

    contracts, _, parse_errors = _parse_acceptance_contract(text)
    if parse_errors:
        raise UsageError("Acceptance.md 结构有误，无法自动签收：" + "；".join(parse_errors))

    parsed_overrides = _parse_ac_overrides(ac_overrides)
    for ac_id in parsed_overrides:
        row = contracts.get(ac_id)
        if row is None:
            raise UsageError(f"--ac 指定的 {ac_id} 不在 Acceptance.md 表格中")
        if row["Executor"] != "CEO":
            raise UsageError(
                f"--ac 不能修改非 CEO 执行项 {ac_id}（Executor={row['Executor']}）"
            )

    planned_updates: dict[str, str] = {}
    auto_result = "FAIL" if canonical_decision == "REJECT" else "PASS"
    for ac_id, row in contracts.items():
        if ac_id in parsed_overrides:
            planned_updates[ac_id] = parsed_overrides[ac_id]
        elif row["Class"] == "CEO_MANUAL_ACCEPTANCE":
            planned_updates[ac_id] = auto_result

    machine_verdict = _normalize_value(_field_value(text, "Machine Gate Verdict") or "")
    clean_note = note.strip() if note and note.strip() else "无"
    signed_at = _now_display()
    project_root = _project_root_hint(resolved_dir)
    signer = _default_approver(project_root)

    summary = [
        f"=== 终审验收摘要：{resolved_dir.name} ===",
        f"Machine Verdict: {machine_verdict or '未注明'}",
        f"CEO 决定       : {canonical_decision}",
        f"Signer         : {signer}",
        f"Note           : {clean_note}",
    ]
    if machine_verdict.upper() == "FAIL" and canonical_decision != "REJECT":
        summary.insert(
            1,
            "[WARNING] Machine Gate Verdict 为 FAIL，请确认是否仍由 CEO 拍板签收！",
        )
    if planned_updates:
        summary.append("AC Result 变更：")
        for ac_id, new_res in planned_updates.items():
            old_res = contracts[ac_id]["Result"]
            summary.append(f"  - {ac_id}: {old_res} -> {new_res}")
    _confirm_or_abort(summary, yes=yes, action_label="accept")

    board_path = project_root / BOARD_RELPATH
    metrics_path = project_root / METRICS_RELPATH
    snapshots = _snapshot_files([acceptance_path, board_path, metrics_path])

    updated = text
    if _field_value(updated, "Workflow Version") is None:
        updated = re.sub(
            r"^(Task ID[:：][^\n]*)$",
            rf"\1\nWorkflow Version: {WORKFLOW_VERSION}",
            updated,
            count=1,
            flags=re.MULTILINE,
        )
    updated, changes = _update_acceptance_ac_table(updated, planned_updates)
    updated = _upsert_signoff_section(
        updated,
        decision=canonical_decision,
        signed_at=signed_at,
        signer=signer,
        note=clean_note,
        changes=changes,
    )
    try:
        acceptance_path.write_text(updated, encoding="utf-8")

        post_report = validate(resolved_dir, "archive", l0=l0)
        if not post_report.ok:
            _restore_files(snapshots)
            _emit_report(post_report, as_json=as_json, rolled_back=True)
            return 1

        # Compute objective metrics and auto-update ProjectBoard + Workflow/Metrics.md
        plan_path, _ = _find_latest(resolved_dir, PLAN_FILE_PATTERN)
        exec_path, _ = _find_latest(resolved_dir, EXEC_REPORT_PATTERN)
        if plan_path is not None:
            plan_ver_num = int(PLAN_FILE_PATTERN.match(plan_path.name).group(1))  # type: ignore[union-attr]
            plan_ver = f"v{plan_ver_num:02d}"
            first_pass_approve = "YES" if plan_ver_num == 1 else "NO"
            level_match = TASK_LEVEL_FIELD_RE.search(_read(plan_path))
            task_level = f"L{level_match.group(1)}" if level_match else ("L0" if l0 else "L1")
        else:
            plan_ver = "L0-mini"
            first_pass_approve = "N/A"
            task_level = "L0"

        if exec_path is not None:
            attempt_num = int(EXEC_REPORT_PATTERN.match(exec_path.name).group(1))  # type: ignore[union-attr]
            attempt_label = f"A0{attempt_num}"
        elif l0:
            attempt_num = 1
            attempt_label = "L0"
        else:
            attempt_num = 0
            attempt_label = "-"

        accepted_ok = canonical_decision in {"ACCEPT", "ACCEPT WITH FOLLOW-UP"}
        first_pass_worker = "YES" if (attempt_num == 1 and accepted_ok) else "NO"
        violations = _extract_violations_count(updated)
        ver_mode = _effective_verification_mode(resolved_dir, l0=l0)
        board_summary = (
            canonical_decision
            if clean_note == "无"
            else f"{canonical_decision}: {clean_note}"
        )
        board_modules: str | None = None
        diff_audit = audit_git_diff(resolved_dir, l0=l0)
        if plan_path is None:
            if diff_audit.business_changes:
                changed_paths = sorted({p for _, p in diff_audit.business_changes})
                preview = ", ".join(changed_paths[:3])
                board_modules = preview + (" ..." if len(changed_paths) > 3 else "")
            else:
                brief_path = resolved_dir / "TaskBrief.md"
                if brief_path.is_file():
                    l0_scopes, _, _ = _parse_l0_scope(_read(brief_path))
                    if l0_scopes:
                        board_modules = _modules_summary(l0_scopes)

        if accepted_ok:
            upsert_board_ticket(
                project_root,
                task_id=resolved_dir.name,
                level=task_level,
                status="ARCHIVED",
                plan_version=plan_ver,
                modules=board_modules,
                summary=board_summary,
            )
            clear_board_attention(project_root, resolved_dir.name)
        else:
            upsert_board_ticket(
                project_root,
                task_id=resolved_dir.name,
                level=task_level,
                status="REJECTED",
                plan_version=plan_ver,
                modules=board_modules,
                summary=f"REJECT: {clean_note}" if clean_note != "无" else "REJECT",
            )
            upsert_board_attention(
                project_root,
                item="任务已驳回",
                task_id=resolved_dir.name,
                status="REJECTED",
                prompt=f"驳回原因：{clean_note}",
            )

        append_metrics_row(
            project_root,
            task_id=resolved_dir.name,
            level=task_level,
            plan_version=plan_ver,
            first_pass_approve=first_pass_approve,
            attempt=attempt_label,
            first_pass_worker=first_pass_worker,
            violations=violations,
            verification_mode="L0" if l0 else ver_mode,
            decision=canonical_decision,
        )
        knowledge_sync_hints = (
            _detect_knowledge_sync_hints(project_root, diff_audit.business_changes)
            if accepted_ok
            else []
        )
    except Exception:
        _restore_files(snapshots)
        raise

    if as_json:
        payload = json.loads(post_report.to_json())
        payload.update(
            {
                "action": "accept",
                "task_id": resolved_dir.name,
                "decision": canonical_decision,
                "signer": signer,
                "signed_at": signed_at,
                "ac_changes": [
                    {"ac": ac_id, "old": old, "new": new}
                    for ac_id, old, new in changes
                ],
                "metrics_recorded": True,
                "knowledge_sync_hints": knowledge_sync_hints,
            }
        )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(post_report.render())
        print(
            f"\n已完成 {resolved_dir.name} 终审签收（{canonical_decision}），"
            "已自动更新 ProjectBoard.md 与 Workflow/Metrics.md"
        )
        if accepted_ok:
            if knowledge_sync_hints:
                print("\n[Knowledge Sync 建议] 检测到静态知识可能变更，建议按需唤醒独立 Secretary 回填：")
                for hint in knowledge_sync_hints:
                    print(f"  - {hint['file']}：{hint['reason']}")
            else:
                print("静态知识无明显结构变更，无需唤醒 Secretary。")
    return 0


def add_approve_arguments(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Register approve / task approve subcommand arguments."""
    parser.add_argument("task_dir", help="任务 ID（如 tsk-01）或任务目录路径")
    parser.add_argument("-p", "--project", help="可选项目根目录（传入纯 Task ID 时用于定位）")
    parser.add_argument("--plan", help="指定 Plan 版本（必须为最新版，如 v01）")
    parser.add_argument("--conditions", help="附加审批约束（传入则 Decision 为 APPROVED WITH CONDITIONS）")
    parser.add_argument("--approver", help="批准人（默认 git config user.name 或 CEO）")
    wd_group = parser.add_mutually_exclusive_group()
    wd_group.add_argument(
        "--watchdog",
        dest="watchdog_override",
        action="store_true",
        default=None,
        help="强制开启 L2 独立 Watchdog 语义审计（AI_WATCHDOG）",
    )
    wd_group.add_argument(
        "--no-watchdog",
        dest="watchdog_override",
        action="store_false",
        default=None,
        help="免除独立 Watchdog，仅走机器门禁（MACHINE_GATE）",
    )
    parser.add_argument("-f", "--force", action="store_true", help="覆盖已有 ApprovalRecord 或已批准 Plan")
    parser.add_argument("-y", "--yes", action="store_true", help="跳过交互确认直接写入")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    return parser


def run_approve_args(args: argparse.Namespace) -> int:
    resolved_task = resolve_task_dir_arg(args.task_dir, project=getattr(args, "project", None))
    return approve_task(
        resolved_task,
        plan=args.plan,
        conditions=args.conditions,
        approver=args.approver,
        watchdog_override=args.watchdog_override,
        force=bool(args.force),
        yes=bool(args.yes),
        as_json=bool(args.json),
    )


def add_accept_arguments(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Register accept / task accept subcommand arguments."""
    parser.add_argument("task_dir", help="任务 ID（如 tsk-01）或任务目录路径")
    parser.add_argument("-p", "--project", help="可选项目根目录（传入纯 Task ID 时用于定位）")
    parser.add_argument(
        "-d",
        "--decision",
        required=True,
        help="ACCEPT | ACCEPT_WITH_FOLLOW_UP | REJECT",
    )
    parser.add_argument("--note", help="CEO 验收备注 / 后续动作说明")
    parser.add_argument(
        "--ac",
        action="append",
        dest="ac_overrides",
        default=[],
        help="显式覆盖 CEO 执行项结果，如 --ac AC-02=FAIL（可多次传入）",
    )
    parser.add_argument(
        "-l",
        "--level",
        dest="level",
        help="任务等级 L0|L1|L2|L3（L0 启用快速通道签收）",
    )
    parser.add_argument("--l0", action="store_true", help="L0 快速通道（兼容旧别名）")
    parser.add_argument("-f", "--force", action="store_true", help="覆盖已有的用户决定")
    parser.add_argument("-y", "--yes", action="store_true", help="跳过交互确认直接写入")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    return parser


def run_accept_args(args: argparse.Namespace) -> int:
    try:
        l0 = resolve_l0_flag(bool(args.l0), getattr(args, "level", None))
    except ValueError as exc:
        raise UsageError(str(exc)) from exc
    resolved_task = resolve_task_dir_arg(args.task_dir, project=getattr(args, "project", None))
    return accept_task(
        resolved_task,
        decision=args.decision,
        note=args.note,
        ac_overrides=args.ac_overrides,
        l0=l0,
        force=bool(args.force),
        yes=bool(args.yes),
        as_json=bool(args.json),
    )
