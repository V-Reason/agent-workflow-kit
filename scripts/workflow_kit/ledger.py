"""Deterministic 0-token ledger maintenance for ProjectBoard.md and Workflow/Metrics.md."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

BOARD_RELPATH = "AgentContext/ProjectBoard.md"
METRICS_RELPATH = "AgentContext/Workflow/Metrics.md"


def _now_short() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")


def _today() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d")


def _sanitize_cell(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace("|", "/").strip()) or "-"


def _split_section(text: str, heading: str) -> tuple[str, str, str] | None:
    """Split markdown text into (before_section, section_body, after_section)."""
    pattern = re.compile(rf"^(##\s+{re.escape(heading)}\s*)$", re.MULTILINE)
    match = pattern.search(text)
    if match is None:
        return None
    next_heading = re.compile(r"^##\s+", re.MULTILINE).search(text, match.end())
    end = next_heading.start() if next_heading is not None else len(text)
    return text[: match.end()], text[match.end() : end], text[end:]


def _upsert_table_row(
    section_body: str,
    *,
    key_col_index: int,
    key_value: str,
    new_cells: list[str],
) -> str:
    """Update an existing markdown table row matching key_value, or append a new row."""
    lines = section_body.splitlines()
    row_line = "| " + " | ".join(_sanitize_cell(c) for c in new_cells) + " |"
    last_table_idx = -1
    matched_idx = -1

    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not (stripped.startswith("|") and stripped.endswith("|")):
            continue
        last_table_idx = idx
        raw_cells = [c.strip() for c in stripped.strip("|").split("|")]
        if all(re.fullmatch(r":?-{3,}:?", c.replace(" ", "")) for c in raw_cells):
            continue
        if len(raw_cells) > key_col_index and raw_cells[key_col_index].strip("` ") == key_value:
            matched_idx = idx

    if matched_idx >= 0:
        lines[matched_idx] = row_line
    elif last_table_idx >= 0:
        lines.insert(last_table_idx + 1, row_line)
    else:
        lines.append(row_line)

    result = "\n".join(lines).rstrip()
    return result + "\n\n" if result else "\n"


def _delete_table_rows(
    section_body: str,
    *,
    key_col_index: int,
    key_value: str,
) -> str:
    """Delete all data rows in a markdown table whose key_col_index matches key_value."""
    lines = section_body.splitlines()
    out: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|"):
            raw_cells = [c.strip() for c in stripped.strip("|").split("|")]
            if (
                not all(re.fullmatch(r":?-{3,}:?", c.replace(" ", "")) for c in raw_cells)
                and len(raw_cells) > key_col_index
                and raw_cells[key_col_index].strip("` ") == key_value
            ):
                continue
        out.append(line)
    result = "\n".join(out).rstrip()
    return result + "\n\n" if result else "\n"


def _existing_ticket_cells(board_text: str, task_id: str) -> list[str] | None:
    parts = _split_section(board_text, "Ticket Index")
    if parts is None:
        return None
    _, body, _ = parts
    for line in body.splitlines():
        stripped = line.strip()
        if not (stripped.startswith("|") and stripped.endswith("|")):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if len(cells) >= 7 and cells[0].strip("` ") == task_id:
            return cells[:7]
    return None


def upsert_board_ticket(
    project_root: Path,
    *,
    task_id: str,
    level: str | None = None,
    status: str | None = None,
    branch: str | None = None,
    plan_version: str | None = None,
    modules: str | None = None,
    summary: str | None = None,
) -> bool:
    """Idempotently create or update a task row in AgentContext/ProjectBoard.md."""
    board_path = project_root / BOARD_RELPATH
    if not board_path.is_file():
        return False
    text = board_path.read_text(encoding="utf-8")
    parts = _split_section(text, "Ticket Index")
    if parts is None:
        return False
    existing = _existing_ticket_cells(text, task_id) or [
        task_id,
        "L1",
        "PLANNING",
        f"ai/{task_id}",
        "-",
        "-",
        "-",
    ]
    merged = [
        task_id,
        level if level is not None else existing[1],
        status if status is not None else existing[2],
        branch if branch is not None else existing[3],
        plan_version if plan_version is not None else existing[4],
        modules if modules is not None else existing[5],
        summary if summary is not None else existing[6],
    ]
    before, body, after = parts
    updated_body = _upsert_table_row(
        body,
        key_col_index=0,
        key_value=task_id,
        new_cells=merged,
    )
    updated = (before + updated_body + after).rstrip() + "\n"
    board_path.write_text(updated, encoding="utf-8")
    return True


def upsert_board_attention(
    project_root: Path,
    *,
    item: str,
    task_id: str,
    status: str,
    prompt: str,
    updated_at: str | None = None,
) -> bool:
    """Idempotently add or update a task's blocking entry in Attention Queue."""
    board_path = project_root / BOARD_RELPATH
    if not board_path.is_file():
        return False
    text = board_path.read_text(encoding="utf-8")
    parts = _split_section(text, "Attention Queue")
    if parts is None:
        return False
    before, body, after = parts
    updated_body = _upsert_table_row(
        body,
        key_col_index=1,
        key_value=task_id,
        new_cells=[item, task_id, status, prompt, updated_at or _now_short()],
    )
    updated = (before + updated_body + after).rstrip() + "\n"
    board_path.write_text(updated, encoding="utf-8")
    return True


