# Agent Workflow Kit — v5.0 重构需求分析与正交架构蓝图（Pending Updates）

> 更新日期：2026-12-08  
> 需求来源：`Deep-Neural-Network` 项目 Phase 1 三棒实战（`GD-2026-0001` / `0002` / `0003`）深度复盘与 CEO `/grill-me` 架构访谈拍板。  
> 目标版本：**v5.0.0**（`Workflow Version: v5.0`，大版本架构重构）  
> 核心目标：**在保持高工程质量（零越权、零无证据自证、高首过率）的前提下，大幅削减 Token 消耗与流程心智负担，建立“顶层四域分层 + 域内文档严格正交”的新一代工作流底座。**

---

## 一、实战诊断：为什么 v4.x 质量极高但体感繁重、费 Token？

基于 `Deep-Neural-Network` 的真实产物与度量数据（3 个 L2 任务全部 `A01` 一次通过、0 越权，CEO 单任务干预降至 ~5 分钟），识别出三大结构性症结：

1. **文档拓扑扁平且职责交叠（理解压力与重复回写之源）**
   - 14+ 个文件平铺在 `AgentContext/` 单层目录内，工作流元数据（`WorkflowLock`、`Metrics`、`RoleModelPolicy`）、工程静态知识（`Architecture`、`ModuleMap` 等）、全局调度（`ProjectBoard`）与单任务事务（`Tasks/`）混杂。
   - 文档之间未按唯一事实源正交切割：例如 `ProjectOverview` 混入任务验收进度（与 `ProjectBoard` 串味），`CodingStandards` 复读工作流纪律（与根 `AGENTS.md` 串味）；单任务内同一条验收标准和命令输出在 `TaskBrief → Plan(AC表 + TestPlan表) → ExecutionReport(4个章节) → Acceptance → ContextUpdateProposal` 中被反复抄写 5–6 遍。
   - **设计纠偏原则**：不能按“某次任务未修改某文档”就简单粗暴合并，否则会导致文档能力种类**“降维退化”**（如 `Metrics`、`KnownIssues`、`DecisionLog` 各自承载不可替代的独立维度）。正确解法是**先划分顶层簇（域），再严格正交化域内各文档职责**。

2. **四大隐性 Token 炸弹**
   - **炸弹 A（`Core Code Blueprint` 泛化失控）**：常规后端路由/前端视图也在 `Plan` 中写满近乎全量的业务实现代码（单份 `Plan` 高达 81–101 KB，基准代码占 84%），导致同一份代码被旗舰 Planner 高价输出一遍、Worker 读入并重写一遍、Watchdog 双倍读入比对一遍。
   - **炸弹 B（全 Agent 模式下的强制 `FeedDrop/` 物理拷贝）**：本地 Agent IDE 本可按需直读源文件，强制 `stage` 生成 `FeedDrop/` 副本导致原文件与暂存副本极易被双重读取。
   - **炸弹 C（常驻提示词双倍付费）**：近 400 行的根 `AGENTS.md`（含厂商价格表与 CLI 长手册）每轮自动注入，而 8 个 `SKILL.md` 为照顾“网页单贴自足”又把全局红线复读一遍，且 `planner-orchestrator` 与 `task-brief-writer` 存在近半重叠。
   - **炸弹 D（无角色读取边界与重型 Watchdog 复跑）**：Worker/Watchdog 缺乏禁读区，顺手扫描无关历史文档；Watchdog 使用与 Worker 同级模型在独立会话中把相同测试命令全量重跑并复述 10KB 报告，边际收益极低。

3. **高频会话切换与机械过路站**
   - 哪怕单点明确需求，每单也强制经历 `Secretary 接单 → stage → Planner → approve → Worker → Watchdog → accept → Secretary 写回写提案 → Secretary 刷看板与 Metrics` 共 5–6 次 AI 会话切换，其中看板状态流转与客观指标记账完全属于可由 CLI 自动化的确定性机械劳动。

---

## 二、v5.0 十大拍板架构决策（Design Decisions）

