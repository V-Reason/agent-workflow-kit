# Agent Workflow Kit v5.0 托管宪法

> 本段由 `scripts/workflow-cli.py` 托管（去厂商化、≤100 行）。可在标记外补充项目规则，勿手工修改标记内内容。

## 最高安全红线

1. **CEO 终审权**：计划批准（`approve`）与最终签收（`accept`）归 CEO；AI 严禁调用。
2. **批准边界施工**：Worker 仅可修改 `ApprovalRecord.md` 批准的 `Write Boundaries`，严禁命中 `Forbidden` 或越权修改依赖/配置/公共接口/序列化/资产（Protected Changes）。
3. **机器证据唯一**：仅真实命令、退出码、测试输出与 `git diff` 有效；禁止伪造 PASS、删减或弱化既有断言。
4. **Git 默认只读**：`commit / merge / push / tag / reset` 须 CEO 明确授权；禁止未授权 Computer-Use（须 `AUTHORIZED: TARGET=...; ACTIONS=...; SCOPE=...` 三段齐全）。
5. **独立顶层会话（禁跨角色派子 Agent）**：四角色必须由 CEO 分别在**独立顶层会话**中开启，以便 CEO 直接讨论、审阅与控制模型档位。**严禁**任何角色私自派生子 Agent（`subagent` / `invoke_subagent` / `swarm` 等）充当或接力其他角色（如禁 Secretary 派 Planner、禁 Planner 派 Worker、禁 Worker 派 Watchdog）；本阶段交付完成后须立即停下交还 CEO。

## 四域物理目录（Agent-First 零拷贝）

- `AgentContext/ProjectBoard.md`：唯一动态台账（`Attention Queue` + `Ticket Index`，由 CLI 自动维护）。
- `AgentContext/Workflow/`：`WorkflowProfile.toml`、`WorkflowLock.toml`、`RoleModelPolicy.md`、`Metrics.md`。
- `AgentContext/Knowledge/`：6 静态文档（`Architecture`、`ModuleMap`、`BuildAndTest`、`Dependencies`、`DecisionLog`、`KnownIssues`）；严禁写入任务进度。
- `AgentContext/Tasks/`：`Templates/` 与 `tsk-NN/` 事务凭证；默认不生成 `FeedDrop/`，网页端按需 `task stage --chat`。

## 角色读取边界与双层门禁

- **技能**：位于 `.agents/skills/`（按 Profile 层分发：通用 5 技能；Unity2D 叠加 2 技能）；Worker 施工期独载 `worker-engine`，**禁读** `Workflow/*`、`Knowledge/DecisionLog.md`、`ProjectBoard.md` 及其他历史 `Tasks/*`。
- **流程**：`task new` → Planner（`0+6` Plan，默认 `CONTRACT_ONLY`）→ CEO `task approve` → Worker（`A01–A03`，4 章报告支持 `- 同批准边界`；L0 可省报告）→ CLI `task verify`（0-Token 实跑门禁 + Diff 审计）→ L2 按需独立 Watchdog 语义审计 → CEO `task accept`（自动刷看板、汇总 Metrics 并提示 Knowledge 同步）。
- **核心命令（支持短 ID `tsk-NN`；详参 `--help`）**：`task new [-l L0..L3] [-t]` / `task rm` / `task list` / `task validate --role planner|worker|watchdog|archive` / `task approve [--watchdog|--no-watchdog]` / `task verify` / `task accept -d` / `task stage --chat` / `project doctor`。
