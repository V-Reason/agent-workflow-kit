# Migration Guide: 4.0.0 -> 4.1.0

本指南面向已经装配 Agent Workflow Kit `4.0.0` 的项目，说明升级到 `4.1.0` 的步骤、注意事项与新命令速查。

## 1. 版本与兼容性定位

- **套件与内置 Layer 版本**：`4.0.0` → `4.1.0`。
- **任务凭证契约版本**：`Workflow Version` **保持 `v4.0`**，因此所有 4.1.0 改进均为增量向后兼容。
- **历史 `GD-YYYY-NNNN` 任务目录**：`stage` 与 `validate` 继续兼容读取，但会输出 `WARN` 提示新任务请使用 `tsk-NN`。旧任务目录无需重命名。

## 2. 升级步骤

从新版套件根目录运行：

```bash
# 1. 先检查差异
python scripts/workflow-cli.py sync <project> --check --diff

# 2. 应用更新（KIT_OWNED 脚本/技能/模板与 MANAGED_BLOCK 自动安全同步）
python scripts/workflow-cli.py sync <project> --apply

# 3. 可选：若本地 AgentReadme.md 未修改，可同步更新示例命令
python scripts/workflow-cli.py sync <project> --apply --update-seeded

# 4. 验证项目完整性
python scripts/workflow-cli.py doctor <project>
```

> [!WARNING]
> **进行中任务需注意 Profile Hash 变更：**
> 执行 `sync --apply` 后，项目 `AgentContext/WorkflowLock.toml` 中的 `layer_versions` 会更新为 `4.1.0`（例如 `core@4.1.0 + generic@4.1.0`），`profile_hash` 也会随之变化。
> 正在进行、尚未归档的活跃任务中，`TaskBrief.md`、`Plan-vNN.md`、`00-ContextManifest.md` 里记录的旧 `4.0.0` Profile Identity 与新 lock 不一致会导致 `validate` 失败。
> 建议：**优先在活跃任务归档后再 `sync --apply`**；若必须在任务中途升级，请按新 `WorkflowLock.toml` 更新该任务 `TaskBrief.md` / `Plan-vNN.md` 中的 `Project Profile` 与 `Profile Hash`，并重新运行 `stage`（若尚未建补料轮）刷新 Manifest。

## 3. 新增命令与工作流特性速查

### 3.1 `new-task`（自动创建 `tsk-NN` 任务）

```bash
python scripts/workflow-cli.py new-task . --title "实现核心模块"
python scripts/workflow-cli.py new-task . --l0 --title "修复小拼写"
```

自动分配下一个 `tsk-NN`（忽略 `GD-*` 与 `Templates`），创建目录并从当前项目的 `Templates/TaskBrief.md` 预填 `Project Profile`、`Profile Hash` 和 `Created At`。

### 3.2 `approve`（CEO 审批最新 Plan）

```bash
python scripts/workflow-cli.py approve AgentContext/Tasks/tsk-01
python scripts/workflow-cli.py approve AgentContext/Tasks/tsk-01 --conditions "仅限单线程测试" --yes
```

先运行 `validate --for planner` 预检，再展示写入边界摘要请求确认，随后将最新 `Plan-vNN.md` 设为 `APPROVED` 并生成 `ApprovalRecord.md`，最后自动运行 `validate --for worker`（任一校验 FAIL 时自动原子回滚）。

### 3.3 `accept`（CEO 终审签收 Acceptance）

```bash
python scripts/workflow-cli.py accept AgentContext/Tasks/tsk-01 --decision ACCEPT --note "全部通过"
python scripts/workflow-cli.py accept AgentContext/Tasks/tsk-01 --decision ACCEPT_WITH_FOLLOW_UP --ac AC-02=FAIL --note "UI微调转后续"
```

写入唯一 `用户决定`（自动将 `ACCEPT_WITH_FOLLOW_UP` 规范为 `ACCEPT WITH FOLLOW-UP`），按决定自动标记 `CEO_MANUAL_ACCEPTANCE` 行（`ACCEPT` / `ACCEPT WITH FOLLOW-UP` → `PASS`；`REJECT` → `FAIL`），追加 `## CEO Final Sign-off` 记录，并自动运行 `validate --for archive`（失败则原子回滚）。

> 非交互终端调用 `approve` 或 `accept` 必须显式传入 `--yes`。Worker、Watchdog、Secretary 与 Planner 严禁调用这两个 CEO 专属命令。

### 3.4 `Core Code Blueprint` 可选模式

Planner 可在 `Plan-vNN.md` 的 Metadata 声明 `Core Code Blueprint: LOCKED`，并在第 5.4 节写出 `BP-01..BP-NN` 单元表与锁定代码块。启用后，`validate` 会按阶段自动检查：
- `4l`（planner+）：单元表、代码块及边界合法性；
- `5g`（worker+）：`ApprovalRecord.md` 同步锁定单元；
- `6h`（watchdog+）：`ExecutionReport-Axx.md` 包含 `## Blueprint Fidelity`（`VERBATIM` / `COSMETIC`）；
- `7c`（archive）：`Acceptance.md` 包含 `## Blueprint Fidelity Review` 且无 `VIOLATION`。

### 3.5 REPL 补全修复

在交互模式中输入 `/validate `、`/stage `、`/approve `、`/accept ` 按 `Tab` 补全时，不再替换整行吞掉命令前缀；同时支持 `/new-task`、`/approve`、`/accept` 参数及 `--decision` 枚举值补全。