### 决策 1：顶层「四域物理分层」架构
打破 `AgentContext/` 单层平铺结构，按职责划分为 1 个置顶调度台 + 3 个物理子目录域：

```text
AGENTS.md                          # 根目录常驻宪法（≤100 行：核心安全红线 + 四域导航 + 项目编码规范）
AgentContext/
  ProjectBoard.md                  # 【1. 全局调度域】置顶唯一动态运营指针（Attention Queue + Ticket Index）
  Workflow/                        # 【2. 工作流治理与度量域】管工作流自身装配、选模与健康度（业务施工默认不读）
    WorkflowProfile.toml           #   声明式层与项目参数
    WorkflowLock.toml              #   机器哈希锁与文件所有权基线
    RoleModelPolicy.md             #   项目角色模型绑定、思考档位与成本策略（SEEDED）
    Metrics.md                     #   工作流运行状况与迭代参考指标（SEEDED，CLI 自动追加客观项）
    WorkflowConflicts.md           #   按需生成的同步冲突阻断报告
  Knowledge/                       # 【3. 工程静态知识域】只存系统“当前是什么样”的静态事实，严禁写入任务进度
    Architecture.md
    ModuleMap.md
    BuildAndTest.md
    Dependencies.md
    DecisionLog.md
    KnownIssues.md
  Tasks/                           # 【4. 单任务事务域】单次变更的增量生命周期凭证
    Templates/
    tsk-NN/
```

---

### 决策 2：`Knowledge/`（工程静态知识域）6 文档严格正交矩阵
保留全部关键知识能力维度，消除跨文件重复与薄片文件（**全域铁律：严禁记录任务/阶段开发进度状态**）：

| 文档 | 正交维度 | 唯一职责边界（允许写什么 / 禁止写什么） |
| --- | --- | --- |
| `Architecture.md` | **拓扑与边界维度** | 系统静态定位与长期 Non-goals（吸收原 `ProjectOverview.md` 静态职责）+ 技术分层不变量、唯一组合根、核心生命周期与数据流。禁写逐文件清单与任务进度。 |
| `ModuleMap.md` | **代码空间维度** | 纯 `路径 → 模块 → 一句话职责 → 公共入口` 路由字典，供按需精准定位源码。禁写长篇架构叙述。 |
| `BuildAndTest.md` | **可执行门禁维度** | 构建、静态检查（lint/type）、测试、本地运行的可执行命令真值表（供 Worker 与 `workflow-cli.py verify` 直接调用）。 |
| `Dependencies.md` | **供应链维度** | 已批准外部依赖、版本约束与引入用途白名单，直接绑定 `Protected Changes` 门禁审计。 |
| `DecisionLog.md` | **演进历史维度** | ADR 关键架构取舍、理由与被淘汰备选方案（回答“为什么选 A 不选 B”，防止后续 AI 翻案重踩旧坑）。 |
| `KnownIssues.md` | **现存缺陷维度** | 系统当前**尚未修复**的已知缺陷、上游兼容性坑与临时规避方案（Workaround）；问题修复后即移除，空表属完全合法状态。 |

- **收口与淘汰**：
  - 淘汰纯重复的 `AgentReadme.md`（操作帮助归 CLI `/help` 与 `docs/Usage.md`）。
  - 淘汰独立的 `CodingStandards.md`：项目技术栈/语言特有的编码禁忌（通过 layer `managed_block` + 用户补充）统一收口至根目录常驻的 `AGENTS.md`，避免双处维护与双倍 Token。

---

### 决策 3：`Tasks/tsk-NN/` 一角色一凭证正交链与 `AC-ID` 引用去重
保留“一角色写一文件”的无冲突恢复能力，但**严禁下游复抄上游原文**，并砍掉无价值中间层：

1. **`TaskBrief.md`（意图层 — CEO / Secretary）**：
   - 压缩至 4 个核心块（目标与背景、现状/问题、Non-goals、外部硬约束），严格限制在 **≤ 40 行** 的意图卡片，禁写成“小 Plan”。
