# Agent Workflow Kit — 待更新与改进清单（Pending Updates）

> 记录日期：2026-12-08  
> 来源实践：`Deep-Neural-Network` 项目（任务 `GD-2026-0001 / Plan-v02`）实战反馈。  
> 实施版本：**4.1.0**（详见 [MigrationV4.0ToV4.1.md](MigrationV4.0ToV4.1.md)）

---

## 1. 支持「Planner 产出核心基准代码」协作模式 — 状态: DONE (4.1.0)

- **背景与实践依据**：
  - 在 `GD-2026-0001 / Plan-v02` 中，采用高档位模型担任 Planner，在任务书第 5.4 节直接编写并锁定核心框架骨架、领域数据契约、抽象端口与关键算法内核代码（如手写反向传播与 SVD-PCA 数学内核）；随后交由轻量级模型担任的 Worker 原样落盘核心骨架，并专注完成外围适配器、CLI 接线、依赖装配、测试补齐与格式/类型修缮。
- **改进目标**：
  - 在 `planner-orchestrator`、`task-brief-writer` 与 `worker-engine` 技能规范中，正式沉淀这一可选模式（如 `Core Code Blueprint` 模式）：
    1. 明确 Planner 可在 Plan 正文中给出「锁定核心基准代码」，但仍严格遵守不直接写仓库业务文件的边界。
    2. 明确 Worker 对核心基准代码的保真纪律（仅允许修缮类型注解、格式、导入与外围适配，禁止擅自篡改核心契约与算法方程）。
    3. 配套 Watchdog 检查项，核验核心逻辑未被擅自偏移。

---

## 2. `workflow-cli` 新增命令行审批与终审验收子命令（`approve` / `accept`） — 状态: DONE (4.1.0)

- **当前痛点**：
  - 目前 CEO 在 **计划审批（`ApprovalRecord.md`）** 和 **Watchdog 验收后的最终签收（`Acceptance.md` 中的 `用户决定` 与人工 AC 勾选）** 两个节点，都必须手工编辑 Markdown 文件。
  - 手动维护极易因拼写手误、字段漏填、枚举值格式不规范或与 Plan 边界列表不一致，导致 `validate --for worker` 或 `validate --for archive` 失败。
- **改进目标**：
  - 在 `workflow-cli` 中新增两个命令行操作子命令：
    1. **`approve`**（例如：`workflow-cli approve <task_dir> [--plan vNN] [--conditions "..."] [--approver "..."]`）：
       - 自动读取最新 `Plan-vNN.md`，精确提取 `Task ID`、`Plan Version`、`Workflow Version`、`Branch / Base Commit`、`Write Boundaries`、`Forbidden` 与 `Computer-Use Authorization`。
       - 自动将 `Plan-vNN.md` 的 `Status` 更新为 `APPROVED`，并按规范生成支持自定义审批意见的 `ApprovalRecord.md`，随后自动运行 `validate --for worker`。
    2. **`accept`**（例如：`workflow-cli accept <task_dir> --decision ACCEPT|ACCEPT_WITH_FOLLOW_UP|REJECT [--note "..."]`）：
       - 自动在 `Acceptance.md` 中写入唯一合法的 `用户决定`、补齐 `Workflow Version`、将 `CEO_MANUAL_ACCEPTANCE` 类 AC 标记为对应终审结果并附带时间戳与备注，随后自动运行 `validate --for archive` 确认归档就绪。

---

## 3. 修复 CLI 自动补全 Bug：`/validate` 等命令补全时替换整行导致命令前缀消失 — 状态: DONE (4.1.0)

- **当前 Bug 现象**：
  - 在交互式 CLI 中输入 `/validate`（或其他带 `/` 的命令）后触发自动补全，补全器会把**整行输入**直接替换成补全候选词，导致前面的 `/validate` 命令本身被抹掉，完全不符合预期。
- **预期行为**：
  - 自动补全应按 **token / 光标当前词段** 进行局部替换，仅补全当前正在输入的命令名或参数路径，严禁吞掉已输入的前置命令与参数。
- **排查方向**：
  - 检查 CLI 补全回调中 `start_position` / 替换范围计算逻辑（尤其是斜杠命令与后续参数路径补全分支），并补充对应的交互补全回归测试。

---

## 4. 简化任务目录与 Task ID 命名规范（改为 `tsk-01` 格式，去除年份与 `GD` 前缀） — 状态: DONE (4.1.0)

- **当前痛点**：
  - 当前任务目录与 Task ID 强校验为 `GD-YYYY-NNNN`（如 `GD-2026-0001`），其中 `GD` 带有历史游戏开发语义且不易跨项目理解，年份与长编号放在目录名里视觉冗余、不便于用户快速扫视区分不同任务。
- **改进目标**：
  - 将任务目录与 Task ID 命名规范改为更简洁通用的 **`tsk-01`、`tsk-02`**（两位数起递增，必要时可扩展位数）格式；创建/更新时间戳统一保留在任务文档元数据（`TaskBrief.md`、`Plan-vNN.md`、`ApprovalRecord.md` 等）中，不再塞进目录名。
  - 同步调整 `stage_context.py`、`validate_handover.py` 的目录正则校验、所有模板（`Templates/`）、技能说明（`.agents/skills/`）及文档示例，并视需要保留对历史 `GD-YYYY-NNNN` 目录的向后兼容开关。

---

## 5. 新增 `new-task` 子命令（扩展） — 状态: DONE (4.1.0)

- 在实现第 4 项的同时，新增 `python scripts/workflow-cli.py new-task [project] [--title "..."] [--l0] [--json]`，自动扫描现有 `tsk-*` 目录分配下一个 `tsk-NN`，创建目录并预填 `TaskBrief.md`（含 `Project Profile`、`Profile Hash` 与 `Created At`）。
