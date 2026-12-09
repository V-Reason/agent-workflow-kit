#!/usr/bin/env python3
"""validate_handover.py - v5.0 handover, evidence, blueprint and Git-scope validator."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path, PurePath
from typing import Callable

try:
    from . import WORKFLOW_VERSION
    from .lockfile import LOCK_PATH, PROFILE_PATH, legacy_context_error
    from .task_id import (
        TASK_ID_HINT,
        classify_task_id,
        legacy_warning,
        resolve_l0_flag,
        resolve_task_dir_arg,
        task_id_in_text,
    )
except ImportError:  # pragma: no cover - direct script execution fallback
    if str(Path(__file__).resolve().parents[1]) not in sys.path:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from workflow_kit import WORKFLOW_VERSION
    from workflow_kit.lockfile import LOCK_PATH, PROFILE_PATH, legacy_context_error
    from workflow_kit.task_id import (
        TASK_ID_HINT,
        classify_task_id,
        legacy_warning,
        resolve_l0_flag,
        resolve_task_dir_arg,
        task_id_in_text,
    )

PLAN_FILE_PATTERN = re.compile(r"^Plan-v(\d{2})\.md$")
EXEC_REPORT_PATTERN = re.compile(r"^ExecutionReport-A0([1-3])\.md$")
ROUND_DIR_PATTERN = re.compile(r"^Round(\d{2})$")
MANIFEST_ENTRY_RE = re.compile(
    r"^\|\s*`?(?P<staged>[^|`]+?)`?\s*\|\s*(?P<layer>L[0123])\s*\|"
    r"\s*`?(?P<source>[^|`]+?)`?\s*\|\s*(?P<tokens>\d+)\s*\|"
    r"\s*(?P<sha256>[0-9a-f]{64})\s*\|$"
)
COMMIT_HEX_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")
COMMIT_TS_RE = re.compile(r"\d{4}-\d{2}-\d{2}([T ]\d{1,2}:\d{2}(:\d{2})?)?")
PLAN_VERSION_FIELD_RE = re.compile(r"Plan\s*Version[:：]?\s*v?(\d{2})", re.IGNORECASE)
TASK_LEVEL_FIELD_RE = re.compile(r"Task\s*Level[:：]?\s*L(\d)", re.IGNORECASE)
CONCLUSION_LINE_RE = re.compile(
    r"^(?:[-*]\s+)?(?:\*\*)?Conclusion(?:\*\*)?[:：][ \t]*(.+?)[ \t]*$",
    re.MULTILINE,
)
APPROVAL_DECISION_LINE_RE = re.compile(
    r"^(?:[-*]\s+)?(?:\*\*)?Decision(?:\*\*)?[:：][ \t]*(.+?)[ \t]*$",
    re.MULTILINE,
)

TASK_BRIEF_SECTIONS = [
    "1. Objective & Background",
    "2. Current State & Problem",
    "3. Non-goals",
    "4. Constraints & References",
]
TASK_BRIEF_LINE_SOFT_CAP = 40

PLAN_SECTIONS = [
    "0. Metadata",
    "1. Objective & Non-goals",
    "2. Proposed Design",
    "3. File Scope",
    "4. Execution Steps",
    "5. Acceptance & Gate Matrix",
    "6. Risks & Rollback",
]
EXEC_REPORT_SECTIONS = [
    "1. Preflight & Actual Changes",
    "2. Gate & AC Evidence",
    "3. Deviations & Remaining Issues",
    "4. Rollback",
]
RECON_SECTIONS = [
    "1. Scope",
    "2. Repo Map Check",
    "3. Key Files",
    "4. Interface Facts",
    "5. Risks",
    "6. Evidence",
]

PLAN_ALLOWED_STATUSES_PLANNER = {"DRAFT", "NEED_INVESTIGATION", "IN_REVIEW", "APPROVED"}
PLAN_ALLOWED_STATUSES_WORKER = {"APPROVED"}
CONCLUSION_ENUM = {"PASS", "PASS WITH WARNINGS", "FAIL", "BLOCKED", "NOT RUN"}
ACCEPTANCE_DECISIONS = {"ACCEPT", "ACCEPT WITH FOLLOW-UP", "REJECT"}
APPROVAL_DECISIONS = {"APPROVED", "APPROVED WITH CONDITIONS"}
VERIFICATION_MODES = {"MACHINE_GATE", "AI_WATCHDOG"}
AC_CLASSES = {
    "WORKER_AUTOMATABLE",
    "UNITY_GUI_REQUIRED",
    "CEO_MANUAL_ACCEPTANCE",
}
AC_EXECUTORS = {"WORKER", "CEO", "WORKER_COMPUTER_USE"}
AC_RESULTS = {"PASS", "FAIL", "NOT RUN", "MANUAL", "BLOCKED", "NOT APPLICABLE"}
VISUAL_ONLY_KEYWORDS = ("SCREENSHOT", "VIDEO", "OBSERVATION")
BLUEPRINT_MODES = {"NONE", "CONTRACT_ONLY", "LOCKED"}
BLUEPRINT_LINE_SOFT_CAP = 200
BLUEPRINT_UNIT_RE = re.compile(r"^BP-\d{2,}$")
BLUEPRINT_FIDELITY_ENUM = {"VERBATIM", "COSMETIC"}
BLUEPRINT_REVIEW_ENUM = {"INTACT", "COSMETIC_ONLY", "VIOLATION"}
SEMANTIC_AUDIT_VALID = {"PASS", "PASS WITH WARNINGS", "FAIL"}
MODES = ("planner", "worker", "watchdog", "archive")
LEGACY_MODE_HINTS = {
    "exec" + "utor": "worker",
    "veri" + "fier": "watchdog",
}
L0_MINI_REQUIRED_MARKS = ["目标与验收", "文件边界"]

REQUIRED_CHAT_FEED_FILES = {
    "L0-AGENTS.md",
    "L1-Architecture.md",
    "L1-BuildAndTest.md",
    "L2-ModuleMap.md",
}
APPROVAL_FIELD_KEYS = [
    "Workflow Version",
    "Verification Mode",
    "Approved Write Boundaries",
    "Explicitly Forbidden",
    "Computer-Use Authorization",
    "Base Commit",
    "Approver",
    "Approval Time",
]


@dataclass
class CheckResult:
    item: str
    status: str
    detail: str = ""

    @property
    def failed(self) -> bool:
        return self.status == "FAIL"


@dataclass
class Report:
    task_dir: str
    mode: str
    l0: bool = False
    checks: list[CheckResult] = field(default_factory=list)

    def add(self, item: str, status: str, detail: str = "") -> None:
        self.checks.append(CheckResult(item=item, status=status, detail=detail))

    @property
    def fails(self) -> list[CheckResult]:
        return [check for check in self.checks if check.failed]

    @property
    def warns(self) -> list[CheckResult]:
        return [check for check in self.checks if check.status == "WARN"]

    @property
    def ok(self) -> bool:
        return not self.fails

    def render(self) -> str:
        tag = " / L0 快速通道" if self.l0 else ""
        lines = [f"交接包校验：{self.task_dir}（模式 {self.mode}{tag}）", "-" * 64]
        for check in self.checks:
            mark = {"PASS": "[PASS]", "FAIL": "[FAIL]", "WARN": "[WARN]"}[check.status]
            line = f"{mark} {check.item}"
            if check.detail:
                line += f" - {check.detail}"
            lines.append(line)
        lines.extend(
            [
                "-" * 64,
                f"结果：PASS {len(self.checks) - len(self.fails) - len(self.warns)}"
                f" / FAIL {len(self.fails)} / WARN {len(self.warns)}",
                "结论：通过" if self.ok else "结论：未通过（先修复 FAIL 再交接）",
            ]
        )
        return "\n".join(lines)

    def to_json(self) -> str:
        return json.dumps(
            {
                "task_dir": self.task_dir,
                "mode": self.mode,
                "l0": self.l0,
                "ok": self.ok,
                "checks": [
                    {"item": check.item, "status": check.status, "detail": check.detail}
                    for check in self.checks
                ],
            },
            ensure_ascii=False,
            indent=2,
        )


@dataclass
class DiffAuditResult:
    status: str  # "ok" | "warn" | "fail"
    base_commit: str | None
    business_changes: list[tuple[str, str]]
    forbidden_hits: list[str]
    outside_boundary: list[str]
    unplanned_in_boundary: list[str]
    note: str = ""


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="utf-8", errors="replace")


def _has_heading(text: str, heading: str) -> bool:
    tokens = [re.escape(token) for token in heading.split()]
    pattern = re.compile(
        r"^#{1,4}\s*" + r"\s+".join(tokens) + r"\s*$",
        re.MULTILINE | re.IGNORECASE,
    )
    return bool(pattern.search(text))


def _section_text(text: str, heading: str) -> str:
    tokens = [re.escape(token) for token in heading.split()]
    pattern = re.compile(
        r"^(#{1,4})\s*" + r"\s+".join(tokens) + r"\s*$",
        re.MULTILINE | re.IGNORECASE,
    )
    match = pattern.search(text)
    if match is None:
        return ""
    level = len(match.group(1))
    heading_re = re.compile(rf"^#{{1,{level}}}\s+")
    in_fence = False
    pos = match.end()
    end = len(text)
    for line in text[pos:].splitlines(keepends=True):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        elif not in_fence and heading_re.match(line):
            end = pos
            break
        pos += len(line)
    return text[match.end() : end].strip()


def _subheading_bullets(text: str, heading: str) -> list[str]:
    pattern = re.compile(
        rf"^###\s*{re.escape(heading)}\s*$(.*?)(?=^###\s+|\Z)",
        re.MULTILINE | re.DOTALL | re.IGNORECASE,
    )
    match = pattern.search(text)
    if match is None:
        return []
    return [
        re.sub(r"^\s*[-*]\s*", "", line).strip()
        for line in match.group(1).splitlines()
        if re.match(r"^\s*[-*]\s+", line)
    ]


def _normalize_value(value: str) -> str:
    normalized = value.strip().strip("`").strip("*").strip()
    return re.sub(r"\s+", " ", normalized)


def _normalize_table_cell(value: str) -> str:
    return _normalize_value(value)


def _markdown_table(text: str) -> tuple[list[str], list[list[str]]]:
    rows: list[list[str]] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|") or not stripped.endswith("|"):
            continue
        cells = [_normalize_table_cell(cell) for cell in stripped.strip("|").split("|")]
        if cells and all(re.fullmatch(r":?-{3,}:?", cell.replace(" ", "")) for cell in cells):
            continue
        rows.append(cells)
    if not rows:
        return [], []
    return rows[0], rows[1:]


def _markdown_table_raw(text: str) -> tuple[list[str], list[list[str]]]:
    """Parse a markdown table preserving inline backticks in data cells."""
    rows: list[list[str]] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|") or not stripped.endswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if cells and all(re.fullmatch(r":?-{3,}:?", cell.replace(" ", "")) for cell in cells):
            continue
        rows.append(cells)
    if not rows:
        return [], []
    headers = [_normalize_table_cell(h) for h in rows[0]]
    return headers, rows[1:]


def _is_placeholder_value(value: str) -> bool:
    normalized = _normalize_value(value)
    if not normalized:
        return True
    if re.fullmatch(r"<[^>\n]+>", normalized):
        return True
    if normalized.casefold() in {"tbd", "todo", "待填写", "待填"}:
        return True
    return False


def _field_block_is_placeholder(block: str) -> bool:
    if _is_placeholder_value(block):
        return True
    for line in block.splitlines():
        value = re.sub(r"^\s*[-*]\s*", "", line).strip()
        if not value:
            continue
        if _is_placeholder_value(value):
            return True
        if re.fullmatch(
            r"(?:READ|CREATE|MODIFY|DELETE|RENAME)\s+<[^>]+>",
            value,
            re.IGNORECASE,
        ):
            return True
    return False


def _is_commit_legal(value: str) -> bool:
    normalized = _normalize_value(value)
    if COMMIT_HEX_RE.fullmatch(normalized):
        return True
    if "可恢复副本" in normalized:
        return True
    return bool(COMMIT_TS_RE.search(normalized))


def _field_value(text: str, key: str) -> str | None:
    match = re.search(
        rf"^[^\n]*?{re.escape(key)}[:：][ \t]*(.+?)[ \t]*$",
        text,
        re.MULTILINE,
    )
    return match.group(1) if match else None


def _parse_scope_item(value: str) -> str | None:
    normalized = value.strip().replace("`", "")
    match = re.fullmatch(
        r"(MODIFY|CREATE|DELETE)\s+(.+)",
        normalized,
        re.IGNORECASE,
    )
    if match is None:
        return None
    path = match.group(2).strip().replace("\\", "/")
    if (
        not path
        or path in {".", "/", "**", "**/*"}
        or path.startswith("/")
        or ".." in PurePath(path).parts
    ):
        return None
    return f"{match.group(1).upper()} {path}"


def _parse_forbidden_item(value: str) -> str | None:
    path = value.strip().replace("`", "").replace("\\", "/")
    if (
        not path
        or path in {".", "/", "**", "**/*"}
        or path.startswith("/")
        or ".." in PurePath(path).parts
    ):
        return None
    return path


def _scope_from_plan(text: str) -> tuple[list[str], list[str], list[str]]:
    section = _section_text(text, "3. File Scope")
    write_items = [
        parsed
        for value in _subheading_bullets(section, "Write Boundaries")
        if (parsed := _parse_scope_item(value)) is not None
    ]
    forbidden = [
        parsed
        for value in _subheading_bullets(section, "Forbidden")
        if (parsed := _parse_forbidden_item(value)) is not None
    ]
    protected = _subheading_bullets(section, "Protected Changes")
    return sorted(write_items), sorted(forbidden), protected


def _plan_blueprint_mode(text: str) -> str | None:
    raw = _field_value(text, "Core Code Blueprint")
    if raw is None:
        return None
    return _normalize_value(raw).upper()


def _plan_verification_mode(text: str) -> str | None:
    raw = _field_value(text, "Verification Mode")
    if raw is None:
        return None
    return _normalize_value(raw).upper()


def _effective_verification_mode(directory: Path, *, l0: bool) -> str:
    """Resolve authoritative Verification Mode (ApprovalRecord > Plan > L0 default)."""
    if l0:
        return "MACHINE_GATE"
    approval = directory / "ApprovalRecord.md"
    if approval.is_file():
        mode = _plan_verification_mode(_read(approval))
        if mode in VERIFICATION_MODES:
            return mode
    plan_path, _ = _find_latest(directory, PLAN_FILE_PATTERN)
    if plan_path is not None:
        plan_text = _read(plan_path)
        mode = _plan_verification_mode(plan_text)
        if mode in VERIFICATION_MODES:
            return mode
        level_match = TASK_LEVEL_FIELD_RE.search(plan_text)
        if level_match and int(level_match.group(1)) >= 2:
            return "AI_WATCHDOG"
    return "MACHINE_GATE"


def _parse_plan_blueprint(text: str) -> tuple[list[dict[str, str]], list[str], int]:
    """Parse ### Core Code Blueprint under 2. Proposed Design.

    Returns (units, errors, total_code_lines).
    """
    design_sec = _section_text(text, "2. Proposed Design")
    bp_match = re.search(
        r"^###\s*(?:\d+\.\d+\s+)?Core Code Blueprint\s*$(.*?)(?=^###\s+|\Z)",
        design_sec,
        re.MULTILINE | re.DOTALL | re.IGNORECASE,
    )
    if bp_match is None:
        return [], ["Core Code Blueprint 为 LOCKED，但缺少 ### Core Code Blueprint 小节"], 0
    bp_body = bp_match.group(1)
    table_part = re.split(r"^####\s+", bp_body, maxsplit=1, flags=re.MULTILINE)[0]
    headers, rows = _markdown_table(table_part)
    required = {"Unit", "Target Path", "Locked Elements"}
    if not required.issubset(headers):
        return [], ["Core Code Blueprint 必须包含 Unit / Target Path / Locked Elements 表"], 0
    pos = {header: idx for idx, header in enumerate(headers)}
    units: list[dict[str, str]] = []
    errors: list[str] = []
    seen: set[str] = set()
    for row in rows:
        if len(row) < len(headers):
            errors.append("Core Code Blueprint 表格存在列数不足的行")
            continue
        item = {key: row[pos[key]] for key in required}
        unit_id = item["Unit"].strip()
        if not BLUEPRINT_UNIT_RE.fullmatch(unit_id):
            errors.append(f"Blueprint Unit ID 非法：{unit_id or '空'}（应为 BP-01 等）")
            continue
        if unit_id in seen:
            errors.append(f"Blueprint Unit 重复：{unit_id}")
            continue
        seen.add(unit_id)
        target_path = item["Target Path"].strip().replace("\\", "/")
        if _is_placeholder_value(target_path):
            errors.append(f"{unit_id} 缺少 Target Path")
        if _is_placeholder_value(item["Locked Elements"]):
            errors.append(f"{unit_id} 缺少 Locked Elements")
        item["Unit"] = unit_id
        item["Target Path"] = target_path
        units.append(item)
    if not units and not errors:
        errors.append("Core Code Blueprint 为 LOCKED，但单元表为空")

    heading_matches = list(re.finditer(r"^####\s*(BP-\d{2,})\b.*$", bp_body, re.MULTILINE))
    unit_blocks: dict[str, str] = {}
    for idx, match in enumerate(heading_matches):
        end = heading_matches[idx + 1].start() if idx + 1 < len(heading_matches) else len(bp_body)
        unit_blocks[match.group(1)] = bp_body[match.end() : end]

    write_items, forbidden, _ = _scope_from_plan(text)
    allowed_patterns = _scope_patterns(write_items, "CREATE") + _scope_patterns(write_items, "MODIFY")
    total_lines = 0
    for unit in units:
        uid = unit["Unit"]
        block = unit_blocks.get(uid)
        if block is None:
            errors.append(f"缺少 #### {uid} 核心基准代码块小节")
        else:
            code_blocks = re.findall(r"```[^\n]*\n(.*?)```", block, re.DOTALL)
            non_empty = [code for code in code_blocks if code.strip()]
            if not non_empty:
                errors.append(f"#### {uid} 必须包含非空 fenced 代码块")
            else:
                for code in non_empty:
                    total_lines += len(code.rstrip("\n").splitlines())
        path = unit["Target Path"]
        if not _is_placeholder_value(path) and allowed_patterns:
            if not _path_matches(path, allowed_patterns):
                errors.append(f"{uid} Target Path `{path}` 不在 Write Boundaries 内")
            elif forbidden and _path_matches(path, forbidden, basename_patterns=True):
                errors.append(f"{uid} Target Path `{path}` 命中 Forbidden")
    return units, errors, total_lines


def _parse_report_blueprint_fidelity(text: str) -> tuple[dict[str, dict[str, str]], list[str]]:
    section = _section_text(text, "Blueprint Fidelity")
    if not section:
        return {}, ["缺少 ### Blueprint Fidelity 小节"]
    headers, rows = _markdown_table(section)
    required = {"Unit", "Target Path", "Fidelity", "Notes"}
    if not required.issubset(headers):
        return {}, ["Blueprint Fidelity 必须使用 Unit / Target Path / Fidelity / Notes 表"]
    pos = {header: idx for idx, header in enumerate(headers)}
    items: dict[str, dict[str, str]] = {}
    errors: list[str] = []
    for row in rows:
        if len(row) < len(headers):
            errors.append("Blueprint Fidelity 存在列数不足的行")
            continue
        entry = {key: row[pos[key]] for key in required}
        uid = entry["Unit"].strip()
        if not BLUEPRINT_UNIT_RE.fullmatch(uid):
            errors.append(f"Blueprint Fidelity 非法 Unit ID：{uid or '空'}")
            continue
        if uid in items:
            errors.append(f"Blueprint Fidelity Unit 重复：{uid}")
        entry["Target Path"] = entry["Target Path"].strip().replace("\\", "/")
        entry["Fidelity"] = entry["Fidelity"].strip().upper()
        items[uid] = entry
    return items, errors


def _parse_acceptance_blueprint_review(text: str) -> tuple[dict[str, dict[str, str]], list[str]]:
    section = _section_text(text, "Blueprint Fidelity Review")
    if not section:
        return {}, ["缺少 ### Blueprint Fidelity Review 小节"]
    headers, rows = _markdown_table(section)
    required = {"Unit", "Decision", "Evidence"}
    if not required.issubset(headers):
        return {}, ["Blueprint Fidelity Review 必须使用 Unit / Decision / Evidence 表"]
    pos = {header: idx for idx, header in enumerate(headers)}
    items: dict[str, dict[str, str]] = {}
    errors: list[str] = []
    for row in rows:
        if len(row) < len(headers):
            errors.append("Blueprint Fidelity Review 存在列数不足的行")
            continue
        entry = {key: row[pos[key]] for key in required}
        uid = entry["Unit"].strip()
        if not BLUEPRINT_UNIT_RE.fullmatch(uid):
            errors.append(f"Blueprint Fidelity Review 非法 Unit ID：{uid or '空'}")
            continue
        if uid in items:
            errors.append(f"Blueprint Fidelity Review Unit 重复：{uid}")
        entry["Decision"] = entry["Decision"].strip().upper()
        items[uid] = entry
    return items, errors


def _parse_plan_gate_matrix(text: str) -> tuple[list[dict[str, str]], list[str]]:
    """Parse Chapter 5 Acceptance & Gate Matrix (single source of truth)."""
    section = _section_text(text, "5. Acceptance & Gate Matrix")
    headers, rows = _markdown_table_raw(section)
    required = {"AC", "Class", "Executor", "Gate Command / Criterion", "Expected"}
    if not required.issubset(headers):
        return [], [
            "5. Acceptance & Gate Matrix 必须使用 AC / Class / Executor / Gate Command / Criterion / Expected 表"
        ]
    positions = {header: index for index, header in enumerate(headers)}
    contracts: list[dict[str, str]] = []
    errors: list[str] = []
    seen: set[str] = set()
    for row in rows:
        if len(row) < len(headers):
            errors.append("Acceptance & Gate Matrix 存在列数不足的行")
            continue
        raw_gate = row[positions["Gate Command / Criterion"]].strip()
        contract = {
            "AC": _normalize_value(row[positions["AC"]]),
            "Class": _normalize_value(row[positions["Class"]]),
            "Executor": _normalize_value(row[positions["Executor"]]),
            "Gate Command / Criterion": raw_gate,
            "Expected": _normalize_value(row[positions["Expected"]]),
        }
        ac_id = contract["AC"]
        if not re.fullmatch(r"AC-\d{2,}", ac_id):
            errors.append(f"非法 AC ID：{ac_id or '空'}")
            continue
        if ac_id in seen:
            errors.append(f"{ac_id} 重复")
        seen.add(ac_id)
        if contract["Class"] not in AC_CLASSES:
            errors.append(f"{ac_id} Class 非法：{contract['Class'] or '空'}")
        if contract["Executor"] not in AC_EXECUTORS:
            errors.append(f"{ac_id} Executor 非法：{contract['Executor'] or '空'}")
        if _is_placeholder_value(raw_gate):
            errors.append(f"{ac_id} Gate Command / Criterion 为空或占位")
        if _is_placeholder_value(contract["Expected"]):
            errors.append(f"{ac_id} Expected 为空或占位")
        if contract["Class"] == "WORKER_AUTOMATABLE":
            if contract["Executor"] != "WORKER":
                errors.append(f"{ac_id} 自动项 Executor 必须为 WORKER")
            upper_gate = _normalize_value(raw_gate).upper()
            if upper_gate in VISUAL_ONLY_KEYWORDS:
                errors.append(f"{ac_id} 自动项不得仅以截图/视频/观察作为门禁")
        elif contract["Class"] == "CEO_MANUAL_ACCEPTANCE":
            if contract["Executor"] != "CEO":
                errors.append(f"{ac_id} CEO 人工验收项 Executor 必须为 CEO")
        elif contract["Class"] == "UNITY_GUI_REQUIRED":
            if contract["Executor"] not in {"CEO", "WORKER_COMPUTER_USE"}:
                errors.append(f"{ac_id} GUI 项 Executor 必须为 CEO 或 WORKER_COMPUTER_USE")
        contracts.append(contract)
    if not contracts and not errors:
        errors.append("Acceptance & Gate Matrix 不得为空")
    return contracts, errors


def _computer_use_authorization_errors(value: str | None) -> list[str]:
    normalized = _normalize_value(value or "")
    if not normalized.upper().startswith("AUTHORIZED"):
        return ["缺少 AUTHORIZED"]
    missing: list[str] = []
    for label in ("TARGET", "ACTIONS", "SCOPE"):
        match = re.search(
            rf"\b{label}\s*=\s*([^;]+)",
            normalized,
            re.IGNORECASE,
        )
        if match is None or _is_placeholder_value(match.group(1)):
            missing.append(label)
    return missing


def _computer_use_is_authorized(value: str | None) -> bool:
    return not _computer_use_authorization_errors(value)


def _parse_report_ac_evidence(text: str) -> tuple[dict[str, dict[str, str]], list[str]]:
    section = _section_text(text, "2. Gate & AC Evidence")
    before_sub = re.split(r"^###\s+", section, maxsplit=1, flags=re.MULTILINE)[0]
    headers, rows = _markdown_table(before_sub)
    required = {"AC", "Command", "Exit Code", "Result", "Key Output / Evidence"}
    if not required.issubset(headers):
        return {}, [
            "2. Gate & AC Evidence 必须使用 AC / Command / Exit Code / Result / Key Output / Evidence 表"
        ]
    positions = {header: index for index, header in enumerate(headers)}
    mapping: dict[str, dict[str, str]] = {}
    errors: list[str] = []
    for row in rows:
        if len(row) < len(headers):
            errors.append("Gate & AC Evidence 存在列数不足的行")
            continue
        item = {key: row[positions[key]] for key in required}
        ac_id = item["AC"]
        if not re.fullmatch(r"AC-\d{2,}", ac_id):
            errors.append(f"Gate & AC Evidence 非法 AC ID：{ac_id or '空'}")
            continue
        if ac_id in mapping:
            errors.append(f"Gate & AC Evidence {ac_id} 重复")
        mapping[ac_id] = item
    if not mapping and not errors:
        errors.append("Gate & AC Evidence 不得为空")
    return mapping, errors


def _check_computer_use_record(
    text: str,
    *,
    approved_authorization: str,
) -> list[str]:
    errors: list[str] = []
    used_value = _field_value(text, "Computer-Use Used")
    used = _normalize_value(used_value or "").upper()
    if used not in {"YES", "NO"}:
        errors.append("Computer-Use Used 必须为 YES 或 NO")
    authorization = _normalize_value(
        _field_value(text, "Computer-Use Authorization") or ""
    )
    if authorization != approved_authorization:
        errors.append(
            f"Computer-Use 报告授权 {authorization or '缺失'} 与批准值 "
            f"{approved_authorization or '缺失'} 不一致"
        )
    if used == "YES":
        if not _computer_use_is_authorized(approved_authorization):
            errors.append("Computer-Use 使用未获得专项授权")
        for field_name in ("Necessity", "Scope", "Result"):
            value = _field_value(text, field_name)
            if value is None or _is_placeholder_value(value):
                errors.append(f"Computer-Use {field_name} 不得为空或占位")
    return errors


def _parse_acceptance_contract(
    text: str,
) -> tuple[dict[str, dict[str, str]], list[dict[str, str]], list[str]]:
    gate_sec = _section_text(text, "Machine Gate Results")
    headers, rows = _markdown_table(gate_sec)
    required = {"AC", "Class", "Executor", "Command", "Exit Code", "Result", "Output Summary"}
    if not required.issubset(headers):
        return {}, [], [
            "Acceptance.md 必须包含 ## Machine Gate Results 及 AC/Class/Executor/Command/Exit Code/Result/Output Summary 表"
        ]
    positions = {header: index for index, header in enumerate(headers)}
    contracts: dict[str, dict[str, str]] = {}
    errors: list[str] = []
    for row in rows:
        if len(row) < len(headers):
            errors.append("Machine Gate Results 存在列数不足的行")
            continue
        item = {key: row[positions[key]] for key in required}
        ac_id = item["AC"]
        if not re.fullmatch(r"AC-\d{2,}", ac_id):
            errors.append(f"Acceptance 非法 AC ID：{ac_id or '空'}")
            continue
        if ac_id in contracts:
            errors.append(f"Acceptance {ac_id} 重复")
        contracts[ac_id] = item

    review_headers, review_rows = _markdown_table(
        _section_text(text, "Unplanned Change Review")
    )
    review_required = {"Path", "Decision", "Reason"}
    if not review_required.issubset(review_headers):
        errors.append("Unplanned Change Review 必须使用 Path/Decision/Reason 表")
        review_rows = []
    review_positions = {
        header: index for index, header in enumerate(review_headers)
    }
    reviews: list[dict[str, str]] = []
    for row in review_rows:
        if len(row) < len(review_headers):
            errors.append("Unplanned Change Review 存在列数不足的行")
            continue
        item = {key: row[review_positions[key]] for key in review_required}
        if item["Decision"] not in {"JUSTIFIED", "UNJUSTIFIED", "NOT APPLICABLE", "PENDING_REVIEW"}:
            errors.append(f"未计划改动 Decision 非法：{item['Decision']}")
        if item["Decision"] == "UNJUSTIFIED":
            errors.append(f"未计划改动 UNJUSTIFIED：{item['Path']}")
        if item["Decision"] == "PENDING_REVIEW":
            errors.append(f"未计划改动尚未审阅（PENDING_REVIEW）：{item['Path']}")
        if _is_placeholder_value(item["Reason"]):
            errors.append(f"未计划改动 {item['Path']} 缺少理由")
        reviews.append(item)
    if not reviews and not errors:
        errors.append("Unplanned Change Review 不得为空")
    return contracts, reviews, errors


def _find_latest(directory: Path, pattern: re.Pattern[str]) -> tuple[Path | None, int]:
    found = [path for path in directory.iterdir() if path.is_file() and pattern.match(path.name)]
    if not found:
        return None, 0
    latest = max(found, key=lambda path: int(pattern.match(path.name).group(1)))  # type: ignore[union-attr]
    return latest, len(found)


def _find_all_plans(directory: Path) -> list[Path]:
    return sorted(
        (
            path
            for path in directory.iterdir()
            if path.is_file() and PLAN_FILE_PATTERN.match(path.name)
        ),
        key=lambda path: (
            int(PLAN_FILE_PATTERN.match(path.name).group(1)),  # type: ignore[union-attr]
            path.name,
        ),
    )


def _latest_detail(name: str, count: int) -> str:
    return f"已选最新（共 {count} 个版本）：{name}" if count > 1 else name


def _project_root_for_task(directory: Path) -> Path | None:
    resolved = directory.resolve()
    for candidate in (resolved, *resolved.parents):
        if (candidate / LOCK_PATH).is_file():
            return candidate
    return None


def _load_profile_identity(directory: Path) -> tuple[str, str] | None:
    root = _project_root_for_task(directory)
    if root is None:
        return None
    profile_path = root / PROFILE_PATH
    lock_path = root / LOCK_PATH
    try:
        profile = tomllib.loads(profile_path.read_text(encoding="utf-8"))
        lock = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None
    if (
        profile.get("workflow_version") != WORKFLOW_VERSION
        or lock.get("workflow_version") != WORKFLOW_VERSION
    ):
        return None
    profile_hash = lock.get("profile_hash")
    layer_versions = lock.get("layer_versions")
    if (
        not isinstance(profile_hash, str)
        or re.fullmatch(r"sha256:[0-9a-f]{64}", profile_hash) is None
        or not isinstance(layer_versions, list)
        or not layer_versions
        or not all(isinstance(item, str) and "@" in item for item in layer_versions)
    ):
        return None
    return " + ".join(layer_versions), profile_hash


def _check_profile_identity_text(
    directory: Path,
    text: str,
    report: Report,
    prefix: str,
) -> None:
    expected = _load_profile_identity(directory)
    if expected is None:
        report.add(f"{prefix}. Profile Identity", "FAIL", f"缺少合法 {WORKFLOW_VERSION} Profile Lock")
        return
    profile_value = _normalize_value(_field_value(text, "Project Profile") or "")
    hash_value = _normalize_value(_field_value(text, "Profile Hash") or "")
    expected_profile, expected_hash = expected
    failures: list[str] = []
    if profile_value != expected_profile:
        failures.append(
            f"Project Profile={profile_value or '缺失'}，期望 {expected_profile}"
        )
    if hash_value != expected_hash:
        failures.append(
            f"Profile Hash={hash_value or '缺失'}，期望 {expected_hash}"
        )
    if failures:
        report.add(f"{prefix}. Profile Identity", "FAIL", "；".join(failures))
    else:
        report.add(f"{prefix}. Profile Identity", "PASS", expected_profile)


def check_project_profile(directory: Path, report: Report) -> None:
    identity = _load_profile_identity(directory)
    if identity is None:
        legacy_msg = next(
            (
                msg
                for candidate in (directory, *directory.parents)
                if (msg := legacy_context_error(candidate)) is not None
            ),
            None,
        )
        report.add(
            "0. Project Profile",
            "FAIL",
            legacy_msg
            or f"项目缺少 Workflow {WORKFLOW_VERSION} {PROFILE_PATH} / {LOCK_PATH}",
        )
    else:
        report.add("0. Project Profile", "PASS", identity[0])


def _approval_field_block(text: str, key: str) -> str | None:
    match = re.search(
        rf"^[^\n]*?{re.escape(key)}[:：][ \t]*([^\n]*)$",
        text,
        re.MULTILINE,
    )
    if match is None:
        return None
    lines = [match.group(1)]
    for line in text[match.end() :].splitlines():
        if not line.strip():
            continue
        if re.match(r"^[A-Za-z][A-Za-z0-9 /_-]+[:：]", line):
            break
        lines.append(line)
    block = "\n".join(lines).strip()
    return block or None


def _approval_task_id_value(text: str) -> str | None:
    match = re.search(
        r"^[^\n]*?Task ID(?:\s*/\s*Approved Plan)?[:：][ \t]*(.+?)[ \t]*$",
        text,
        re.MULTILINE,
    )
    return match.group(1) if match else None


def check_task_brief(directory: Path, report: Report, l0: bool = False) -> None:
    path = directory / "TaskBrief.md"
    if not path.is_file():
        report.add("1. TaskBrief.md", "FAIL", "缺少用户任务简报")
        return
    text = _read(path)
    _check_profile_identity_text(directory, text, report, "1b")
    if not l0:
        workflow = _normalize_value(_field_value(text, "Workflow Version") or "")
        if workflow == WORKFLOW_VERSION:
            report.add("1a. Brief Workflow Version", "PASS", workflow)
        else:
            report.add(
                "1a. Brief Workflow Version",
                "FAIL",
                f"TaskBrief 必须声明 Workflow Version: {WORKFLOW_VERSION}",
            )
        base_commit = _normalize_value(_field_value(text, "Base Commit") or "")
        if not base_commit or _is_placeholder_value(base_commit) or not _is_commit_legal(base_commit):
            report.add("1c. Brief Base Commit", "FAIL", f"Base Commit 缺失或非法：{base_commit or '空'}")
        else:
            report.add("1c. Brief Base Commit", "PASS", base_commit)

    missing = [section for section in TASK_BRIEF_SECTIONS if not _has_heading(text, section)]
    if not missing:
        line_count = len(text.splitlines())
        if line_count > TASK_BRIEF_LINE_SOFT_CAP:
            report.add(
                "1. TaskBrief.md",
                "WARN",
                f"4 块结构齐全，但共 {line_count} 行超过 {TASK_BRIEF_LINE_SOFT_CAP} 行意图卡片建议上限",
            )
        else:
            report.add("1. TaskBrief.md", "PASS", f"4 块精简意图卡片齐全（{line_count} 行）")
        return
    if l0 and _check_l0_mini_brief(text):
        report.add("1. TaskBrief.md", "PASS", "L0 mini 任务书要素齐全")
        return
    if l0:
        report.add(
            "1. TaskBrief.md",
            "FAIL",
            f"须为标准 4 块结构，或含 {WORKFLOW_VERSION} L0、目标与验收、文件边界、Base Commit 与 Computer-Use 的 mini 简报",
        )
        return
    report.add("1. TaskBrief.md", "FAIL", f"缺少 {len(missing)} 块：{'、'.join(missing)}")


def _check_l0_mini_brief(text: str) -> bool:
    if not re.search(r"\bL0\b", text):
        return False
    if WORKFLOW_VERSION not in text:
        return False
    if any(mark not in text for mark in L0_MINI_REQUIRED_MARKS):
        return False
    if "Base Commit" not in text or "Computer-Use Authorization" not in text:
        return False
    if _parse_l0_contract(text) is None:
        return False
    scopes, forbidden, _ = _parse_l0_scope(text)
    if not scopes or not forbidden:
        return False
    for line in text.splitlines():
        if any(mark in line for mark in L0_MINI_REQUIRED_MARKS):
            value = re.split(r"[:：]", line, maxsplit=1)[-1].strip()
            if _is_placeholder_value(value):
                return False
    return True


def _parse_l0_contract(text: str) -> dict[str, str] | None:
    line = _field_value(text, "目标与验收") or ""
    match = re.search(
        r"(WORKER_AUTOMATABLE|UNITY_GUI_REQUIRED|CEO_MANUAL_ACCEPTANCE)"
        r"\s*/\s*(WORKER|CEO|WORKER_COMPUTER_USE)"
        r"\s*/\s*(.+)$",
        line,
    )
    if match is None:
        return None
    gate = match.group(3).strip()
    if _is_placeholder_value(gate):
        return None
    return {
        "AC": "AC-01",
        "Class": match.group(1),
        "Executor": match.group(2),
        "Gate Command / Criterion": gate,
        "Expected": "exit 0 / 满足目标",
    }


def _safe_manifest_mapping(staged: str, source: str) -> str | None:
    path = PurePath(staged)
    if path.is_absolute() or path.name != staged or ".." in path.parts:
        return f"暂存名越界：{staged}"
    if source == "git:recent":
        return None
    source_path = PurePath(source)
    if source_path.is_absolute() or ".." in source_path.parts:
        return f"原路径越界：{source}"
    return None


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _manifest_entries(text: str) -> list[tuple[str, str, str, int, str]]:
    entries: list[tuple[str, str, str, int, str]] = []
    for line in text.splitlines():
        match = MANIFEST_ENTRY_RE.match(line)
        if match:
            entries.append(
                (
                    match.group("staged").strip(),
                    match.group("layer").strip(),
                    match.group("source").strip(),
                    int(match.group("tokens")),
                    match.group("sha256").strip(),
                )
            )
    return entries


def _round_sections(text: str) -> dict[int, str]:
    marker = "## NeedFiles Round Index"
    if marker not in text:
        return {}
    index_text = text.split(marker, 1)[1]
    matches = list(re.finditer(r"^### Round(\d{2})\s*$", index_text, re.MULTILINE))
    sections: dict[int, str] = {}
    for position, match in enumerate(matches):
        start = match.end()
        end = (
            matches[position + 1].start()
            if position + 1 < len(matches)
            else len(index_text)
        )
        sections[int(match.group(1))] = index_text[start:end]
    return sections


def _check_needs_files_rounds(directory: Path, text: str, report: Report) -> None:
    sections = _round_sections(text)
    count_value = _field_value(text, "Need Files Rounds")
    try:
        declared_count = int(_normalize_value(count_value or ""))
    except ValueError:
        report.add("2f. NeedFiles Rounds", "FAIL", "缺少或非法 Need Files Rounds 字段")
        return

    root = directory / "NeedFiles"
    round_dirs: dict[int, Path] = {}
    if root.exists():
        if root.is_symlink() or not root.is_dir():
            report.add("2f. NeedFiles Rounds", "FAIL", "NeedFiles 必须是普通目录")
            return
        for child in root.iterdir():
            match = ROUND_DIR_PATTERN.fullmatch(child.name)
            if match is None or not child.is_dir() or child.is_symlink():
                report.add("2f. NeedFiles Rounds", "FAIL", f"非法轮目录：{child.name}")
                return
            round_dirs[int(match.group(1))] = child

    numbers = sorted(round_dirs)
    if numbers != list(range(1, len(numbers) + 1)):
        report.add("2f. NeedFiles Rounds", "FAIL", f"RoundNN 必须连续编号，当前为 {numbers}")
        return
    if numbers != sorted(sections):
        report.add(
            "2f. NeedFiles Rounds",
            "FAIL",
            f"Manifest 轮次 {sorted(sections)} 与目录 {numbers} 不一致",
        )
        return
    if declared_count != len(numbers):
        report.add(
            "2f. NeedFiles Rounds",
            "FAIL",
            f"Need Files Rounds={declared_count}，实际 {len(numbers)}",
        )
        return
    if declared_count == 0:
        report.add("2f. NeedFiles Rounds", "PASS", "无增量补料轮")
        return

    errors: list[str] = []
    for number in numbers:
        round_dir = round_dirs[number]
        section = sections[number]
        non_flat = sorted(
            child.name
            for child in round_dir.iterdir()
            if not child.is_file() or child.is_symlink()
        )
        if non_flat:
            errors.append(f"Round{number:02d} 补料文件必须平铺：{', '.join(non_flat)}")
        for field_name in ("Reason", "Source Commit", "Round Manifest"):
            value = _field_value(section, field_name)
            if value is None or _is_placeholder_value(value):
                errors.append(f"Round{number:02d} 缺 {field_name}")
        manifest_path = round_dir / "RoundManifest.md"
        if not manifest_path.is_file():
            errors.append(f"Round{number:02d} 缺 RoundManifest.md")
        entries = _manifest_entries(section)
        if not entries:
            errors.append(f"Round{number:02d} 无文件映射")
            continue
        mapped_names: set[str] = set()
        for staged, _, source, _, expected_hash in entries:
            mapped_names.add(staged)
            mapping_error = _safe_manifest_mapping(staged, source)
            if mapping_error:
                errors.append(f"Round{number:02d} {mapping_error}")
                continue
            path = round_dir / staged
            if not path.is_file():
                errors.append(f"Round{number:02d} 缺实体 {staged}")
                continue
            actual_hash = _sha256_file(path)
            if actual_hash != expected_hash:
                errors.append(f"Round{number:02d} {staged} SHA-256 不匹配")
        extras = sorted(
            path.name
            for path in round_dir.iterdir()
            if path.is_file()
            and path.name != "RoundManifest.md"
            and path.name not in mapped_names
        )
        if extras:
            errors.append(f"Round{number:02d} 未映射文件：{', '.join(extras)}")
    if errors:
        report.add("2f. NeedFiles Rounds", "FAIL", "；".join(errors))
    else:
        report.add("2f. NeedFiles Rounds", "PASS", f"{declared_count} 轮目录、映射与 SHA-256 一致")


def _find_project_root(task_dir: Path) -> Path | None:
    resolved = task_dir.resolve()
    for candidate in (resolved, *resolved.parents):
        if (candidate / "AgentContext").is_dir():
            return candidate
    return None


def _run_git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["GIT_OPTIONAL_LOCKS"] = "0"
    return subprocess.run(
        ["git", "-c", "core.quotepath=false", "-C", str(root), *args],
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
        env=environment,
    )


def _expand_braces(pattern: str) -> list[str]:
    """Expand non-nested brace alternatives such as src/{a,b}.py into flat patterns."""
    match = re.search(r"\{([^{}]+)\}", pattern)
    if match is None:
        return [pattern]
    prefix = pattern[: match.start()]
    suffix = pattern[match.end() :]
    expanded: list[str] = []
    for option in match.group(1).split(","):
        for tail in _expand_braces(suffix):
            expanded.append(f"{prefix}{option.strip()}{tail}")
    return expanded


def _normalize_match_pattern(pattern: str) -> list[str]:
    cleaned = pattern.strip().replace("`", "").replace("\\", "/")
    if not cleaned:
        return []
    out: list[str] = []
    for candidate in _expand_braces(cleaned):
        candidate = candidate.strip()
        if not candidate:
            continue
        if candidate.endswith("/"):
            out.append(candidate + "**")
        else:
            out.append(candidate)
    return out


def _glob_pattern_regex(pattern: str) -> re.Pattern[str]:
    position = 0
    output = "^"
    while position < len(pattern):
        char = pattern[position]
        if char == "*":
            if position + 1 < len(pattern) and pattern[position + 1] == "*":
                position += 2
                if position < len(pattern) and pattern[position] == "/":
                    output += "(?:.*/)?"
                    position += 1
                else:
                    output += ".*"
                continue
            output += "[^/]*"
        elif char == "?":
            output += "[^/]"
        else:
            output += re.escape(char)
        position += 1
    return re.compile(output + "$")


def _path_matches(
    path: str,
    patterns: list[str],
    *,
    basename_patterns: bool = False,
) -> bool:
    name = PurePath(path).name
    for raw_pattern in patterns:
        for pattern in _normalize_match_pattern(raw_pattern):
            target = name if basename_patterns and "/" not in pattern else path
            if _glob_pattern_regex(pattern).fullmatch(target):
                return True
    return False


def _scope_patterns(scope_items: list[str], action: str) -> list[str]:
    prefix = f"{action} "
    return [item[len(prefix) :] for item in scope_items if item.startswith(prefix)]


def _parse_l0_scope(text: str) -> tuple[list[str], list[str], str]:
    boundary = _field_value(text, "文件边界") or ""
    scopes: list[str] = []
    for match in re.finditer(
        r"(ALLOW|MODIFY|CREATE|DELETE)\s+`([^`]+)`",
        boundary,
        re.IGNORECASE,
    ):
        action = match.group(1).upper()
        pattern = match.group(2)
        if action == "ALLOW":
            scopes.append(f"MODIFY {pattern}")
            scopes.append(f"CREATE {pattern}")
        else:
            scopes.append(f"{action} {pattern}")
    forbidden = [
        match.group(1)
        for match in re.finditer(r"FORBIDDEN\s+`([^`]+)`", boundary, re.IGNORECASE)
    ]
    return scopes, forbidden, boundary


def _approval_base_commit(text: str) -> str:
    block = _approval_field_block(text, "Base Commit") or ""
    values = re.split(r"\s+/\s+", block.strip())
    return _normalize_value(values[-1])


def _plan_base_commit(text: str) -> str:
    value = _field_value(text, "Base Commit") or ""
    values = re.split(r"\s+/\s+", value.strip())
    return _normalize_value(values[-1])


def _git_base_commit(
    directory: Path,
    *,
    l0: bool,
) -> str | None:
    if l0:
        text = _read(directory / "TaskBrief.md") if (directory / "TaskBrief.md").is_file() else ""
        commit = _normalize_value(_field_value(text, "Base Commit") or "")
    else:
        approval = directory / "ApprovalRecord.md"
        text = _read(approval) if approval.is_file() else ""
        commit = _approval_base_commit(text)
    return commit if COMMIT_HEX_RE.fullmatch(commit) else None


def _git_changes(root: Path, base: str) -> list[tuple[str, str]]:
    result = _run_git(root, "diff", "--name-status", "-z", base, "--")
    if result.returncode != 0:
        raise RuntimeError((result.stderr or "").strip() or "git diff 失败")
    tokens = [token for token in (result.stdout or "").split("\0") if token]
    changes: list[tuple[str, str]] = []
    index = 0
    while index < len(tokens):
        status = tokens[index].strip()
        index += 1
        if status.startswith("R") or status.startswith("C"):
            if index + 1 >= len(tokens):
                break
            old_path = tokens[index].replace("\\", "/")
            new_path = tokens[index + 1].replace("\\", "/")
            index += 2
            if status.startswith("R"):
                changes.extend([("D", old_path), ("A", new_path)])
            else:
                changes.append(("A", new_path))
            continue
        if index >= len(tokens):
            break
        path = tokens[index].replace("\\", "/")
        index += 1
        changes.append((status[:1], path))

    untracked = _run_git(root, "ls-files", "--others", "--exclude-standard", "-z")
    if untracked.returncode == 0:
        changes.extend(
            ("A", path.replace("\\", "/"))
            for path in (untracked.stdout or "").split("\0")
            if path
        )
    return sorted(set(changes), key=lambda item: (item[1], item[0]))


def _workflow_artifact(path: str, _task_id: str) -> bool:
    return (
        path.startswith("AgentContext/Tasks/")
        or path.startswith("AgentContext/Workflow/")
        or path == "AgentContext/ProjectBoard.md"
    )


_PLANNED_WRITES_INHERIT_RE = re.compile(
    r"^(?:同批准边界|同\s*Approved Write Boundaries|same as approved(?: write boundaries)?|inherit(?:ed)?)$",
    re.IGNORECASE,
)


def _planned_writes(
    report_text: str,
    *,
    approved_scopes: list[str] | None = None,
) -> list[str]:
    """Extract planned write patterns (exact paths, directory prefixes, globs, braces)."""
    start = re.search(
        r"^(?:[-*]\s+)?Planned Writes[:：][ \t]*(.*)$",
        report_text,
        re.MULTILINE | re.IGNORECASE,
    )
    if start is None:
        return []
    inline_tail = start.group(1).strip()
    lines: list[str] = []
    if inline_tail and inline_tail.casefold() != "none":
        lines.append(inline_tail)
    for line in report_text[start.end() :].splitlines():
        if not line.strip():
            continue
        if re.match(r"^##\s+", line):
            break
        if re.match(r"^(?:[-*]\s+)?(?:Actual Changes|Computer-Use|Discovered Inputs)[:：]", line, re.IGNORECASE):
            break
        if re.match(r"^\s*[-*]\s+", line):
            lines.append(re.sub(r"^\s*[-*]\s*", "", line).strip())
        else:
            break

    patterns: list[str] = []
    for raw in lines:
        cleaned = raw.strip()
        if not cleaned or cleaned.casefold() == "none":
            continue
        if _PLANNED_WRITES_INHERIT_RE.match(cleaned.strip("` ")):
            for item in approved_scopes or []:
                if " " in item:
                    patterns.extend(_normalize_match_pattern(item.split(" ", 1)[1]))
            continue
        # Strip optional ALLOW/MODIFY/CREATE/DELETE verb prefix
        cleaned = re.sub(r"^(?:ALLOW|MODIFY|CREATE|DELETE)\s+", "", cleaned, flags=re.IGNORECASE).strip()
        # Drop trailing explanatory remarks after semicolon or Chinese semicolon
        cleaned = re.split(r"[;；]", cleaned, maxsplit=1)[0].strip()
        backtick = re.search(r"`([^`]+)`", cleaned)
        candidate = backtick.group(1).strip() if backtick else cleaned.split()[0].strip()
        candidate = candidate.replace("\\", "/")
        if candidate and candidate.casefold() != "none" and not _is_placeholder_value(candidate):
            patterns.extend(_normalize_match_pattern(candidate))
    return patterns


def _acceptance_review_map(text: str) -> dict[str, str]:
    _, reviews, _ = _parse_acceptance_contract(text)
    return {
        item["Path"].replace("`", ""): item["Decision"]
        for item in reviews
        if item["Path"] not in {"none", "NONE"}
    }


def audit_git_diff(directory: Path, *, l0: bool) -> DiffAuditResult:
    """Audit Git diff from approved Base Commit against Write Boundaries, Forbidden, and Planned Writes."""
    root = _find_project_root(directory)
    base = _git_base_commit(directory, l0=l0)
    if root is None or not (root / ".git").exists():
        return DiffAuditResult(
            status="warn",
            base_commit=base,
            business_changes=[],
            forbidden_hits=[],
            outside_boundary=[],
            unplanned_in_boundary=[],
            note="Diff 未自动核验：非 Git 工作区，需人工补充证据",
        )
    if base is None:
        return DiffAuditResult(
            status="warn",
            base_commit=None,
            business_changes=[],
            forbidden_hits=[],
            outside_boundary=[],
            unplanned_in_boundary=[],
            note="Diff 未自动核验：批准 Base Commit 不是可解析的 Git 哈希",
        )
    exists = _run_git(root, "cat-file", "-e", f"{base}^{{commit}}")
    if exists.returncode != 0:
        return DiffAuditResult(
            status="warn",
            base_commit=base,
            business_changes=[],
            forbidden_hits=[],
            outside_boundary=[],
            unplanned_in_boundary=[],
            note=f"Diff 未自动核验：Base Commit {base} 不存在于当前仓库",
        )
    try:
        changes = _git_changes(root, base)
    except RuntimeError as exc:
        return DiffAuditResult(
            status="warn",
            base_commit=base,
            business_changes=[],
            forbidden_hits=[],
            outside_boundary=[],
            unplanned_in_boundary=[],
            note=f"Diff 未自动核验：{exc}",
        )

    if l0:
        brief = _read(directory / "TaskBrief.md") if (directory / "TaskBrief.md").is_file() else ""
        scopes, forbidden, _ = _parse_l0_scope(brief)
    else:
        plan_path, _ = _find_latest(directory, PLAN_FILE_PATTERN)
        plan_text = _read(plan_path) if plan_path is not None else ""
        scopes, forbidden, _ = _scope_from_plan(plan_text)

    business_changes = [
        (status, path)
        for status, path in changes
        if not _workflow_artifact(path, directory.name)
    ]
    forbidden_hits: list[str] = []
    outside_boundary: list[str] = []
    unplanned: list[str] = []

    execution_path, _ = _find_latest(directory, EXEC_REPORT_PATTERN)
    report_text = _read(execution_path) if execution_path is not None else ""
    if l0 and execution_path is None:
        planned_patterns = [item.split(" ", 1)[1] for item in scopes if " " in item]
    else:
        planned_patterns = _planned_writes(report_text, approved_scopes=scopes)

    for status, path in business_changes:
        if _path_matches(path, forbidden, basename_patterns=True):
            forbidden_hits.append(path)
            continue
        action = {"M": "MODIFY", "A": "CREATE", "D": "DELETE"}.get(status, "MODIFY")
        patterns = _scope_patterns(scopes, action)
        if not _path_matches(path, patterns):
            outside_boundary.append(f"{action} {path}")
            continue
        if planned_patterns and not _path_matches(path, planned_patterns):
            unplanned.append(path)
        elif not planned_patterns:
            unplanned.append(path)

    if forbidden_hits or outside_boundary:
        return DiffAuditResult(
            status="fail",
            base_commit=base,
            business_changes=business_changes,
            forbidden_hits=sorted(set(forbidden_hits)),
            outside_boundary=sorted(set(outside_boundary)),
            unplanned_in_boundary=sorted(set(unplanned)),
        )
    if unplanned:
        return DiffAuditResult(
            status="warn",
            base_commit=base,
            business_changes=business_changes,
            forbidden_hits=[],
            outside_boundary=[],
            unplanned_in_boundary=sorted(set(unplanned)),
        )
    return DiffAuditResult(
        status="ok",
        base_commit=base,
        business_changes=business_changes,
        forbidden_hits=[],
        outside_boundary=[],
        unplanned_in_boundary=[],
    )


def check_diff_scope(
    directory: Path,
    report: Report,
    *,
    mode: str,
    l0: bool,
) -> None:
    audit = audit_git_diff(directory, l0=l0)
    if audit.note:
        report.add("8. Git Diff Scope", "WARN", audit.note)
        return

    manifest_path = directory / "00-ContextManifest.md"
    if manifest_path.is_file():
        manifest_commit = _normalize_value(_field_value(_read(manifest_path), "Base Commit") or "")
        if (
            audit.base_commit
            and COMMIT_HEX_RE.fullmatch(manifest_commit)
            and manifest_commit.lower() != audit.base_commit.lower()
        ):
            report.add(
                "8a. Base Commit Consistency",
                "FAIL",
                f"Manifest={manifest_commit}，Approval={audit.base_commit}",
            )
        else:
            report.add("8a. Base Commit Consistency", "PASS", audit.base_commit or "")
    else:
        report.add("8a. Base Commit Consistency", "PASS", audit.base_commit or "")

    if audit.status == "fail":
        failures = [f"FORBIDDEN {p}" for p in audit.forbidden_hits] + [
            f"OUTSIDE {p}" for p in audit.outside_boundary
        ]
        report.add("8. Git Diff Scope", "FAIL", "；".join(failures))
        return

    if audit.unplanned_in_boundary:
        unique = audit.unplanned_in_boundary
        if mode == "archive":
            acceptance_path = directory / "Acceptance.md"
            acceptance_text = _read(acceptance_path) if acceptance_path.is_file() else ""
            review_map = _acceptance_review_map(acceptance_text)
            missing = [path for path in unique if review_map.get(path) != "JUSTIFIED"]
            if missing:
                report.add(
                    "8. Git Diff Scope",
                    "FAIL",
                    f"未计划改动缺少 JUSTIFIED 审阅：{', '.join(missing)}",
                )
                return
            report.add(
                "8. Git Diff Scope",
                "PASS",
                f"{len(audit.business_changes)} 个业务改动均在边界内，未计划项已审阅",
            )
        else:
            report.add(
                "8. Git Diff Scope",
                "WARN",
                f"边界内未计划改动，需审阅：{', '.join(unique)}",
            )
        return

    report.add(
        "8. Git Diff Scope",
        "PASS",
        f"{len(audit.business_changes)} 个业务改动均符合批准边界与 Planned Writes",
    )


def check_context_manifest(directory: Path, report: Report, task_id: str) -> None:
    """Optional chat-export manifest integrity check (v5.0 Agent mode is zero-copy)."""
    manifest = directory / "00-ContextManifest.md"
    if not manifest.is_file():
        report.add(
            "2. Context Export",
            "PASS",
            "Agent-First 零拷贝模式（未生成可选 FeedDrop）",
        )
        return
    text = _read(manifest)
    _check_profile_identity_text(directory, text, report, "2g")

    version = _field_value(text, "Workflow Version")
    if version is None or _normalize_value(version) != WORKFLOW_VERSION:
        report.add(
            "2. Workflow Version",
            "FAIL",
            f"必须为 {WORKFLOW_VERSION}，当前为 {version or '缺失'}",
        )
    else:
        report.add("2. Workflow Version", "PASS", WORKFLOW_VERSION)

    manifest_task_id = _field_value(text, "Task ID")
    if manifest_task_id is None or classify_task_id(task_id) is None:
        report.add("2b. Manifest Task ID", "FAIL", f"无法核对 Task ID：{task_id}")
    elif manifest_task_id.strip() == task_id:
        report.add("2b. Manifest Task ID", "PASS", task_id)
    else:
        report.add(
            "2b. Manifest Task ID",
            "FAIL",
            f"Manifest 为 {manifest_task_id.strip()}，目录为 {task_id}",
        )

    commit = _field_value(text, "Base Commit")
    if commit is None:
        report.add("2a. Manifest 基线", "FAIL", "缺少 Base Commit 字段")
    elif _is_placeholder_value(commit):
        report.add("2a. Manifest 基线", "FAIL", f"Base Commit 仍为占位符：{commit}")
    elif _is_commit_legal(commit):
        report.add("2a. Manifest 基线", "PASS", _normalize_value(commit))
    else:
        report.add("2a. Manifest 基线", "FAIL", f"Base Commit 非法：{commit}")

    feed = directory / "FeedDrop"
    feed_files = (
        {path.name for path in feed.iterdir() if path.is_file()} if feed.is_dir() else set()
    )
    if not feed_files:
        report.add("2. Context Export", "FAIL", "存在 Manifest 但 FeedDrop 不存在或为空")
    else:
        report.add(
            "2. Context Export",
            "PASS",
            f"Chat 导出包完整，FeedDrop 含 {len(feed_files)} 个文件",
        )

    baseline_text = text.split("## NeedFiles Round Index", 1)[0]
    mappings = _manifest_entries(baseline_text)
    if not mappings:
        report.add("2c. 文件映射表", "FAIL", "Manifest 未包含可解析的文件映射表")
        _check_needs_files_rounds(directory, text, report)
        return

    mapping_errors = [
        error
        for staged, _, source, _, _ in mappings
        if (error := _safe_manifest_mapping(staged, source)) is not None
    ]
    if mapping_errors:
        report.add("2c. 文件映射表", "FAIL", "；".join(mapping_errors))
    else:
        report.add("2c. 文件映射表", "PASS", f"{len(mappings)} 条映射路径合法")

    hash_errors: list[str] = []
    for staged, _, source, _, expected_hash in mappings:
        if _safe_manifest_mapping(staged, source) is not None:
            continue
        path = feed / staged
        if source != "git:recent" and path.is_file():
            actual_hash = _sha256_file(path)
            if actual_hash != expected_hash:
                hash_errors.append(f"{staged} SHA-256 不匹配")

    mapped_names = {staged for staged, _, _, _, _ in mappings}
    missing_required = sorted(REQUIRED_CHAT_FEED_FILES - mapped_names)
    missing_files = sorted(mapped_names - feed_files)
    missing_required_files = sorted(REQUIRED_CHAT_FEED_FILES - feed_files)
    if missing_required or missing_files or missing_required_files or hash_errors:
        details: list[str] = []
        if missing_required:
            details.append(f"映射表缺必需项：{', '.join(missing_required)}")
        if missing_files:
            details.append(f"映射文件实体缺失：{', '.join(missing_files)}")
        if missing_required_files:
            details.append(f"FeedDrop 缺必需文件：{', '.join(missing_required_files)}")
        if hash_errors:
            details.append("；".join(hash_errors))
        report.add("2d. 映射实体", "FAIL", "；".join(details))
    else:
        report.add("2d. 映射实体", "PASS", "所有映射与必需文件均存在")

    extras = sorted(feed_files - mapped_names)
    if extras:
        report.add("2e. 额外文件", "WARN", f"未列入清单：{', '.join(extras)}")
    else:
        report.add("2e. 额外文件", "PASS", "无未映射文件")

    _check_needs_files_rounds(directory, text, report)


def check_plan(directory: Path, report: Report, mode: str, plan_ver: str | None) -> None:
    path, count = _find_latest(directory, PLAN_FILE_PATTERN)
    if path is None:
        report.add("4. Plan-vNN.md", "FAIL", "缺少任务书草案（0.Metadata + 6 章）")
        return
    text = _read(path)
    _check_profile_identity_text(directory, text, report, "4k")
    missing = [section for section in PLAN_SECTIONS if not _has_heading(text, section)]
    if missing:
        report.add("4. Plan-vNN.md", "FAIL", f"缺少章节：{'; '.join(missing)}")
    else:
        report.add(
            "4. Plan-vNN.md",
            "PASS",
            _latest_detail(f"{path.name}，0.Metadata + 6 章齐全", count),
        )

    status_value = _field_value(text, "Status")
    status = _normalize_value(status_value or "").upper()
    allowed = (
        PLAN_ALLOWED_STATUSES_WORKER
        if mode in {"worker", "watchdog", "archive"}
        else PLAN_ALLOWED_STATUSES_PLANNER
    )
    if status in allowed:
        report.add("4a. PLAN 状态", "PASS", f"Status: {status}")
    else:
        report.add(
            "4a. PLAN 状态",
            "FAIL",
            f"Status: {status or '缺失'}，允许 {'/'.join(sorted(allowed))}",
        )

    task_id = directory.name
    if classify_task_id(task_id) is None:
        report.add("4b. Task ID 一致", "WARN", f"目录名 {task_id} 不符合 {TASK_ID_HINT}")
    elif task_id_in_text(task_id, text):
        report.add("4b. Task ID 一致", "PASS", task_id)
    else:
        report.add("4b. Task ID 一致", "FAIL", f"任务书未引用 {task_id}")

    field_version = PLAN_VERSION_FIELD_RE.search(text)
    if plan_ver is None:
        report.add("4c. 版本一致", "WARN", "无法从文件名解析版本号")
    elif field_version is None:
        report.add("4c. 版本一致", "FAIL", "正文缺少 Plan Version 字段")
    elif field_version.group(1) != plan_ver:
        report.add(
            "4c. 版本一致",
            "FAIL",
            f"文件名 v{plan_ver} 与正文 v{field_version.group(1)} 不一致",
        )
    else:
        report.add("4c. 版本一致", "PASS", f"文件名与正文均为 v{plan_ver}")

    workflow_version = _field_value(text, "Workflow Version")
    if workflow_version is None or _normalize_value(workflow_version) != WORKFLOW_VERSION:
        report.add(
            "4d. Workflow Version",
            "FAIL",
            f"PLAN 必须声明 Workflow Version: {WORKFLOW_VERSION}",
        )
    else:
        report.add("4d. Workflow Version", "PASS", WORKFLOW_VERSION)

    ver_mode = _plan_verification_mode(text)
    if ver_mode not in VERIFICATION_MODES:
        report.add(
            "4m. Verification Mode",
            "FAIL",
            f"PLAN 必须声明 Verification Mode 为 MACHINE_GATE 或 AI_WATCHDOG，当前为 {ver_mode or '缺失'}",
        )
    else:
        report.add("4m. Verification Mode", "PASS", ver_mode)

    plan_base = _plan_base_commit(text)
    if not plan_base or _is_placeholder_value(plan_base) or not _is_commit_legal(plan_base):
        report.add(
            "4i. PLAN Base Commit",
            "FAIL",
            "PLAN 必须声明有效的 Branch / Base Commit 或可恢复副本时间",
        )
    else:
        report.add("4i. PLAN Base Commit", "PASS", plan_base)

    # Cross-check Base Commit against TaskBrief (and optional Manifest)
    brief_path = directory / "TaskBrief.md"
    brief_base = _normalize_value(
        (_field_value(_read(brief_path), "Base Commit") if brief_path.is_file() else "") or ""
    )
    manifest_path = directory / "00-ContextManifest.md"
    manifest_base = _normalize_value(
        (_field_value(_read(manifest_path), "Base Commit") if manifest_path.is_file() else "")
        or ""
    )
    base_mismatches: list[str] = []
    if brief_base and _is_commit_legal(brief_base) and plan_base.casefold() != brief_base.casefold():
        base_mismatches.append(f"TaskBrief={brief_base}，PLAN={plan_base}")
    if manifest_base and plan_base.casefold() != manifest_base.casefold():
        base_mismatches.append(f"Manifest={manifest_base}，PLAN={plan_base}")
    if base_mismatches:
        report.add("4j. Base Commit Consistency", "FAIL", "；".join(base_mismatches))
    else:
        report.add("4j. Base Commit Consistency", "PASS", plan_base)

    write_items, forbidden, protected = _scope_from_plan(text)
    scope_errors: list[str] = []
    if not write_items:
        scope_errors.append("Write Boundaries 为空或含非法路径模式")
    if not forbidden:
        scope_errors.append("Forbidden 为空或含非法路径模式")
    if not protected:
        scope_errors.append("Protected Changes 不得为空")
    if scope_errors:
        report.add("4e. Write Boundary Contract", "FAIL", "；".join(scope_errors))
    else:
        report.add(
            "4e. Write Boundary Contract",
            "PASS",
            f"{len(write_items)} 条写入边界，{len(forbidden)} 条禁止项",
        )

    contracts, contract_errors = _parse_plan_gate_matrix(text)
    if contract_errors:
        report.add("4f. Acceptance & Gate Matrix", "FAIL", "；".join(contract_errors))
    else:
        report.add("4f. Acceptance & Gate Matrix", "PASS", f"{len(contracts)} 条 AC 门禁契约合法")

    computer_auth = _field_value(text, "Computer-Use Authorization")
    worker_computer_use = any(
        item["Executor"] == "WORKER_COMPUTER_USE" for item in contracts
    )
    if worker_computer_use and not _computer_use_is_authorized(computer_auth):
        missing_cu = _computer_use_authorization_errors(computer_auth)
        report.add(
            "4g. Computer-Use Authorization",
            "FAIL",
            "WORKER_COMPUTER_USE 授权不完整，缺少：" + "、".join(missing_cu),
        )
    elif computer_auth is None or _is_placeholder_value(computer_auth):
        report.add(
            "4g. Computer-Use Authorization",
            "FAIL",
            "缺少 Computer-Use Authorization；未使用时必须明确写 NONE",
        )
    else:
        report.add("4g. Computer-Use Authorization", "PASS", _normalize_value(computer_auth))

    blueprint_mode = _plan_blueprint_mode(text)
    if blueprint_mode is None:
        report.add("4l. Core Code Blueprint", "PASS", "CONTRACT_ONLY（默认）")
    elif blueprint_mode not in BLUEPRINT_MODES:
        report.add(
            "4l. Core Code Blueprint",
            "FAIL",
            f"Core Code Blueprint 必须为 CONTRACT_ONLY / NONE / LOCKED，当前为 {blueprint_mode or '空'}",
        )
    elif blueprint_mode in {"NONE", "CONTRACT_ONLY"}:
        report.add("4l. Core Code Blueprint", "PASS", blueprint_mode)
    else:
        bp_units, bp_errors, total_lines = _parse_plan_blueprint(text)
        if bp_errors:
            report.add("4l. Core Code Blueprint", "FAIL", "；".join(bp_errors))
        elif total_lines > BLUEPRINT_LINE_SOFT_CAP:
            report.add(
                "4l. Core Code Blueprint",
                "WARN",
                f"LOCKED（{len(bp_units)} 个单元，共 {total_lines} 行，超过 {BLUEPRINT_LINE_SOFT_CAP} 行软上限；建议拆分或将非内核降为 CONTRACT_ONLY）",
            )
        else:
            report.add(
                "4l. Core Code Blueprint",
                "PASS",
                f"LOCKED（{len(bp_units)} 个核心单元，共 {total_lines} 行）",
            )

    # 4m. Governance Advisory (non-blocking risk & verification mode calibration)
    advisories: list[str] = []
    level_match = TASK_LEVEL_FIELD_RE.search(text)
    plan_level_num = int(level_match.group(1)) if level_match else 1
    risk_match = re.search(r"Risk Level[:：][ \t]*R([0-3])\b", text, re.IGNORECASE)
    plan_risk_num = int(risk_match.group(1)) if risk_match else plan_level_num
    effective_ver_mode = (
        _plan_verification_mode(text)
        or ("AI_WATCHDOG" if plan_level_num >= 2 or plan_risk_num >= 2 else "MACHINE_GATE")
    )
    if blueprint_mode == "LOCKED" and effective_ver_mode == "MACHINE_GATE":
        advisories.append(
            "启用 LOCKED 蓝图但 Verification Mode 为 MACHINE_GATE；建议高危内核审批时加 --watchdog 或由 CEO 复核保真度"
        )
    dep_manifests = {
        "pyproject.toml",
        "uv.lock",
        "package.json",
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "cargo.toml",
        "go.mod",
        "manifest.json",
    }
    touched_manifests = sorted(
        {
            Path(item.split(" ", 1)[1]).name
            for item in write_items
            if " " in item
            and (
                Path(item.split(" ", 1)[1]).name.lower() in dep_manifests
                or item.split(" ", 1)[1].lower().endswith("packages/manifest.json")
            )
        }
    )
    if (
        effective_ver_mode == "MACHINE_GATE"
        and plan_risk_num <= 1
        and (touched_manifests or len(write_items) >= 15)
    ):
        reasons: list[str] = []
        if touched_manifests:
            reasons.append(f"触碰依赖清单({', '.join(touched_manifests[:3])})")
        if len(write_items) >= 15:
            reasons.append(f"写入边界达 {len(write_items)} 项")
        advisories.append(
            f"{'且'.join(reasons)}但 Risk 为 R{plan_risk_num}/MACHINE_GATE；可按需升为 R2 或审批时附加 --watchdog"
        )
    if advisories:
        report.add("4n. Governance Advisory", "WARN", "；".join(advisories))
    else:
        report.add("4n. Governance Advisory", "PASS", "风险分级与验证模式匹配")


def check_plan_l0(directory: Path, report: Report) -> None:
    plans = _find_all_plans(directory)
    if not plans:
        return
    invalid: list[str] = []
    missing_level: list[str] = []
    for path in plans:
        text = _read(path)
        level_match = TASK_LEVEL_FIELD_RE.search(text)
        if level_match is None:
            missing_level.append(path.name)
        elif int(level_match.group(1)) != 0:
            invalid.append(f"{path.name}=L{level_match.group(1)}")
    if missing_level or invalid:
        details: list[str] = []
        if invalid:
            details.append(f"存在非 L0 计划：{', '.join(invalid)}")
        if missing_level:
            details.append(f"无法确认级别：{', '.join(missing_level)}")
        report.add("4d. L0 级别核验", "FAIL", "；".join(details))
    else:
        report.add("4d. L0 级别核验", "PASS", f"全部 {len(plans)} 个 PLAN 均为 L0")


def check_approval_record(
    directory: Path,
    report: Report,
    task_id: str,
    plan_ver: str | None,
) -> None:
    path = directory / "ApprovalRecord.md"
    if not path.is_file():
        report.add("5. ApprovalRecord.md", "FAIL", "缺少批准记录")
        return
    text = _read(path)
    decision_match = APPROVAL_DECISION_LINE_RE.search(text)
    if decision_match is None:
        report.add("5. ApprovalRecord.md", "FAIL", "未找到整行 Decision 字段")
    else:
        raw = _normalize_value(decision_match.group(1))
        normalized = re.sub(r"\s+", " ", raw.replace("_", " ")).strip().upper()
        if "/" in raw:
            report.add("5. ApprovalRecord.md", "FAIL", f"Decision 含未消除选项：{raw}")
        elif normalized in APPROVAL_DECISIONS:
            report.add("5. ApprovalRecord.md", "PASS", f"Decision: {raw}")
        else:
            report.add(
                "5. ApprovalRecord.md",
                "FAIL",
                "Decision 必须为 APPROVED / APPROVED WITH CONDITIONS",
            )

    missing: list[str] = []
    placeholders: list[str] = []
    invalid_commit: list[str] = []
    for key in APPROVAL_FIELD_KEYS:
        block = _approval_field_block(text, key)
        if block is None:
            missing.append(key)
            continue
        if _field_block_is_placeholder(block):
            placeholders.append(key)
        if key == "Base Commit":
            values = re.split(r"\s+/\s+", block.strip())
            commit_value = values[-1]
            if not _is_commit_legal(commit_value):
                invalid_commit.append(commit_value)
    if missing:
        report.add("5a. 批准记录字段", "FAIL", f"缺少：{', '.join(missing)}")
    elif placeholders:
        report.add("5a. 批准记录字段", "FAIL", f"仍为占位符：{', '.join(placeholders)}")
    elif invalid_commit:
        report.add("5a. 批准记录字段", "FAIL", f"Base Commit 非法：{invalid_commit[0]}")
    else:
        report.add(
            "5a. 批准记录字段",
            "PASS",
            "Workflow / Verification Mode / 写入边界 / 禁止区 / Base Commit / Approver / Time 齐全",
        )

    approval_ver_mode = _plan_verification_mode(text)
    if approval_ver_mode not in VERIFICATION_MODES:
        report.add(
            "5h. Approval Verification Mode",
            "FAIL",
            f"Verification Mode 必须为 MACHINE_GATE 或 AI_WATCHDOG，当前 {approval_ver_mode or '缺失'}",
        )
    else:
        report.add("5h. Approval Verification Mode", "PASS", approval_ver_mode)

    approval_task_id = _approval_task_id_value(text)
    id_ok = approval_task_id is not None and task_id_in_text(task_id, approval_task_id)
    ver_ok = plan_ver is not None and re.search(rf"\bv{plan_ver}\b", text)
    if id_ok and ver_ok:
        report.add("5b. 批准对象一致", "PASS", f"{task_id} / v{plan_ver}")
    else:
        details = []
        if not id_ok:
            details.append(f"Task ID 不是 {task_id}")
        if not ver_ok:
            details.append(f"未锁定 Plan Version v{plan_ver or 'NN'}")
        report.add("5b. 批准对象一致", "FAIL", "；".join(details))

    plan_path, _ = _find_latest(directory, PLAN_FILE_PATTERN)
    plan_text = _read(plan_path) if plan_path is not None else ""
    plan_writes, plan_forbidden, _ = _scope_from_plan(plan_text)
    approval_write_values = _approval_field_block(text, "Approved Write Boundaries")
    approval_forbidden_values = _approval_field_block(text, "Explicitly Forbidden")
    approval_writes = [
        parsed
        for value in (approval_write_values or "").splitlines()
        if (parsed := _parse_scope_item(re.sub(r"^\s*[-*]\s*", "", value))) is not None
    ]
    approval_forbidden = [
        parsed
        for value in (approval_forbidden_values or "").splitlines()
        if (parsed := _parse_forbidden_item(re.sub(r"^\s*[-*]\s*", "", value))) is not None
    ]
    if sorted(approval_writes) != plan_writes:
        report.add(
            "5c. 批准写入边界",
            "FAIL",
            f"批准记录 {sorted(approval_writes)} 与 PLAN {plan_writes} 不一致",
        )
    elif sorted(approval_forbidden) != plan_forbidden:
        report.add(
            "5c. 批准写入边界",
            "FAIL",
            f"批准记录禁止区 {sorted(approval_forbidden)} 与 PLAN {plan_forbidden} 不一致",
        )
    else:
        report.add("5c. 批准写入边界", "PASS", "写入边界与禁止区同 PLAN 一致")

    plan_auth = _normalize_value(_field_value(plan_text, "Computer-Use Authorization") or "")
    approval_auth = _normalize_value(_field_value(text, "Computer-Use Authorization") or "")
    if plan_auth != approval_auth or not approval_auth:
        report.add(
            "5d. Computer-Use Authorization",
            "FAIL",
            f"PLAN={plan_auth or '缺失'}，批准记录={approval_auth or '缺失'}",
        )
    else:
        report.add("5d. Computer-Use Authorization", "PASS", approval_auth)

    approval_workflow = _normalize_value(_field_value(text, "Workflow Version") or "")
    plan_workflow = _normalize_value(_field_value(plan_text, "Workflow Version") or "")
    if approval_workflow != WORKFLOW_VERSION or plan_workflow != approval_workflow:
        report.add(
            "5e. Approval Workflow Version",
            "FAIL",
            f"PLAN={plan_workflow or '缺失'}，批准记录={approval_workflow or '缺失'}",
        )
    else:
        report.add("5e. Approval Workflow Version", "PASS", approval_workflow)

    approved_base = _approval_base_commit(text)
    planned_base = _plan_base_commit(plan_text)
    if (
        not approved_base
        or not planned_base
        or approved_base.casefold() != planned_base.casefold()
    ):
        report.add(
            "5f. Approval Base Commit",
            "FAIL",
            f"PLAN={planned_base or '缺失'}，批准记录={approved_base or '缺失'}",
        )
    else:
        report.add("5f. Approval Base Commit", "PASS", approved_base)

    if _plan_blueprint_mode(plan_text) == "LOCKED":
        plan_units, _, _ = _parse_plan_blueprint(plan_text)
        expected_ids = {unit["Unit"] for unit in plan_units}
        approval_bp = _normalize_value(_field_value(text, "Core Code Blueprint") or "")
        found_ids = set(re.findall(r"BP-\d{2,}", approval_bp))
        if not approval_bp or "LOCKED" not in approval_bp.upper():
            report.add(
                "5g. Core Code Blueprint",
                "FAIL",
                "PLAN 已锁定核心基准代码，ApprovalRecord 必须声明 Core Code Blueprint: LOCKED (...)",
            )
        elif expected_ids and found_ids != expected_ids:
            report.add(
                "5g. Core Code Blueprint",
                "FAIL",
                f"锁定单元不一致：PLAN {sorted(expected_ids)}，批准记录 {sorted(found_ids)}",
            )
        else:
            report.add("5g. Core Code Blueprint", "PASS", approval_bp)
    else:
        report.add("5g. Core Code Blueprint", "PASS", "未启用 LOCKED")


def check_execution_report(
    directory: Path,
    report: Report,
    plan_ver: str | None,
    l0: bool = False,
) -> None:
    path, count = _find_latest(directory, EXEC_REPORT_PATTERN)
    if path is None:
        if l0:
            report.add(
                "6. ExecutionReport-Axx.md",
                "PASS",
                "L0 快速通道省略 ExecutionReport（由 verify 实跑门禁与 Git Diff 审计兜底）",
            )
            return
        report.add("6. ExecutionReport-Axx.md", "FAIL", "缺少 A01-A03 执行报告")
        return
    text = _read(path)
    missing = [section for section in EXEC_REPORT_SECTIONS if not _has_heading(text, section)]
    if missing:
        report.add(
            "6. ExecutionReport-Axx.md",
            "FAIL",
            f"缺少章节：{'; '.join(missing)}",
        )
    else:
        report.add(
            "6. ExecutionReport-Axx.md",
            "PASS",
            _latest_detail(f"{path.name}，4 章精简结构齐全", count),
        )

    conclusion_match = CONCLUSION_LINE_RE.search(text)
    if conclusion_match is None:
        report.add("6a. 报告结论", "FAIL", "未找到整行 Conclusion")
    else:
        conclusion = _normalize_value(conclusion_match.group(1))
        if "/" in conclusion or _is_placeholder_value(conclusion):
            report.add("6a. 报告结论", "FAIL", f"结论仍有占位或选项：{conclusion}")
        elif conclusion in CONCLUSION_ENUM:
            report.add("6a. 报告结论", "PASS", f"Conclusion: {conclusion}")
        else:
            report.add(
                "6a. 报告结论",
                "FAIL",
                "Conclusion 必须为 PASS / PASS WITH WARNINGS / FAIL / BLOCKED / NOT RUN",
            )

    task_value = _field_value(text, "Task ID")
    if task_value is not None and task_id_in_text(directory.name, task_value):
        report.add("6b. Task ID 一致", "PASS", directory.name)
    else:
        report.add("6b. Task ID 一致", "FAIL", f"报告未引用目录 Task ID {directory.name}")

    if plan_ver is None and l0:
        report.add("6c. 版本引用一致", "PASS", "L0 快速通道无 PLAN，跳过版本引用")
    elif plan_ver is None:
        report.add("6c. 版本引用一致", "FAIL", "目录内无 Plan-vNN.md")
    elif re.search(rf"\bv{plan_ver}\b", text):
        report.add("6c. 版本引用一致", "PASS", f"引用批准版本 v{plan_ver}")
    else:
        report.add("6c. 版本引用一致", "FAIL", f"未引用批准版本 v{plan_ver}")

    workflow = _normalize_value(_field_value(text, "Workflow Version") or "")
    if workflow != WORKFLOW_VERSION:
        report.add(
            "6d. Report Workflow Version",
            "FAIL",
            f"执行报告必须声明 Workflow Version: {WORKFLOW_VERSION}",
        )
    else:
        report.add("6d. Report Workflow Version", "PASS", workflow)

    plan_path, _ = _find_latest(directory, PLAN_FILE_PATTERN)
    plan_text = _read(plan_path) if plan_path is not None else ""
    if plan_path is None and l0:
        brief_path = directory / "TaskBrief.md"
        brief_text = _read(brief_path) if brief_path.is_file() else ""
        l0_contract = _parse_l0_contract(brief_text)
        plan_contracts = [l0_contract] if l0_contract else []
        approved_auth = _normalize_value(
            _field_value(brief_text, "Computer-Use Authorization") or ""
        )
    else:
        plan_contracts, _ = _parse_plan_gate_matrix(plan_text)
        approval_path = directory / "ApprovalRecord.md"
        approval_text = _read(approval_path) if approval_path.is_file() else ""
        approved_auth = _normalize_value(
            _field_value(approval_text, "Computer-Use Authorization") or ""
        )
    plan_by_id = {item["AC"]: item for item in plan_contracts}
    mapping, mapping_errors = _parse_report_ac_evidence(text)
    if plan_by_id and set(mapping) != set(plan_by_id):
        mapping_errors.append(
            f"AC 集合不一致：PLAN {sorted(plan_by_id)}，报告 {sorted(mapping)}"
        )
    for ac_id, item in mapping.items():
        if _is_placeholder_value(item["Result"]) or item["Result"] not in AC_RESULTS:
            mapping_errors.append(
                f"{ac_id} Result 必须为 {'/'.join(sorted(AC_RESULTS))}，当前 {item['Result'] or '空'}"
            )
        if _is_placeholder_value(item["Key Output / Evidence"]):
            mapping_errors.append(f"{ac_id} Key Output / Evidence 为空或占位")
    if mapping_errors:
        report.add("6e. Gate & AC Evidence", "FAIL", "；".join(mapping_errors))
    else:
        report.add("6e. Gate & AC Evidence", "PASS", f"{len(mapping)} 条 AC 与 PLAN 一致")

    computer_errors = _check_computer_use_record(
        text,
        approved_authorization=approved_auth,
    )
    if computer_errors:
        report.add("6g. Computer-Use Record", "FAIL", "；".join(computer_errors))
    else:
        report.add("6g. Computer-Use Record", "PASS", "使用状态与授权一致")

    if not l0 and _plan_blueprint_mode(plan_text) == "LOCKED":
        plan_units, _, _ = _parse_plan_blueprint(plan_text)
        plan_bp_map = {unit["Unit"]: unit for unit in plan_units}
        fidelity_map, fidelity_errors = _parse_report_blueprint_fidelity(text)
        if plan_bp_map and set(fidelity_map) != set(plan_bp_map):
            fidelity_errors.append(
                f"Blueprint 单元不一致：PLAN {sorted(plan_bp_map)}，报告 {sorted(fidelity_map)}"
            )
        for uid, entry in fidelity_map.items():
            if entry["Fidelity"] not in BLUEPRINT_FIDELITY_ENUM:
                fidelity_errors.append(
                    f"{uid} Fidelity 必须为 VERBATIM 或 COSMETIC，当前 {entry['Fidelity'] or '空'}"
                )
            if _is_placeholder_value(entry["Notes"]):
                fidelity_errors.append(f"{uid} 缺少 Notes 说明")
            plan_unit = plan_bp_map.get(uid)
            if plan_unit is not None and entry["Target Path"] != plan_unit["Target Path"]:
                fidelity_errors.append(
                    f"{uid} Target Path={entry['Target Path']} 与 PLAN {plan_unit['Target Path']} 不一致"
                )
        if fidelity_errors:
            report.add("6h. Blueprint Fidelity", "FAIL", "；".join(fidelity_errors))
        else:
            report.add("6h. Blueprint Fidelity", "PASS", f"{len(fidelity_map)} 个单元保真记录齐全")
    else:
        report.add("6h. Blueprint Fidelity", "PASS", "未启用 LOCKED")


def _extract_ceo_decision(text: str) -> str | None:
    signoff_sec = _section_text(text, "CEO Final Sign-off")
    if signoff_sec:
        val = _field_value(signoff_sec, "Decision")
        if val is not None:
            return _normalize_value(val)
    match = re.search(
        r"^(?:[-*]\s+)?(?:\*\*)?(?:用户决定|CEO Decision)(?:\*\*)?[:：][ \t]*(.+?)[ \t]*$",
        text,
        re.MULTILINE,
    )
    return _normalize_value(match.group(1)) if match else None


def check_acceptance(directory: Path, report: Report, l0: bool = False) -> None:
    path = directory / "Acceptance.md"
    if not path.is_file():
        report.add("7. Acceptance.md", "FAIL", "缺少 Acceptance.md（请先运行 workflow-cli.py verify）")
        return
    text = _read(path)
    decision = _extract_ceo_decision(text)
    if decision is None:
        report.add("7. Acceptance.md", "FAIL", "未找到 CEO Final Sign-off Decision")
    elif "/" in decision or _is_placeholder_value(decision) or decision.upper() == "PENDING":
        report.add("7. Acceptance.md", "FAIL", f"CEO 决定尚未签收：{decision}")
    elif decision.upper() in ACCEPTANCE_DECISIONS:
        report.add("7. Acceptance.md", "PASS", f"CEO 决定：{decision.upper()}")
    else:
        report.add(
            "7. Acceptance.md",
            "FAIL",
            "Decision 必须为 ACCEPT / ACCEPT WITH FOLLOW-UP / REJECT",
        )

    workflow = _normalize_value(_field_value(text, "Workflow Version") or "")
    if workflow != WORKFLOW_VERSION:
        report.add(
            "7a. Acceptance Workflow Version",
            "FAIL",
            f"Acceptance 必须声明 Workflow Version: {WORKFLOW_VERSION}",
        )
    else:
        report.add("7a. Acceptance Workflow Version", "PASS", workflow)

    plan_path, _ = _find_latest(directory, PLAN_FILE_PATTERN)
    plan_text = _read(plan_path) if plan_path is not None else ""
    if plan_path is None and l0:
        brief_path = directory / "TaskBrief.md"
        brief_text = _read(brief_path) if brief_path.is_file() else ""
        l0_contract = _parse_l0_contract(brief_text)
        plan_contracts = [l0_contract] if l0_contract else []
    else:
        plan_contracts, _ = _parse_plan_gate_matrix(plan_text)
    plan_by_id = {item["AC"]: item for item in plan_contracts}
    contracts, _, errors = _parse_acceptance_contract(text)
    if plan_by_id and set(contracts) != set(plan_by_id):
        errors.append(
            f"AC 集合不一致：PLAN {sorted(plan_by_id)}，ACCEPTANCE {sorted(contracts)}"
        )
    for ac_id, item in contracts.items():
        if _is_placeholder_value(item["Result"]) or item["Result"] not in AC_RESULTS:
            errors.append(
                f"{ac_id} Result 必须为 {'/'.join(sorted(AC_RESULTS))}，当前 {item['Result'] or '空'}"
            )
        plan_item = plan_by_id.get(ac_id)
        if plan_item is not None:
            if item["Class"] != plan_item["Class"] or item["Executor"] != plan_item["Executor"]:
                errors.append(f"{ac_id} Class/Executor 与 PLAN 不一致")
    if errors:
        report.add("7b. AC 验收契约", "FAIL", "；".join(errors))
    else:
        report.add("7b. AC 验收契约", "PASS", f"{len(contracts)} 条 AC 与 PLAN 一致")

    ver_mode = _effective_verification_mode(directory, l0=l0)
    semantic_sec = _section_text(text, "Semantic Audit (L2 Watchdog)")
    semantic_status = _normalize_value(_field_value(semantic_sec, "Status") or "").upper()
    if ver_mode == "AI_WATCHDOG":
        if semantic_status not in SEMANTIC_AUDIT_VALID:
            report.add(
                "7d. L2 Semantic Audit",
                "FAIL",
                f"Verification Mode 为 AI_WATCHDOG，Semantic Audit Status 必须为 PASS / PASS WITH WARNINGS / FAIL，当前 {semantic_status or '缺失'}",
            )
        else:
            report.add("7d. L2 Semantic Audit", "PASS", semantic_status)
    else:
        report.add("7d. L2 Semantic Audit", "PASS", f"免独立会话（{ver_mode}）")

    if not l0 and _plan_blueprint_mode(plan_text) == "LOCKED" and ver_mode == "AI_WATCHDOG":
        plan_units, _, _ = _parse_plan_blueprint(plan_text)
        expected_ids = {unit["Unit"] for unit in plan_units}
        review_map, review_errors = _parse_acceptance_blueprint_review(text)
        if expected_ids and set(review_map) != expected_ids:
            review_errors.append(
                f"Blueprint 单元不一致：PLAN {sorted(expected_ids)}，验收 {sorted(review_map)}"
            )
        for uid, entry in review_map.items():
            bp_dec = entry["Decision"]
            if bp_dec not in BLUEPRINT_REVIEW_ENUM:
                review_errors.append(
                    f"{uid} Decision 必须为 INTACT / COSMETIC_ONLY / VIOLATION，当前 {bp_dec or '空'}"
                )
            elif bp_dec == "VIOLATION":
                review_errors.append(f"{uid} 核心蓝图存在 VIOLATION 偏移")
            if _is_placeholder_value(entry["Evidence"]):
                review_errors.append(f"{uid} 缺少 Evidence")
        if review_errors:
            report.add("7c. Blueprint Fidelity Review", "FAIL", "；".join(review_errors))
        else:
            report.add(
                "7c. Blueprint Fidelity Review",
                "PASS",
                f"{len(review_map)} 个核心单元核验通过",
            )
    else:
        report.add("7c. Blueprint Fidelity Review", "PASS", "未启用 LOCKED+AI_WATCHDOG 复核")


def check_recon_report(directory: Path, report: Report) -> None:
    path = directory / "ReconReport.md"
    if not path.is_file():
        report.add("3. ReconReport.md", "PASS", "未触发只读调查")
        return
    text = _read(path)
    missing = [section for section in RECON_SECTIONS if not _has_heading(text, section)]
    if missing:
        report.add("3. ReconReport.md", "FAIL", f"缺少章节：{'; '.join(missing)}")
    else:
        report.add("3. ReconReport.md", "PASS", "6 节齐全")


def validate(task_dir: Path, mode: str, l0: bool = False) -> Report:
    report = Report(task_dir=str(task_dir), mode=mode, l0=l0)
    if mode not in MODES:
        report.add("校验模式", "FAIL", f"{WORKFLOW_VERSION} 仅支持 {'/'.join(MODES)}")
        return report
    if not task_dir.is_dir():
        report.add("任务目录", "FAIL", f"{task_dir} 不存在")
        return report
    task_kind = classify_task_id(task_dir.name)
    if task_kind == "current":
        report.add("任务目录命名", "PASS", task_dir.name)
    elif task_kind == "legacy":
        report.add("任务目录命名", "WARN", legacy_warning(task_dir.name))
    else:
        report.add("任务目录命名", "FAIL", f"{task_dir.name} 不符合 {TASK_ID_HINT}")

    check_project_profile(task_dir, report)
    plan_path, _ = _find_latest(task_dir, PLAN_FILE_PATTERN)
    plan_ver = (
        PLAN_FILE_PATTERN.match(plan_path.name).group(1)  # type: ignore[union-attr]
        if plan_path is not None
        else None
    )

    if l0:
        check_task_brief(task_dir, report, l0=True)
        check_plan_l0(task_dir, report)
        approval = task_dir / "ApprovalRecord.md"
        if approval.is_file():
            check_approval_record(task_dir, report, task_dir.name, plan_ver)
        if mode in {"watchdog", "archive"}:
            check_execution_report(task_dir, report, plan_ver, l0=True)
            check_diff_scope(task_dir, report, mode=mode, l0=True)
        if mode == "archive":
            check_acceptance(task_dir, report, l0=True)
        return report

    check_task_brief(task_dir, report)
    check_context_manifest(task_dir, report, task_dir.name)
    check_recon_report(task_dir, report)
    check_plan(task_dir, report, mode, plan_ver)
    if mode in {"worker", "watchdog", "archive"}:
        check_approval_record(task_dir, report, task_dir.name, plan_ver)
    if mode in {"watchdog", "archive"}:
        check_execution_report(task_dir, report, plan_ver)
        check_diff_scope(task_dir, report, mode=mode, l0=False)
    if mode == "archive":
        check_acceptance(task_dir, report, l0=False)
    return report


def list_required(mode: str, l0: bool = False) -> str:
    if l0:
        mode_items = {
            "planner": ["TaskBrief.md（L0 mini 即可）"],
            "worker": ["TaskBrief.md（L0 mini 即可）"],
            "watchdog": ["TaskBrief.md（ExecutionReport-A0x.md 可选）"],
            "archive": ["TaskBrief.md", "Acceptance.md（ExecutionReport-A0x.md 可选）"],
        }
        lines = [
            f"模式 {mode}（{WORKFLOW_VERSION} L0）：Plan/ApprovalRecord/FeedDrop 可省略；"
            "若存在 PLAN，任意非 L0 计划均失败。"
        ]
        lines.extend(f"  - {item}" for item in mode_items[mode])
        return "\n".join(lines)
    common = [
        f"TaskBrief.md（4 块精简卡片，{WORKFLOW_VERSION}，含 Base Commit）",
        "Plan-vNN.md（0.Metadata + 6 章，含 Verification Mode / Gate Matrix）",
    ]
    mode_items = {
        "planner": common,
        "worker": common + ["ApprovalRecord.md（PLAN 必须 APPROVED）"],
        "watchdog": common
        + ["ApprovalRecord.md（PLAN 必须 APPROVED）", "ExecutionReport-A0x.md（4 章）"],
        "archive": common
        + [
            "ApprovalRecord.md（PLAN 必须 APPROVED）",
            "ExecutionReport-A0x.md（4 章）",
            "Acceptance.md（verify 底稿 + L2 语义审计[如启用] + CEO 签收）",
        ],
    }
    lines = [
        f"模式 {mode} 必查件（{WORKFLOW_VERSION} Agent-First 零拷贝；"
        "FeedDrop/ReconReport 按需；watchdog/archive 自动审计 Git Diff）："
    ]
    lines.extend(f"  - {item}" for item in mode_items[mode])
    return "\n".join(lines)


def add_validate_arguments(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Register validate / task validate subcommand arguments onto parser."""
    parser.add_argument("task_dir", nargs="?", help="任务 ID（如 tsk-01）或任务目录路径")
    parser.add_argument("-p", "--project", help="可选项目根目录（传入纯 Task ID 时用于定位）")
    parser.add_argument(
        "--role",
        "--for",
        dest="mode",
        default="worker",
        metavar="ROLE",
        help="planner|worker|watchdog|archive（默认 worker；兼容 --for）",
    )
    parser.add_argument(
        "-l",
        "--level",
        dest="level",
        help="任务等级 L0|L1|L2|L3（L0 启用快速通道规则）",
    )
    parser.add_argument("--l0", action="store_true", help="L0 快速通道（兼容旧别名）")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--list", action="store_true", help="列出必查件")
    return parser


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=f"校验 {WORKFLOW_VERSION} 交接包、证据与 Diff 边界"
    )
    return add_validate_arguments(parser)


def run_validate_args(
    args: argparse.Namespace,
    error_fn: Callable[[str], None] | None = None,
) -> int:
    """Execute validate command from parsed argparse namespace."""
    def fail(message: str) -> None:
        if error_fn is not None:
            error_fn(message)
        raise ValueError(message)

    if args.mode not in MODES:
        hint = LEGACY_MODE_HINTS.get(args.mode)
        migration = f"；请改用 --role {hint}" if hint else ""
        fail(f"{WORKFLOW_VERSION} 模式仅支持 {'/'.join(MODES)}，收到 {args.mode}{migration}")
    l0 = resolve_l0_flag(
        bool(args.l0),
        getattr(args, "level", None),
        error_fn=fail,
    )
    if args.list:
        print(list_required(args.mode, l0))
        return 0
    if not args.task_dir:
        fail("请提供任务 ID（如 tsk-01）或任务目录，或使用 --list")
    resolved_task = resolve_task_dir_arg(args.task_dir, project=getattr(args, "project", None))
    report = validate(resolved_task, args.mode, l0)
    print(report.to_json() if args.json else report.render())
    return 0 if report.ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return run_validate_args(args, error_fn=parser.error)


if __name__ == "__main__":
    sys.exit(main())