2. **`Plan-vNN.md`（契约层 — Planner）+ `ApprovalRecord.md`（机器锁 — CLI 自动维护）**：
   - `Plan-vNN.md` 从 `0+14 章` 精简为 **`0+6 章`**：
     - `0. Metadata`（含 `Base Commit`、`Profile Hash`、`Verification Mode`、`Core Code Blueprint`）
     - `1. Objective & Non-goals`
     - `2. Proposed Design`（架构改动、接口契约与受限 `Core Code Blueprint`）
     - `3. File Scope`（`Write Boundaries` / `Forbidden` / `Protected Changes`）
     - `4. Execution Steps`
     - `5. Acceptance & Gate Matrix`（**将原第 9 章 AC 表与第 10 章 Test Plan 合并为唯一真值表**：`AC-ID | Class | Executor | Gate Command / Criterion | Expected`）
     - `6. Risks & Rollback`
   - 删除每次抄写 `AGENTS.md` 的 `Engineering Rules`、空壳 `Open Questions` 与手工 `Approval` 章。
   - `ApprovalRecord.md` 完全由 `workflow-cli.py approve` 自动生成与校验，人无需手工编辑。
3. **`ExecutionReport-Axx.md`（施工证据层 — Worker）**：
   - 从 11 章精简至 **4 章**（① Preflight 与实际变更摘要；② 按 `AC-ID` 引用的单次命令/退出码/关键指标实测表；③ 偏离与遗留问题；④ 回滚说明）。
   - **硬纪律**：只引用 `AC-01..NN` 编号，禁抄题干；同一条命令与测试结果只允许出现一次。
   - 修复校验器路径匹配：`Planned Writes` 原生支持目录/glob 模式并与 `ApprovalRecord` 对齐，根除花括号简写引发的大面积假阳性未计划改动告警。
4. **`Acceptance.md`（门禁与签收层 — CLI `verify` / L2 Watchdog + CEO `accept`）**：
   - **L0 / L1**：由 `workflow-cli.py verify` 零 Token 自动生成机器验收单，CEO 直接 `accept`。
   - **L2 / R2+**：在 `verify` 生成的机器底稿之上，独立 Watchdog 仅追加**增量语义审计节**（按 `AC-ID` / `BP-ID` 引用，禁复述长日志）。
5. **彻底废除 `ContextUpdateProposal.md`**：
   - 验收后若本次变更涉及静态知识更新，由 Secretary 直接修改 `AgentContext/Knowledge/` 对应文档，CEO 直接通过 `git diff AgentContext/Knowledge/` 审阅（无架构/模块/依赖变更则零写入）。

---

### 决策 4：Agent-First 默认零拷贝上下文 + 按需 `stage --chat` 导出
- **日常主流程取消 `STAGING` 强制物理拷贝**：
  - 不再默认创建 `FeedDrop/`、`NeedFiles/` 与 `00-ContextManifest.md`；`Base Commit` 与 `Profile Hash` 在 `new-task` / `Plan` 中直接锁定并由 `validate` 核验。
  - 本地 Agent 按角色读取白名单直读仓库原路径，彻底消除“原文件 + `FeedDrop` 副本”双重读取。
- **保留 `workflow-cli.py stage <task_dir> --chat [--files ...]` 作为可选导出器**：
  - 仅在用户偶发需要将上下文拖拽进网页端 Chat 大脑时按需调用；导出时自动将根 `AGENTS.md`、目标角色 `SKILL.md`、`Knowledge/` 核心文档与指定源码扁平化打包至 `FeedDrop/`（支持 `--append` 轮次补料）。

---

### 决策 5：双层验证门禁（`workflow-cli.py verify` + L2 只读语义 Watchdog）
- **新增 `workflow-cli.py verify <task_dir>`（0 Token 零信任机器门禁）**：
  - 自动解析 `Plan-vNN.md` 第 5 章中的单行自动化门禁命令（`WORKER_AUTOMATABLE`），在子进程实跑并核验退出码 `0`（GUI / 人工项或显式标记的多进程复杂项置为 `MANUAL` 待检）；
  - 自动执行从批准 `Base Commit` 到工作区的 `git diff` 写入边界与 `Forbidden` 零越权审计；
  - 自动产出或刷新结构化 `Acceptance.md` 机器事实底稿。
