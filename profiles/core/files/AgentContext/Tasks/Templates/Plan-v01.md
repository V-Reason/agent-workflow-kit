# PLAN — tsk-NN (v01)

> Planner 产出草案（Status 只能为 DRAFT / NEED_INVESTIGATION）；CEO 通过 `workflow-cli.py approve` 批准并生成 `ApprovalRecord.md`。

## 0. Metadata
- Task ID: tsk-NN / Plan Version: v01 / Status: DRAFT
- Workflow Version: v5.0
- Project Profile: <layer_versions>
- Profile Hash: <sha256:...>
- Task Level: L1 / Risk Level: R1
- Branch / Base Commit: <继承 TaskBrief 真实分支 / commit；无 Git 写可恢复副本时间>
- Verification Mode: MACHINE_GATE
  <!-- L0/L1 默认 MACHINE_GATE；L2/R2+ 默认 AI_WATCHDOG；可由 CEO approve --watchdog / --no-watchdog 覆盖 -->
- Computer-Use Authorization: NONE
  <!-- 如需授权：AUTHORIZED: TARGET=<窗口/应用>; ACTIONS=<动作白名单>; SCOPE=<目录/场景范围> -->
- Core Code Blueprint: CONTRACT_ONLY
  <!-- 默认 CONTRACT_ONLY（或 NONE）；仅高危数学/物理/并发/安全内核允许 LOCKED（总代码行数软上限 ≤ 200 行） -->
- Execution Attempt Cap: A01-A03
- Created At: <YYYY-MM-DD HH:MM 时区>

## 1. Objective & Non-goals
### Objective
- <可观察行为描述的目标与完成定义>
### Non-goals
- <明确不做的相邻重构、依赖升级或接口扩展>

## 2. Proposed Design
- 事实基线：<列出关键事实并标 VERIFIED / OBSERVED / INFERRED / UNKNOWN>
- 接口与数据契约：<模块职责、类型签名、DTO 契约、不变量与备选方案取舍；CONTRACT_ONLY 下禁写全量业务实现代码>

<!-- 可选：仅当 Core Code Blueprint: LOCKED 时添加（全部代码块合计软上限 ≤ 200 行）：
### Core Code Blueprint
| Unit | Target Path | Locked Elements |
| --- | --- | --- |
| BP-01 | <Write Boundaries 内路径> | <核心数学方程 / 状态机核 / 安全原语要点> |

#### BP-01 <Target Path>
```text
# 锁定内核代码
```
-->

## 3. File Scope
### Write Boundaries
- MODIFY `<目录/glob 或精确路径>`
- CREATE `<目录/glob 或精确路径>`
### Forbidden
- `<相邻高危路径或受保护配置>`
### Protected Changes
- 新增依赖、修改配置、修改公共接口、修改序列化格式或删除/重命名资产必须停止并升版重审

## 4. Execution Steps
| # | Target | Action | Check |
| --- | --- | --- | --- |
| 1 | `<路径>` | <最小可执行步骤> | <可观察检查点> |

## 5. Acceptance & Gate Matrix
> 自动化项写反引号单行命令（来自 `AgentContext/Knowledge/BuildAndTest.md`），由 `workflow-cli.py verify` 子进程实跑验 exit 0；需人工/复杂多进程项写 `MANUAL: <判据>`。

| AC | Class | Executor | Gate Command / Criterion | Expected |
| --- | --- | --- | --- | --- |
| AC-01 | WORKER_AUTOMATABLE | WORKER | `<单行可执行门禁命令>` | exit 0，全部通过 |
| AC-02 | CEO_MANUAL_ACCEPTANCE | CEO | MANUAL: <CEO 人工验收判据> | <期望结果> |

## 6. Risks & Rollback
- 风险与缓解：<主要风险及缓解措施>
- 回滚：基于 `<Base Commit>` 按文件撤销，不覆盖用户未提交修改。
