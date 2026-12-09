# Agent Workflow Kit v5.0 使用指南

v5.0 的全部项目装配、任务建单、交接校验、0-Token 机器验证、CEO 签批与升级维护均统一由 `scripts/workflow-cli.py` 完成。

## 1. 交互 REPL 与基础装配

从套件根目录运行：

```bash
python scripts/workflow-cli.py
```

无参数进入极简交互 REPL（支持 `/help`、`/project`、`Tab` 补全与 `/wizard` 引导），也可直接使用非交互子命令：

```bash
# 通用项目（无业务代码）
python scripts/workflow-cli.py create ../my-project --layers core,generic --name "My Project" --yes

# Python starter（含 tsk-NN 示例）
python scripts/workflow-cli.py create ../my-python --layers core,generic,python,python-starter --yes

# 现有 Python 项目
python scripts/workflow-cli.py attach ../existing-python --layers core,generic,python --yes

# 现有 Unity 项目（新建空 Unity 工程由 Unity Hub 完成）
python scripts/workflow-cli.py attach ../my-game --layers core,generic,unity2d --yes
```

> 装配默认不初始化 Git、不安装依赖、不联网；需显式传入 `--git-init`、`--install-python-deps`、`--git-lfs` 或 `--no-git-track-workflow`。

## 2. 装配后的四域目录

```text
AGENTS.md                                  # ≤100 行常驻宪法 + 技术栈编码规范托管块
AgentContext/
  ProjectBoard.md                          # [调度域] Attention Queue + Ticket Index（CLI 自动维护）
  Workflow/                                # [治理域] WorkflowProfile.toml / WorkflowLock.toml / RoleModelPolicy.md / Metrics.md
  Knowledge/                               # [知识域] Architecture / ModuleMap / BuildAndTest / Dependencies / DecisionLog / KnownIssues
  Tasks/                                   # [事务域] Templates/ 与 tsk-NN/
scripts/workflow-cli.py                    # 统一 CLI（含 scripts/workflow_kit/）
.agents/skills/                            # 7 个正交技能
```

- 首次装配后，请在 `AgentContext/Knowledge/BuildAndTest.md` 中登记真实可跑的构建/lint/测试命令，在 `AgentContext/Workflow/RoleModelPolicy.md` 中按需定制团队模型与成本策略。

## 3. 标准任务全流程（L1 / L2 / L0）

> **独立会话原则**：Secretary、Planner、Worker、Watchdog 均由 CEO 在**独立顶层会话**中开启（不通过子 Agent 自动接力）；每个角色完成本阶段产出后即停下交还控制权，确保 CEO 始终能直接与 Planner 讨论架构并把控批准/签收节点。

### 3.1 L1 标准闭环（默认 `MACHINE_GATE`，仅 Planner + Worker 2 次 AI 会话）

```bash
# 1. 新建任务（自动填充 Base Commit、Profile Identity 并登记 ProjectBoard.md）
python scripts/workflow-cli.py new-task . --title "新增核心校验规则"

# 2. 完善 AgentContext/Tasks/tsk-01/TaskBrief.md（≤ 40 行）后直接交 Planner 输出 Plan-v01.md（0+6 章）
python scripts/workflow-cli.py validate AgentContext/Tasks/tsk-01 --for planner

# 3. CEO 审批锁定（自动翻转 Plan Status、生成 ApprovalRecord.md、刷新 ProjectBoard.md）
python scripts/workflow-cli.py approve AgentContext/Tasks/tsk-01

# 4. Worker 按最小读取白名单施工并写 4 章 ExecutionReport-A01.md，随后执行 0-Token 机器门禁：
python scripts/workflow-cli.py verify AgentContext/Tasks/tsk-01

# 5. verify 全绿后，CEO 终审签收（自动归档 ProjectBoard.md 并向 Workflow/Metrics.md 追加统计行）
python scripts/workflow-cli.py accept AgentContext/Tasks/tsk-01 --decision ACCEPT --note "门禁全绿"
```

### 3.2 L2 / R2+ 闭环（默认 `AI_WATCHDOG`）

- Plan Metadata 声明 `Verification Mode: AI_WATCHDOG`（CEO 亦可通过 `approve --watchdog` / `--no-watchdog` 临时覆盖）。
- `verify` 跑完确定性命令与 Git Diff 边界审计后，会在 `Acceptance.md` 中写入 `Status: PENDING_WATCHDOG`。
- 唤醒独立 **Watchdog** 会话（免重跑常规测试，1–2 回合审查 `Core Code Blueprint` 保真度、测试诚信度与运行时/并发/反序列化隐患），将 `## Semantic Audit (L2 Watchdog)` 落定为 `PASS / PASS WITH WARNINGS / FAIL`，再由 CEO 运行 `accept`。

### 3.3 L0 快速通道（CEO 直派 Worker）

```bash
python scripts/workflow-cli.py new-task . --l0 --title "修复文案拼写"
# Worker 修改并写 ExecutionReport-A01.md 后：
python scripts/workflow-cli.py verify AgentContext/Tasks/tsk-01 --l0
python scripts/workflow-cli.py accept AgentContext/Tasks/tsk-01 --l0 --decision ACCEPT --note "小修通过"
```

### 3.4 验收后静态知识同步（按需 Secretary）

- 若任务仅做内部实现调整，未改动模块/架构/依赖/门禁命令/ADR，`accept` 后直接完结。
- 若改变了静态知识事实，唤醒 **Secretary** 直接编辑 `AgentContext/Knowledge/` 对应正交文档，CEO 通过 `git diff AgentContext/Knowledge/` 审阅即可（不再生成 `ContextUpdateProposal.md`）。

## 4. 按需网页端 Chat 导出（`stage --chat`）

日常 Agent 模式默认零拷贝直读仓库，无需运行 `stage`。仅在需要将上下文拖拽给网页端 Chat 大脑时运行：

```bash
# 导出基线（自动包含 L0-AGENTS.md、L0-SKILL-planner-orchestrator.md、Knowledge/* 与指定源码）
python scripts/workflow-cli.py stage AgentContext/Tasks/tsk-01 --chat --role planner --files src/app/domain/models.py

# 增量补料轮（append-only，不覆盖基线）
python scripts/workflow-cli.py stage AgentContext/Tasks/tsk-01 --append --reason "核对端口定义" --files src/app/application/ports.py
```

## 5. 状态检查、同步、重装与卸载

```bash
python scripts/workflow-cli.py status .
python scripts/workflow-cli.py doctor .
python scripts/workflow-cli.py sync . --from <kit-root> --check --diff
python scripts/workflow-cli.py sync . --from <kit-root> --apply
python scripts/workflow-cli.py reinstall . --from <kit-root> --backup
python scripts/workflow-cli.py backup .
python scripts/workflow-cli.py remove . --keep-context --backup
```

- `sync --apply` 遇用户改动过的托管内容会阻断并生成 `AgentContext/Workflow/WorkflowConflicts.md`。
- 从 v4.x 升级至 v5.0 请运行 `reinstall --backup` 并参阅 [MigrationV4ToV5.md](MigrationV4ToV5.md)。