- **分级唤醒策略（支持 `approve --watchdog / --no-watchdog` 按需覆盖）**：
  - **L0 / L1（默认 `Verification Mode: MACHINE_GATE`）**：免除独立 AI Watchdog 会话，`verify` 全绿后直接由 CEO 运行 `accept` 终审签收。
  - **L2 / R2+（默认 `Verification Mode: AI_WATCHDOG`）**：先运行 `verify` 完成确定性测试与边界审计；随后唤醒独立 Watchdog 会话，**免重跑常规测试套件**，仅用 1–2 回合专注执行**只读语义审查**：
    1. `Core Code Blueprint` 核心契约/数学公式落盘保真度；
    2. 测试代码诚信度（有无删减/弱化既有断言、吞异常、永真 Mock 自证）；
    3. 静态工具难捕获的生命周期、资源句柄释放、并发与反序列化安全隐患。

---

### 决策 6：CLI 接管机械台账 + Secretary 改为“按需唤醒”
- **机械台账 0-Token 自动化**：
  - `new-task / approve / verify / accept` 自动创建并更新 `AgentContext/ProjectBoard.md` 中对应任务的生命周期状态与 `Attention Queue` 阻断项；
  - `accept` 终审通过时，CLI 自动根据任务凭证向 `AgentContext/Workflow/Metrics.md` 追加本单客观统计（日期、Task ID、级别、Plan 最终版本号推算一次批准、ExecutionReport 轮数推算首过、越权次数、最终决定）。
- **Secretary 角色定位升级（保留正交能力，取消强制过路卡口）**：
  - **接单期按需**：模糊想法澄清、跨阶段多任务路线拆解时唤醒 Secretary；单点需求明确时，CEO 运行 `new-task --title "..."` 后可直接对话 **Planner**。
  - **归档期按需**：仅内部实现调整、未改变 `Knowledge/` 事实的任务在 `accept` 后直接归档完结；仅当新增/变更模块、依赖、门禁命令、架构流向或 ADR 时，才唤醒 Secretary 同步 `AgentContext/Knowledge/`。
  - *预期收益*：常规明确 L1 任务的 AI 会话数从 5–6 次降至 **`Planner` + `Worker` 仅 2 次**。

---

### 决策 7：`Core Code Blueprint` 严格分级限流（拆除大体积 Plan 炸弹）
在 `Plan-vNN.md` 第 2 章设计中严格区分两种深度：
1. **默认模式 `Core Code Blueprint: CONTRACT_ONLY`（或 `NONE`）**：
   - Planner 只准编写**模块职责、函数/接口类型签名、DTO 字段契约、API 路由表与关键不变量**；
   - **严禁**在 Plan 中编写完整业务函数实现、CRUD 仓储胶水代码、CLI 参数解析样板或完整前端 UI 组件/样式代码。
2. **受限内核模式 `Core Code Blueprint: LOCKED`**：
   - **仅限**高危数学/物理推导内核（如手写反向传播、图形着色/几何算法）、复杂并发/状态机转换核或高安全原语允许给出锁定代码块；
   - 设定蓝图代码总行数软上限（如 **≤ 200 行**，`validate --for planner` 超限时给出显式 `WARN` 提示拆分或降为接口契约），彻底杜绝 80–100KB 全文件代码搬运。

---

### 决策 8：7 技能正交化、与根 `AGENTS.md` 去重及「角色最小读取白名单」
1. **8 技能收束为 7 个正交技能（4 核心角色 + 3 规划期只读顾问）**：
   - 将原 `task-brief-writer` 正式收并入 `planner-orchestrator`（任务书章节骨架直接以 `AgentContext/Tasks/Templates/Plan-v01.md` 为唯一格式源），消除规划期双技能重叠加载；
   - 保留 `secretary-router`、`planner-orchestrator`、`worker-engine`、`watchdog-inspector` 四大角色技能，以及 `software-architect`、`unity2d-architect`、`game-systems-designer` 三个仅在规划期按需叠加的只读顾问技能。