def clear_board_attention(project_root: Path, task_id: str) -> bool:
    """Remove any Attention Queue rows for task_id."""
    board_path = project_root / BOARD_RELPATH
    if not board_path.is_file():
        return False
    text = board_path.read_text(encoding="utf-8")
    parts = _split_section(text, "Attention Queue")
    if parts is None:
        return False
    before, body, after = parts
    updated_body = _delete_table_rows(body, key_col_index=1, key_value=task_id)
    updated = (before + updated_body + after).rstrip() + "\n"
    if updated == text:
        return False
    board_path.write_text(updated, encoding="utf-8")
    return True


def remove_board_ticket(project_root: Path, task_id: str) -> bool:
    """Remove any Ticket Index rows for task_id."""
    board_path = project_root / BOARD_RELPATH
    if not board_path.is_file():
        return False
    text = board_path.read_text(encoding="utf-8")
    parts = _split_section(text, "Ticket Index")
    if parts is None:
        return False
    before, body, after = parts
    updated_body = _delete_table_rows(body, key_col_index=0, key_value=task_id)
    updated = (before + updated_body + after).rstrip() + "\n"
    if updated == text:
        return False
    board_path.write_text(updated, encoding="utf-8")
    return True


def _format_rate(numerator: int, denominator: int) -> str:
    if denominator <= 0:
        return "N/A"
    pct = round((numerator / denominator) * 100)
    return f"{numerator}/{denominator} ({pct}%)"


def _parse_table_data_rows(section_body: str) -> list[list[str]]:
    rows: list[list[str]] = []
    seen_header = False
    for line in section_body.splitlines():
        stripped = line.strip()
        if not (stripped.startswith("|") and stripped.endswith("|")):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if all(re.fullmatch(r":?-{3,}:?", c.replace(" ", "")) for c in cells):
            seen_header = True
            continue
        if not seen_header:
            continue
        rows.append(cells)
    return rows


