# EXECUTION REPORT — tsk-NN (A01)

> Worker 每次尝试一份（A01–A03）；硬纪律：只引用 `AC-01..NN` 编号，禁抄题干，同一命令与输出只允许出现一次。

Task ID: tsk-NN / Plan Version: vNN / Attempt: A01
Workflow Version: v5.0
Branch / Base Commit: <分支 / commit>
Conclusion: PASS

## 1. Preflight & Actual Changes
- Preflight: APPROVED vNN 已核对；工作区状态与边界确认无冲突
- Planned Writes:
  - MODIFY `<路径、目录前缀或 glob 模式>`
  - CREATE `<路径、目录前缀或 glob 模式>`
- Actual Changes:
  - Created: <路径列表或 none>
  - Modified: <路径列表或 none>
  - Deleted: <默认 none>
- Computer-Use Used: NO
- Computer-Use Authorization: NONE

## 2. Gate & AC Evidence
| AC | Command | Exit Code | Result | Key Output / Evidence |
| --- | --- | --- | --- | --- |
| AC-01 | `<单行门禁命令>` | 0 | PASS | <简明关键指标或日志摘录> |
| AC-02 | MANUAL | - | NOT RUN | 待 CEO 人工验收 |

<!-- 仅当视觉证据用于非自动项时补充：
- Visual Purpose: <观察目的>
- Visual Scenario: <执行场景>
- Visual Expected: <期望结果>
-->

<!-- 仅当 Plan 声明 Core Code Blueprint: LOCKED 时补充：
### Blueprint Fidelity
| Unit | Target Path | Fidelity | Notes |
| --- | --- | --- | --- |
| BP-01 | <路径> | VERBATIM / COSMETIC | <原样落盘或仅外围格式/导入/注解说明> |
-->

## 3. Deviations & Remaining Issues
- none

## 4. Rollback
- 基于 `<Base Commit>` 的最小回滚命令，不覆盖用户未提交修改。