2. **剥离 `SKILL.md` 中与根 `AGENTS.md` 重复的全局条款**：
   - 放弃“单文件脱离 `AGENTS.md` 亦能独立复读全部宪法”的旧假设（网页模式改由 `stage --chat` 自动打包 `AGENTS.md`）；每个 `SKILL.md` 只写本角色的**增量 SOP、输入输出密度预算与硬禁区**，大幅压缩常驻指令体积。
3. **硬编码「角色最小读取白名单」与禁读区（防乱翻仓库烧 Token）**：
   - **Worker 必读**：根 `AGENTS.md`、本单 `Plan-vNN.md` + `ApprovalRecord.md`、`Knowledge/BuildAndTest.md`（及非空的 `KnownIssues.md`）、写入边界相关源码与测试；**禁读** `Workflow/Metrics.md`、`Workflow/RoleModelPolicy.md`、`Knowledge/DecisionLog.md`、`ProjectBoard.md` 及其他历史 `Tasks/` 目录。
   - **L2 Watchdog 必读**：根 `AGENTS.md`、本单 `Plan-vNN.md` + `ApprovalRecord.md` + `ExecutionReport` + `Acceptance.md`（`verify` 底稿）及批准基线以来的 `git diff`；**禁读**历史已归档 `Tasks/` 与无关模块源码。
   - **Planner / Secretary**：按需读取 `ProjectBoard.md` 与 `Knowledge/` 六大静态文档；仅在评估工作流迭代或模型路由时读取 `Workflow/`。

---

### 决策 9：模型路由迁入 `Workflow/RoleModelPolicy.md` + 根 `AGENTS.md` 百行脱敏
- **模型策略与算力账本独立化**：
  - 将具体厂商模型名称、角色绑定、思考档位（Effort）及价格/错峰参考从根 `AGENTS.md` 剥离，正式标准化为 `AgentContext/Workflow/RoleModelPolicy.md`（`SEEDED` 文件，允许各项目按自身订阅环境定制而不触发托管块冲突）。
- **根目录 `AGENTS.md` 极简常驻化（目标 ≤ 100 行）**：
  - 彻底去厂商化，剔除完整 CLI 参数百科（留核心命令速查，详情交 CLI `--help` 与 `docs/Usage.md`）；
  - 仅保留：**不可覆盖安全最高法则**、**四域目录坐标与四角色权责表**、**简明状态机**、以及各技术栈 layer 注入的**项目级硬编码规范托管块**。

---

### 决策 10：单一 v5.0 运行时布局 + 轻量 `reinstall --backup` 迁移策略
- **运行时拒绝新旧目录双轨并存**：
  - v5.0 CLI 与 7 个 SKILL 仅面向唯一的 **v5.0 四域物理目录** 与 `Workflow Version: v5.0` 协议工作，保持代码库极简、路径零歧义。
- **轻量、高可靠的存量项目迁移方案**：
  - **不编写**脆弱复杂的自动 Markdown 文本拆分/合并迁移器；
  - 升级存量 v4.x 项目（如进入 Phase 2 前的 `Deep-Neural-Network`）时，使用增强后的 `workflow-cli.py reinstall <project> --backup`：
    1. 自动将旧版 `AgentContext/` 完整打包备份（或归入只读暂存区），**原样保留历史已归档任务目录（`GD-*` / 旧 `tsk-*`）作为只读冻结档案**；
    2. 生成干净的 v5.0 四域目录骨架（`ProjectBoard.md` + `Workflow/` + `Knowledge/` + `Tasks/Templates/`）、更新 7 个技能（自动清理废弃的 `task-brief-writer`）并刷新 `WorkflowLock.toml`；
    3. 配套清晰的 `docs/MigrationV4ToV5.md` 指南，由 Secretary 按新正交边界一次性将旧静态上下文整理回填至 `AgentContext/Knowledge/`。

