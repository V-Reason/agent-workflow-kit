"""Zero-token zero-trust machine verification gate (`workflow-cli.py verify`)."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import WORKFLOW_VERSION
from .errors import UsageError
from .ledger import clear_board_attention, upsert_board_attention, upsert_board_ticket
from .task_id import TASK_ID_HINT, classify_task_id, resolve_l0_flag, resolve_task_dir_arg
from .validate_handover import (
    PLAN_FILE_PATTERN,
    TASK_LEVEL_FIELD_RE,
    DiffAuditResult,
    _effective_verification_mode,
    _find_latest,
    _parse_l0_contract,
    _parse_plan_blueprint,
    _parse_plan_gate_matrix,
    _plan_blueprint_mode,
    _project_root_for_task,
    _read,
    audit_git_diff,
    validate,
)


@dataclass(frozen=True)
class GateRunResult:
    ac_id: str
    ac_class: str
    executor: str
    command: str
    exit_code: str
    result: str
    summary: str

    def to_dict(self) -> dict[str, str]:
        return {
            "ac": self.ac_id,
            "class": self.ac_class,
            "executor": self.executor,
            "command": self.command,
            "exit_code": self.exit_code,
            "result": self.result,
            "summary": self.summary,
        }


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


_ANSI_RE = re.compile(
    r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]"
)
_SUMMARY_HINT_RE = re.compile(
    r"(?:\b\d+\s+(?:passed|failed|skipped|errors?)\b|\b(?:tests?|test files?)\s+\d+\s+passed\b|"
    r"\b(?:all checks passed|already formatted|built in|doctor ok|success|ok)\b)",
    re.IGNORECASE,
)


def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text)


def _sanitize_md(text: str, max_len: int = 120) -> str:
    cleaned = re.sub(r"\s+", " ", _strip_ansi(text).replace("|", "/").strip())
    if len(cleaned) > max_len:
        return cleaned[: max_len - 3] + "..."
    return cleaned or "-"


def _format_cmd_cell(command: str, max_len: int = 156) -> str:
    if command == "MANUAL":
        return "MANUAL"
    return f"`{_sanitize_md(command, max_len)}`"


def _extract_gate_command(raw_gate: str) -> str | None:
    """Return executable shell command, or None if explicitly marked MANUAL:."""
    stripped = raw_gate.strip()
    if re.match(r"^MANUAL\s*[:：]", stripped, re.IGNORECASE):
        return None
    backtick = re.search(r"`([^`]+)`", stripped)
    if backtick:
        cmd = backtick.group(1).strip()
        return cmd or None
    return stripped or None


def _summarize_output(stdout: str, stderr: str, returncode: int) -> str:
    cleaned = _strip_ansi(stdout + "\n" + stderr)
    lines = [line.strip() for line in cleaned.splitlines() if line.strip()]
    if not lines:
        return f"exit {returncode}"
    window = lines[-15:]
    preferred: str | None = None
    for candidate in reversed(window):
        if _SUMMARY_HINT_RE.search(candidate):
            preferred = candidate
            break
    summary_line = preferred or lines[-1]
    return _sanitize_md(f"exit {returncode}: {summary_line}")


def _run_gate_command(command: str, cwd: Path, timeout: int) -> tuple[str, str, str]:
    try:
        completed = subprocess.run(
            command,
            shell=True,
            cwd=cwd,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return "TIMEOUT", "FAIL", f"命令超时（>{timeout}s）"
    except OSError as exc:
        return "ERR", "FAIL", _sanitize_md(f"执行失败：{exc}")

    rc = completed.returncode
    result = "PASS" if rc == 0 else "FAIL"
    return str(rc), result, _summarize_output(completed.stdout, completed.stderr, rc)


def _render_acceptance(
    *,
    task_id: str,
    plan_ver: str,
    verification_mode: str,
    verified_at: str,
    audit: DiffAuditResult,
    gate_results: list[GateRunResult],
    verdict: str,
    locked_blueprint_units: list[dict[str, str]],
) -> str:
    base_display = audit.base_commit or "UNKNOWN"
    lines = [
        f"# ACCEPTANCE — {task_id}",
        "",
        f"Task ID: {task_id} / Plan Version: {plan_ver} / Workflow Version: {WORKFLOW_VERSION}",
        f"Verification Mode: {verification_mode}",
        f"Verified At: {verified_at}",
        f"Base Commit: {base_display}",
        "",
        "## Machine Gate Results",
        "",
        "| AC | Class | Executor | Command | Exit Code | Result | Output Summary |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for item in gate_results:
        lines.append(
            f"| {item.ac_id} | {item.ac_class} | {item.executor} | "
            f"{_format_cmd_cell(item.command, 156)} | {item.exit_code} | {item.result} | "
            f"{_sanitize_md(item.summary)} |"
        )

    lines.extend(
        [
            "",
            "## Diff & Boundary Audit",
            "",
            f"- Base Commit: {base_display}",
            f"- Changed Business Files: {len(audit.business_changes)}",
            f"- Boundary Violations: {len(audit.outside_boundary)}",
            f"- Forbidden Hits: {len(audit.forbidden_hits)}",
        ]
    )
    if audit.note:
        lines.append(f"- Audit Note: {audit.note}")
    if audit.forbidden_hits:
        lines.append(f"- Forbidden Paths: {', '.join(audit.forbidden_hits)}")
    if audit.outside_boundary:
        lines.append(f"- Outside Boundary: {', '.join(audit.outside_boundary)}")

    lines.extend(
        [
            "",
            "### Unplanned Change Review",
            "",
            "| Path | Decision | Reason |",
            "| --- | --- | --- |",
        ]
    )
    if audit.unplanned_in_boundary:
        for path in audit.unplanned_in_boundary:
            lines.append(f"| {path} | PENDING_REVIEW | 边界内未在 Planned Writes 列出，待审阅 |")
    else:
        lines.append("| none | NOT APPLICABLE | 无边界内未计划改动 |")

    lines.extend(["", f"Machine Gate Verdict: {verdict}", ""])

    lines.append("## Semantic Audit (L2 Watchdog)")
    lines.append("")
    if verification_mode == "AI_WATCHDOG":
        lines.extend(
            [
                "- Status: PENDING_WATCHDOG",
                "- Auditor: <独立只读 Watchdog 填写>",
                "- Blueprint Fidelity: <待核验或 N/A>",
                "- Test Integrity: <核验无删减/弱化断言/永真 Mock>",
                "- Runtime & Lifecycle Risks: <核验资源释放/并发/反序列化>",
            ]
        )
        if locked_blueprint_units:
            lines.extend(
                [
                    "",
                    "### Blueprint Fidelity Review",
                    "",
                    "| Unit | Decision | Evidence |",
                    "| --- | --- | --- |",
                ]
            )
            for unit in locked_blueprint_units:
                lines.append(f"| {unit['Unit']} | <INTACT / COSMETIC_ONLY / VIOLATION> | <DIFF + TEST_RESULT> |")
    else:
        lines.extend(
            [
                "- Status: NOT REQUIRED (MACHINE_GATE)",
                "- Auditor: N/A",
                "- Blueprint Fidelity: N/A",
                "- Test Integrity: N/A",
                "- Runtime & Lifecycle Risks: N/A",
            ]
        )

    lines.extend(
        [
            "",
            "## CEO Final Sign-off",
            "",
            "- Decision: PENDING",
            "- Signed At: <待 CEO accept 填写>",
            "- Signer: <待 CEO accept 填写>",
            "- Note: <待填写>",
            "",
        ]
    )
    return "\n".join(lines)


def verify_task(
    task_dir: Path,
    *,
    l0: bool = False,
    timeout: int = 300,
    dry_run: bool = False,
    as_json: bool = False,
) -> int:
    """Run 0-token machine verification gate and emit structured Acceptance.md draft."""
    resolved_dir = task_dir.resolve()
    if not resolved_dir.is_dir():
        raise UsageError(f"任务目录不存在：{task_dir}")
    if classify_task_id(resolved_dir.name) is None:
        raise UsageError(
            f"任务目录名非法：{resolved_dir.name}（应为 {TASK_ID_HINT} 或兼容旧格式 GD-YYYY-NNNN）"
        )
    project_root = _project_root_for_task(resolved_dir)
    if project_root is None:
        raise UsageError("无法定位 v5.0 项目根（缺少 AgentContext/Workflow/WorkflowLock.toml）")

    # Structural pre-check (excluding Diff Scope so verify itself records violations into Acceptance.md)
    precheck = validate(resolved_dir, "watchdog", l0=l0)
    structural_fails = [
        check for check in precheck.fails if not check.item.startswith("8.")
    ]
    if structural_fails:
        if as_json:
            print(precheck.to_json())
        else:
            print(precheck.render())
        return 1

    plan_path, _ = _find_latest(resolved_dir, PLAN_FILE_PATTERN)
    plan_text = _read(plan_path) if plan_path is not None else ""
    if plan_path is not None:
        plan_ver = "v" + PLAN_FILE_PATTERN.match(plan_path.name).group(1)  # type: ignore[union-attr]
        contracts, parse_errors = _parse_plan_gate_matrix(plan_text)
        if parse_errors:
            raise UsageError("Plan 第 5 章 Gate Matrix 解析失败：" + "；".join(parse_errors))
        level_match = TASK_LEVEL_FIELD_RE.search(plan_text)
        task_level = f"L{level_match.group(1)}" if level_match else ("L0" if l0 else "L1")
    else:
        plan_ver = "L0-mini"
        brief_text = _read(resolved_dir / "TaskBrief.md")
        l0_contract = _parse_l0_contract(brief_text)
        contracts = [l0_contract] if l0_contract is not None else []
        task_level = "L0"

    verification_mode = _effective_verification_mode(resolved_dir, l0=l0)
    locked_units: list[dict[str, str]] = []
    if not l0 and plan_text and _plan_blueprint_mode(plan_text) == "LOCKED":
        locked_units, _, _ = _parse_plan_blueprint(plan_text)

    gate_results: list[GateRunResult] = []
    has_manual_automatable = False
    auto_total = sum(
        1
        for row in contracts
        if row["Class"] == "WORKER_AUTOMATABLE"
        and row["Executor"] == "WORKER"
        and _extract_gate_command(row["Gate Command / Criterion"]) is not None
    )
    auto_index = 0
    for row in contracts:
        ac_id = row["AC"]
        ac_class = row["Class"]
        executor = row["Executor"]
        raw_gate = row["Gate Command / Criterion"]

        if ac_class == "WORKER_AUTOMATABLE" and executor == "WORKER":
            cmd = _extract_gate_command(raw_gate)
            if cmd is None:
                has_manual_automatable = True
                gate_results.append(
                    GateRunResult(
                        ac_id=ac_id,
                        ac_class=ac_class,
                        executor=executor,
                        command="MANUAL",
                        exit_code="-",
                        result="MANUAL",
                        summary="显式标记 MANUAL，待人工/Watchdog核验",
                    )
                )
            elif dry_run:
                gate_results.append(
                    GateRunResult(
                        ac_id=ac_id,
                        ac_class=ac_class,
                        executor=executor,
                        command=cmd,
                        exit_code="-",
                        result="NOT RUN",
                        summary="DRY RUN 未执行",
                    )
                )
            else:
                auto_index += 1
                if not as_json:
                    print(
                        f"[{auto_index}/{auto_total}] Running {ac_id}: {_sanitize_md(cmd, 80)} ...",
                        file=sys.stderr,
                        flush=True,
                    )
                t0 = time.monotonic()
                exit_code, result, summary = _run_gate_command(cmd, project_root, timeout)
                elapsed = time.monotonic() - t0
                if not as_json:
                    print(
                        f"[{auto_index}/{auto_total}] {ac_id} -> {result} ({elapsed:.1f}s)",
                        file=sys.stderr,
                        flush=True,
                    )
                gate_results.append(
                    GateRunResult(
                        ac_id=ac_id,
                        ac_class=ac_class,
                        executor=executor,
                        command=cmd,
                        exit_code=exit_code,
                        result=result,
                        summary=summary,
                    )
                )
        else:
            note = "待 CEO 签收" if ac_class == "CEO_MANUAL_ACCEPTANCE" else "待 GUI/人工核验"
            gate_results.append(
                GateRunResult(
                    ac_id=ac_id,
                    ac_class=ac_class,
                    executor=executor,
                    command="MANUAL",
                    exit_code="-",
                    result="MANUAL",
                    summary=note,
                )
            )

    audit = audit_git_diff(resolved_dir, l0=l0)
    any_gate_fail = any(item.result == "FAIL" for item in gate_results)
    any_boundary_fail = bool(audit.forbidden_hits or audit.outside_boundary)

    if any_gate_fail or any_boundary_fail:
        verdict = "FAIL"
    elif audit.note or audit.unplanned_in_boundary or has_manual_automatable:
        verdict = "PASS WITH WARNINGS"
    else:
        verdict = "PASS"

    verified_at = _now_iso()
    acceptance_path = resolved_dir / "Acceptance.md"
    acceptance_text = _render_acceptance(
        task_id=resolved_dir.name,
        plan_ver=plan_ver,
        verification_mode=verification_mode,
        verified_at=verified_at,
        audit=audit,
        gate_results=gate_results,
        verdict=verdict,
        locked_blueprint_units=locked_units,
    )

    if not dry_run:
        acceptance_path.write_text(acceptance_text, encoding="utf-8")
        if verdict == "FAIL":
            upsert_board_ticket(
                project_root,
                task_id=resolved_dir.name,
                level=task_level,
                status="VERIFY_FAILED",
                plan_version=plan_ver,
                summary="verify FAIL：门禁或边界未通过",
            )
            upsert_board_attention(
                project_root,
                item="机器门禁失败",
                task_id=resolved_dir.name,
                status="VERIFY_FAILED",
                prompt="查看 Acceptance.md 失败项，交 Worker 修复或重审",
            )
        elif verification_mode == "AI_WATCHDOG":
            upsert_board_ticket(
                project_root,
                task_id=resolved_dir.name,
                level=task_level,
                status="WATCHDOG_AUDIT",
                plan_version=plan_ver,
                summary=f"verify {verdict}，待 L2 Watchdog 只读语义审计",
            )
            upsert_board_attention(
                project_root,
                item="待 L2 语义审计",
                task_id=resolved_dir.name,
                status="WATCHDOG_AUDIT",
                prompt="唤醒独立 Watchdog 审阅 Acceptance.md 后再 accept",
            )
        else:
            upsert_board_ticket(
                project_root,
                task_id=resolved_dir.name,
                level=task_level,
                status="CEO_ACCEPTANCE",
                plan_version=plan_ver,
                summary=f"verify {verdict}（MACHINE_GATE），待 CEO 签收",
            )
            accept_cmd = (
                f"python scripts/workflow-cli.py task accept {resolved_dir.name} -d ACCEPT"
                + (" -l L0" if l0 else "")
            )
            upsert_board_attention(
                project_root,
                item="待 CEO 终审签收",
                task_id=resolved_dir.name,
                status="CEO_ACCEPTANCE",
                prompt=f"运行 {accept_cmd}",
            )
            if verdict == "PASS" and not any(g.result == "MANUAL" for g in gate_results):
                # Keep the attention prompt pointing CEO to accept
                pass

    payload = {
        "ok": verdict != "FAIL",
        "action": "verify",
        "task_id": resolved_dir.name,
        "plan_version": plan_ver,
        "verification_mode": verification_mode,
        "verdict": verdict,
        "verified_at": verified_at,
        "dry_run": dry_run,
        "acceptance_path": str(acceptance_path),
        "gates": [g.to_dict() for g in gate_results],
        "diff_audit": {
            "status": audit.status,
            "base_commit": audit.base_commit,
            "changed_business_files": len(audit.business_changes),
            "boundary_violations": audit.outside_boundary,
            "forbidden_hits": audit.forbidden_hits,
            "unplanned_in_boundary": audit.unplanned_in_boundary,
            "note": audit.note,
        },
    }
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"机器门禁验证：{resolved_dir.name}（{verification_mode}）")
        print("-" * 64)
        for g in gate_results:
            print(f"[{g.result}] {g.ac_id} ({g.ac_class}) - {g.summary}")
        print(
            f"[DIFF] 业务改动 {len(audit.business_changes)} 个 / "
            f"越界 {len(audit.outside_boundary)} / Forbidden {len(audit.forbidden_hits)} / "
            f"未计划 {len(audit.unplanned_in_boundary)}"
        )
        if audit.note:
            print(f"[WARN] {audit.note}")
        print("-" * 64)
        print(f"Machine Gate Verdict: {verdict}")
        if dry_run:
            print("DRY RUN：未写入 Acceptance.md 与 ProjectBoard.md")
        else:
            print(f"已写入：{acceptance_path}")
            if verdict != "FAIL":
                if verification_mode == "AI_WATCHDOG":
                    print("下一步：唤醒独立 L2 Watchdog 完成只读语义审计，随后运行 accept")
                else:
                    accept_cmd = (
                        f"python scripts/workflow-cli.py task accept {resolved_dir.name} -d ACCEPT"
                        + (" -l L0" if l0 else "")
                    )
                    print(f"下一步：CEO 运行 {accept_cmd}")
    return 0 if verdict != "FAIL" else 1


def add_verify_arguments(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Register verify / task verify subcommand arguments."""
    parser.add_argument("task_dir", help="任务 ID（如 tsk-01）或任务目录路径")
    parser.add_argument("-p", "--project", help="可选项目根目录（传入纯 Task ID 时用于定位）")
    parser.add_argument(
        "-l",
        "--level",
        dest="level",
        help="任务等级 L0|L1|L2|L3（L0 启用快速通道规则）",
    )
    parser.add_argument("--l0", action="store_true", help="L0 快速通道（兼容旧别名）")
    parser.add_argument(
        "--timeout",
        type=int,
        default=300,
        help="单条门禁命令超时秒数（默认 300）",
    )
    parser.add_argument("-n", "--dry-run", action="store_true", help="仅解析命令与 Diff，不执行也不写文件")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    return parser


def run_verify_args(args: argparse.Namespace) -> int:
    try:
        l0 = resolve_l0_flag(bool(args.l0), getattr(args, "level", None))
    except ValueError as exc:
        raise UsageError(str(exc)) from exc
    resolved_task = resolve_task_dir_arg(args.task_dir, project=getattr(args, "project", None))
    return verify_task(
        resolved_task,
        l0=l0,
        timeout=int(args.timeout),
        dry_run=bool(args.dry_run),
        as_json=bool(args.json),
    )