def _refresh_periodic_summary(text: str) -> str:
    """Deterministically recompute monthly YYYY-MM rollups in Periodic Summary from Task Run Log."""
    log_parts = _split_section(text, "Task Run Log")
    summary_parts = _split_section(text, "Periodic Summary")
    if log_parts is None or summary_parts is None:
        return text

    log_rows = _parse_table_data_rows(log_parts[1])
    existing_notes: dict[str, tuple[str, str]] = {}
    for row in _parse_table_data_rows(summary_parts[1]):
        if len(row) >= 8:
            existing_notes[row[0]] = (row[6], row[7])

    grouped: dict[str, list[list[str]]] = {}
    for row in log_rows:
        if len(row) < 10:
            continue
        date_cell = row[0]
        period = date_cell[:7] if re.match(r"^\d{4}-\d{2}", date_cell) else "all"
        grouped.setdefault(period, []).append(row)

    summary_lines = [
        "",
        "| 周期 | 任务数 | 越权修改 | 一次批准率 | Worker 首过率 | 最终成功率 | CEO 干预分钟 | 备注 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for period in sorted(grouped):
        rows = grouped[period]
        total = len(rows)
        violations_sum = 0
        approve_yes = 0
        approve_denom = 0
        worker_yes = 0
        worker_denom = 0
        accepted = 0
        for row in rows:
            try:
                violations_sum += int(re.search(r"\d+", row[7]).group(0))  # type: ignore[union-attr]
            except (AttributeError, ValueError):
                pass
            if row[4].upper() in {"YES", "NO"}:
                approve_denom += 1
                if row[4].upper() == "YES":
                    approve_yes += 1
            if row[6].upper() in {"YES", "NO"}:
                worker_denom += 1
                if row[6].upper() == "YES":
                    worker_yes += 1
            if row[9].upper() in {"ACCEPT", "ACCEPT WITH FOLLOW-UP"}:
                accepted += 1
        ceo_min, note = existing_notes.get(period, ("-", "-"))
        cells = [
            period,
            str(total),
            str(violations_sum),
            _format_rate(approve_yes, approve_denom),
            _format_rate(worker_yes, worker_denom),
            _format_rate(accepted, total),
            ceo_min,
            note,
        ]
        summary_lines.append("| " + " | ".join(_sanitize_cell(c) for c in cells) + " |")

    before, _, after = summary_parts
    rebuilt_body = "\n".join(summary_lines) + "\n\n"
    return (before + rebuilt_body + after).rstrip() + "\n"


def remove_metrics_row(project_root: Path, task_id: str) -> bool:
    """Remove any Task Run Log rows for task_id in Workflow/Metrics.md."""
    metrics_path = project_root / METRICS_RELPATH
    if not metrics_path.is_file():
        return False
    text = metrics_path.read_text(encoding="utf-8")
    parts = _split_section(text, "Task Run Log")
    if parts is None:
        return False
    before, body, after = parts
    updated_body = _delete_table_rows(body, key_col_index=1, key_value=task_id)
    updated = _refresh_periodic_summary((before + updated_body + after).rstrip() + "\n")
    if updated == text:
        return False
    metrics_path.write_text(updated, encoding="utf-8")
    return True


def append_metrics_row(
    project_root: Path,
    *,
    task_id: str,
    level: str,
    plan_version: str,
    first_pass_approve: str,
    attempt: str,
    first_pass_worker: str,
    violations: int,
    verification_mode: str,
    decision: str,
    date_str: str | None = None,
) -> bool:
    """Idempotently append or update a task's objective metrics row in Workflow/Metrics.md."""
    metrics_path = project_root / METRICS_RELPATH
    if not metrics_path.is_file():
        return False
    text = metrics_path.read_text(encoding="utf-8")
    parts = _split_section(text, "Task Run Log")
    if parts is None:
        return False
    before, body, after = parts
    updated_body = _upsert_table_row(
        body,
        key_col_index=1,
        key_value=task_id,
        new_cells=[
            date_str or _today(),
            task_id,
            level,
            plan_version,
            first_pass_approve,
            attempt,
            first_pass_worker,
            str(violations),
            verification_mode,
            decision,
        ],
    )
    updated = _refresh_periodic_summary((before + updated_body + after).rstrip() + "\n")
    metrics_path.write_text(updated, encoding="utf-8")
    return True