---

## 三、建议分批实施路线（v5.0 Refactoring Roadmap）

为确保重构过程本身可验证、可回滚，建议拆分为 4 个顺序迭代包推进：

1. **WP-1：四域目录装配底座与 Profile/Lock 升级**
   - 升级 `profiles/*`（路径迁至 `Workflow/`、`Knowledge/`、`Tasks/`；淘汰 `AgentReadme.md` 与 `CodingStandards.md`，技术规范托管块并入 `AGENTS.md`；新增 `Workflow/RoleModelPolicy.md` seed；清理 Python starter 模板示例中的旧 `GD-YYYY-NNNN` 残留）；
   - 升级 `lockfile.py`、`assembly.py`、`status.py`、`lifecycle.py`（`reinstall --backup` 适配 v4→v5 四域重建与废弃第 8 技能清理）及 Unity `WorkflowAuditWindow.cs`（8 技能检查改为 7 技能与新锁路径）。
2. **WP-2：v5.0 精简任务契约、自动台账与 `verify` 机器门禁**
   - 重写 `Tasks/Templates/`（40 行 `TaskBrief`、`0+6` 章 `Plan-v01`、4 章 `ExecutionReport`、增量 `Acceptance`；移除 `ContextUpdateProposal.md` 与强制 `00-ContextManifest.md`）；
   - 改造 `stage_context.py` 为按需 `--chat` 导出器（自动附带 `AGENTS.md` 与角色 `SKILL.md`）；
   - 升级 `validate_handover.py`（v5.0 协议、移除强制 `FeedDrop` 依赖、蓝图 ≤200 行软上限告警、目录/glob `Planned Writes` 匹配）；
   - 新增 `verify` 子命令并升级 `new-task / approve / accept` 自动维护 `ProjectBoard.md` 与 `Workflow/Metrics.md`。
3. **WP-3：百行根 `AGENTS.md`、7 正交 SKILL 重写与文档体系刷新**
   - 重写套件根 `AGENTS.md` 与 `profiles/core/blocks/AGENTS.md`（去厂商化、≤100 行）；
   - 合并 `task-brief-writer` 入 `planner-orchestrator`，重写全部 7 个 `SKILL.md`（去全局重复、加角色最小读取白名单与极简输出预算）；
   - 更新 `README.md`、`docs/DesignCharter.md`、`docs/Usage.md`、`docs/ProjectProfiles.md` 并新增 `docs/MigrationV4ToV5.md`。
4. **WP-4：全量测试套件重构与端到端预演**
   - 更新 `tests/` 下全部结构、装配、门禁、签批、`verify` 与 REPL 补全测试，模拟一次完整 L1（2 会话无 Watchdog）与 L2（`verify` + 只读语义 Watchdog）闭环以及 v4.1 项目 `reinstall --backup` 升级演练。

---

## 附录：历史已完成改进归档（v4.1.0 — DONE）

- [x] **1. 支持 `Core Code Blueprint` 可选模式**（`4.1.0` 已上线；v5.0 将进一步按决策 7 实施 `CONTRACT_ONLY` 默认与 `LOCKED` ≤200 行限流）
- [x] **2. 新增 CEO 命令行签批子命令 `approve` / `accept`**（`4.1.0` 已上线；v5.0 将进一步接入 `ProjectBoard` 与 `Workflow/Metrics` 自动记账）
- [x] **3. 修复 REPL `/validate` 等斜杠命令自动补全吞前缀 Bug**（`4.1.0` 已修复）
- [x] **4. 简化任务目录与 Task ID 为 `tsk-NN` 格式**（`4.1.0` 已上线并保留 `GD-YYYY-NNNN` 历史兼容）
- [x] **5. 新增 `new-task` 自动建单子命令**（`4.1.0` 已上线；v5.0 将接入 `ProjectBoard` 自动登记与新四域路径）
