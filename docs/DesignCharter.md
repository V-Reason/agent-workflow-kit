# `agent-workflow-kit` 设计总纲（v5.0）

> **定位**：面向小型研发团队的本地 AI 工程协作工作流底座（PRD 与架构宪法）  
> **版本演进**：v4.x 确立了“四角色正交 + 声明式 Profile + CLI 签批门禁”；v5.0 基于真实项目实战复盘，在保持零越权、零无证据自证与高首过率的前提下，引入**顶层四域物理分层、域内正交化、Agent-First 零拷贝、`verify` 0-Token 机器门禁与蓝图限流**，大幅削减 Token 消耗与流程心智负担。

---

## 1. v5.0 核心架构演进（10 项拍板原则）

1. **顶层「四域物理分层」**：打破单层 14+ 文件平铺，建立 `ProjectBoard.md`（全局调度域）+ `Workflow/`（治理与度量域）+ `Knowledge/`（静态知识域）+ `Tasks/`（单任务事务域）的单一运行时布局。
2. **`Knowledge/` 6 文档严格正交**：保留全部关键知识能力维度（`Architecture`、`ModuleMap`、`BuildAndTest`、`Dependencies`、`DecisionLog`、`KnownIssues`），**严禁写入任务开发进度**；淘汰 `AgentReadme.md`、`ProjectOverview.md`（静态定位并入 `Architecture.md`）与独立 `CodingStandards.md`（并入根 `AGENTS.md` 托管块）。
3. **单任务一角色一凭证 + `AC-ID` 去重**：`TaskBrief` ≤ 40 行（4 块）、`Plan` `0+6` 章（第 5 章合并为唯一 `Acceptance & Gate Matrix`）、`ExecutionReport` 4 章（按 `AC-ID` 引用禁复抄）、`Acceptance` 双层结构；彻底废除 `ContextUpdateProposal.md`（验收后 Secretary 直改 `Knowledge/`，CEO 看 `git diff` 审阅）。
4. **Agent-First 零拷贝 + 按需 `stage --chat`**：日常 Agent 模式直读原路径，取消强制 `FeedDrop/` 物理拷贝与 `00-ContextManifest.md`；保留 `stage --chat` 供网页端按需打包（自动附带 `AGENTS.md` 与角色 `SKILL.md`）。
5. **双层验证门禁**：新增 0-Token `workflow-cli.py verify`（子进程实跑自动化门禁 + Git Diff 零越权审计 + 自动生成 `Acceptance.md`）；L0/L1 默认 `MACHINE_GATE` 免独立 AI Watchdog，L2/R2+ 默认 `AI_WATCHDOG`（1–2 回合只读语义审计，免重跑常规测试），支持 `approve --watchdog / --no-watchdog` 覆盖。
6. **CLI 接管机械台账 + Secretary 按需唤醒**：`new-task / approve / verify / accept` 自动维护 `ProjectBoard.md` 与 `Workflow/Metrics.md`；常规明确 L1 任务的 AI 会话压缩至 **`Planner` + `Worker` 仅 2 次**。
7. **`Core Code Blueprint` 分档限流**：默认 `CONTRACT_ONLY`（仅接口签名/DTO/不变量，禁写全量业务实现代码）；仅高危数学/物理/并发/安全内核允许 `LOCKED`（全部代码块合计软上限 ≤ 200 行）。
8. **7 个正交技能 + 角色最小读取白名单**：`task-brief-writer` 并入 `planner-orchestrator`；剥离与根 `AGENTS.md` 重复的全局条款；硬编码 Worker / Watchdog 最小读取白名单与禁读区。
9. **模型策略独立 + 百行去厂商化 `AGENTS.md`**：模型路由与价格参考迁入 `Workflow/RoleModelPolicy.md`（`SEEDED`）；根 `AGENTS.md` 严控 ≤ 100 行且完全去厂商化。
10. **单一 v5.0 运行时 + 轻量 `reinstall --backup` 迁移**：不维护新旧目录双轨；存量 v4.x 项目通过 `reinstall --backup` 打包备份、原样冻结历史任务目录、将定制旧文档暂存 `Workflow/LegacyV4/` 并由 Secretary 一次性回填。

---

## 2. 四角色正交体系与读取边界

| 角色 | 技能 | 唤醒时机 | 写入权限 | 最小读取 / 禁读边界 |
| --- | --- | --- | --- | --- |
| **Secretary** | `secretary-router` | 按需（模糊拆解 / `stage --chat` / 知识库同步） | `TaskBrief`、验收后直改 `Knowledge/` | 读 `ProjectBoard` + `Knowledge/`；不写业务代码 |
| **Planner** | `planner-orchestrator`（+3 只读顾问按需） | L1/L2 规划与重规划 | 仅 `Plan-vNN.md` 草案 | 直读 `TaskBrief`、`Knowledge/` 与目标源码；不施工不审批 |
| **Worker** | `worker-engine`（施工期独载） | 批准后施工 / L0 直派 | 批准 `Write Boundaries` 内文件 + `ExecutionReport-Axx.md` | **禁读** `Workflow/*`、`DecisionLog`、`ProjectBoard`、历史 `Tasks/*` |
| **Watchdog** | `watchdog-inspector`（独立会话） | 仅 `AI_WATCHDOG` 模式 `verify` 之后 | `Acceptance.md` 增量语义审计节 | **禁读**历史 `Tasks/*` 与无关源码；只判不修 |

---

## 3. 唯一状态机与不可妥协底线

- **L1（默认 `MACHINE_GATE`）**：`new-task` → `Planner` → `CEO approve` → `Worker (A01–A03)` → `CLI verify` → `CEO accept`（→ 静态知识变更时按需 Secretary）。
- **L2 / R2+（默认 `AI_WATCHDOG`）**：在 `CLI verify` 与 `CEO accept` 之间增加独立 Watchdog 1–2 回合只读语义审计（蓝图保真度、测试诚信度、运行时/生命周期/并发/反序列化风险）。
- **L0 快速通道**：`new-task --l0` → `Worker` → `CLI verify --l0` → `CEO accept --l0`。
- **硬底线**：越权修改 = 0；无证据声称通过 = 0；Git 默认只读；`approve`/`accept` 归 CEO 专属；Protected Changes 必须升版重审；**四角色必须由 CEO 在独立顶层会话中按需开启，严禁任何角色私自派生子 Agent 扮演或接力其他角色（防止绕过 CEO 与 Planner/Watchdog 的直接交互与模型隔离）**。
