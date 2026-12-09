# Agent Workflow Kit v5.0

面向小型研发团队的本地 AI 协作工作流底座：CEO 掌管需求、批准（`approve`）与终审签收（`accept`）；Secretary、Planner、Worker、Watchdog 四角色权责正交。

**v5.0 核心升级**：建立 **「顶层四域物理分层 + 域内文档严格正交」** 架构，默认 **Agent-First 零拷贝直读**，新增 **0-Token 机器门禁 `verify`** 与 **CLI 自动台账/指标记账**，将常规明确 L1 任务的 AI 会话从 5–6 次压缩至 **`Planner` + `Worker` 仅 2 次**。

## 一键开始

在套件目录运行：

```bash
python scripts/workflow-cli.py
```

无参数进入极简交互 REPL（支持 `/help`、`/project`、`Tab` 补全、底栏实时参数含义、`<命令> ?` 参数卡及 `/wizard` 引导），也可直接使用统一两级 `<域> <动作>` 子命令。所有装配文件均进入目标项目，不修改用户全局技能目录。

非交互示例：

```bash
# 新通用项目，不生成业务代码
python scripts/workflow-cli.py project create ../my-project \
  --layers core,generic --name "My Project" -y

# 新 Python starter
python scripts/workflow-cli.py project create ../my-python \
  --layers core,generic,python,python-starter -y

# 现有 Python 项目
python scripts/workflow-cli.py project attach ../existing-python \
  --layers core,generic,python -y

# 现有 Python + 前端全栈项目（可叠加 node-web）
python scripts/workflow-cli.py project attach ../existing-fullstack \
  --layers core,generic,python,node-web -y

# 现有 Unity 项目（新建 Unity 空工程仍由 Unity Hub 完成）
python scripts/workflow-cli.py project attach ../my-game \
  --layers core,generic,unity2d -y
```

## v5.0 四域物理目录

装配后目标项目具备清晰、无重叠的四域结构：

```text
AGENTS.md                          # ≤100 行去厂商化常驻宪法 + 技术栈编码规范托管块
AgentContext/
  ProjectBoard.md                  # 【1. 全局调度域】唯一动态台账（CLI 自动维护）
  Workflow/                        # 【2. 治理与度量域】WorkflowProfile/Lock · RoleModelPolicy · Metrics
  Knowledge/                       # 【3. 静态知识域】Architecture · ModuleMap · BuildAndTest · Dependencies · DecisionLog · KnownIssues
  Tasks/                           # 【4. 单任务事务域】Templates/ · tsk-NN/
scripts/workflow-cli.py            # 统一 CLI（含 scripts/workflow_kit/）
.agents/skills/                    # 按层分发正交技能（通用 5 技能；unity2d 叠加 2 技能）
```

## 标准任务工作流（Agent-First 零拷贝）

```bash
# 1. 新建任务（自动预填 Base Commit 并登记 ProjectBoard.md；-l L0|L1|L2|L3）
python scripts/workflow-cli.py task new -t "实现核心模块"
# 或创建 L2 复杂任务（默认 R2 / AI_WATCHDOG）：
python scripts/workflow-cli.py task new -l L2 -t "核心引擎重构"
# 列出当前任务或删除误建任务并清理台账：
python scripts/workflow-cli.py task list
python scripts/workflow-cli.py task rm tsk-01 -y

# 2. Planner 直读仓库产出 0+6 章 Plan-v01.md（默认 CONTRACT_ONLY），自检：
python scripts/workflow-cli.py task validate tsk-01 --role planner

# 3. CEO 审批锁定（可选 --watchdog / --no-watchdog 覆盖验证模式）
python scripts/workflow-cli.py task approve tsk-01

# 4. Worker 严守最小读取白名单施工并产出 4 章 ExecutionReport-A01.md，随后运行 0-Token 机器门禁：
python scripts/workflow-cli.py task verify tsk-01

# 5. L1（MACHINE_GATE）verify 全绿后由 CEO 直接终审签收（自动刷 ProjectBoard 与 Workflow/Metrics.md）：
#    L2（AI_WATCHDOG）先唤醒独立 Watchdog 完成 1-2 回合只读语义审计，再执行 accept：
python scripts/workflow-cli.py task accept tsk-01 -d ACCEPT --note "验收通过"
```

> 偶发需要拖拽至网页端 Chat 大脑时，按需导出（自动附带 `AGENTS.md`、角色 `SKILL.md` 与 `Knowledge/`）：
> `python scripts/workflow-cli.py task stage tsk-01 --chat --role planner --files src/app/example.py`

## 日常运维与升级

```bash
python scripts/workflow-cli.py project status .
python scripts/workflow-cli.py project doctor .
python scripts/workflow-cli.py project sync . --kit-root <agent-workflow-kit-root> --diff
python scripts/workflow-cli.py project sync . --kit-root <agent-workflow-kit-root> --apply
python scripts/workflow-cli.py project reinstall . --kit-root <agent-workflow-kit-root> --backup
python scripts/workflow-cli.py project backup .
python scripts/workflow-cli.py project remove . --keep-context --backup
```

从 v4.x 升级至 v5.0 请运行 `reinstall --backup` 并查阅 [docs/MigrationV4ToV5.md](docs/MigrationV4ToV5.md)。

## 声明式 Profile

| Layer | 用途 |
| --- | --- |
| `core` | v5.0 四域工作流底座、脚本、7 技能、精简任务模板与知识库骨架 |
| `generic` | 语言无关项目 README 与基础校验 |
| `python` | 现有 Python 项目编码约束（并入 `AGENTS.md`）与 `Knowledge/BuildAndTest.md` 门禁 |
| `python-starter` | 可选 Python 四层 starter（`tsk-NN` 示例） |
| `unity2d` | 现有 Unity 项目 C# 约束（并入 `AGENTS.md`）、7 技能静态审计与受保护包配置 |
| `unity2d-starter` | Unity Hub 空项目上的最小 asmdef/组合根示例 |

详细 schema 与扩展规范见 [docs/ProjectProfiles.md](docs/ProjectProfiles.md)，完整操作手册见 [docs/Usage.md](docs/Usage.md)，架构总纲见 [docs/DesignCharter.md](docs/DesignCharter.md)。

## 验证

```bash
python -m unittest discover -s tests -v
```

## License

[MIT License](LICENSE)
