# Agent Workflow Kit v4.1

面向小型研发团队的本地 AI 协作工作流：CEO 掌管需求、批准与最终验收；Secretary、Planner、Worker、Watchdog 四个角色权责正交。v4.x 的重点是**一键创建/装配**、**声明式 Project Profile** 与 **CLI 签批门禁**。

## 一键开始

在套件目录运行：

```bash
python scripts/workflow-cli.py
```

无参数进入极简交互 REPL（支持 `/help`、`/project`、补全提示及 `/wizard` 引导），也可直接使用子命令。所有装配文件都进入目标项目，不修改用户全局技能目录。

非交互示例：

```bash
# 新通用项目，不生成业务代码
python scripts/workflow-cli.py create ../my-project \
  --layers core,generic --name "My Project" --yes

# 新 Python starter
python scripts/workflow-cli.py create ../my-python \
  --layers core,generic,python,python-starter --yes

# 现有 Python 项目
python scripts/workflow-cli.py attach ../existing-python \
  --layers core,generic,python --yes

# 现有 Unity 项目；不注入示例 gameplay 代码
python scripts/workflow-cli.py attach ../my-game \
  --layers core,generic,unity2d --yes
```

新建 Unity 工程仍由 Unity Hub 完成。随后对空工程运行 `create --layers core,generic,unity2d,unity2d-starter`，或使用向导的 Unity 选项；v4.0 不伪造 `ProjectSettings`。

## 装配后

目标项目会得到：

- `AGENTS.md` 内可安全更新的 v4.0 托管规则块。
- `AgentContext/WorkflowProfile.toml`：项目名、ordered layers 和参数。
- `AgentContext/WorkflowLock.toml`：版本、Profile 哈希、文件所有权和 SHA-256。
- `AgentContext/` 通用上下文、项目看板和 v4.0 任务凭证。
- `scripts/workflow-cli.py`（含 `scripts/workflow_kit/` 内部模块）。
- `.agents/skills/` 下的 8 个角色技能。

日常命令：

```bash
python scripts/workflow-cli.py status .
python scripts/workflow-cli.py doctor .
python scripts/workflow-cli.py sync . --from <agent-workflow-kit-root> --check
python scripts/workflow-cli.py sync . --from <agent-workflow-kit-root> --apply
python scripts/workflow-cli.py backup .
python scripts/workflow-cli.py reinstall . --from <agent-workflow-kit-root> --backup
python scripts/workflow-cli.py remove . --backup
```

`status` 和 `doctor` 只读。`sync --check` 零写入；`sync --apply` 只更新未被用户改动的托管内容。用户已修改的托管文件会阻断同步并生成 `AgentContext/WorkflowConflicts.md`；需要强制重建工具链或从旧版清理重装时可使用 `reinstall`（默认不覆盖业务代码，可用 `--backup` 先备份）；如需卸载可使用 `remove`（支持 `--keep-context` 保留台账与任务文档）。上述操作均可在无参数 REPL 中通过 `/wizard`、`/sync`、`/reinstall`、`/backup`、`/remove` 交互执行。

## 声明式 Profile

内置 layer：

| Layer | 用途 |
| --- | --- |
| `core` | 工作流规则、脚本、技能、任务模板、通用上下文 |
| `generic` | 语言无关通用项目骨架 |
| `python` | 现有 Python 项目适配 |
| `python-starter` | 可选 Python 四层 starter |
| `unity2d` | 现有 Unity 项目适配和静态审计 |
| `unity2d-starter` | Unity Hub 空项目上的最小 asmdef/组合根示例 |

Profile 使用 TOML 声明，不允许执行 profile 自带代码。团队可以新增 layer，或通过 `--profile-root` 从外部目录加载：

```bash
python scripts/workflow-cli.py profile list
python scripts/workflow-cli.py profile init ./profiles/team-stack --id team-stack
python scripts/workflow-cli.py profile validate ./profiles/team-stack
```

详细 schema、合并策略和示例见 [docs/ProjectProfiles.md](docs/ProjectProfiles.md)。

## 安全边界

- 默认只写项目文件并做离线自检；Git 初始化和 `uv sync` 需要显式选择。
- 现有业务文件和受保护配置不静默覆盖；Unity `Packages/manifest.json` 的缺失依赖需要 `--accept-protected`。
- 拒绝路径穿越、符号链接逃逸、敏感文件、损坏托管标记和不可判定冲突。
- Git commit、merge、push、tag、reset 仍须 CEO 明确授权；套件不默认联网、不 push。
- Unity Editor、游戏、Inspector、Test Runner 与最终视觉观察默认由 CEO 执行。

## 任务工作流

```bash
python scripts/workflow-cli.py new-task . --title "实现核心模块"
python scripts/workflow-cli.py stage AgentContext/Tasks/tsk-01 --files src/app/example.py
python scripts/workflow-cli.py validate AgentContext/Tasks/tsk-01 --for planner
python scripts/workflow-cli.py approve AgentContext/Tasks/tsk-01
python scripts/workflow-cli.py validate AgentContext/Tasks/tsk-01 --for worker
python scripts/workflow-cli.py validate AgentContext/Tasks/tsk-01 --for watchdog
python scripts/workflow-cli.py accept AgentContext/Tasks/tsk-01 --decision ACCEPT --note "验收通过"
python scripts/workflow-cli.py validate AgentContext/Tasks/tsk-01 --for archive
```

任务凭证遵循 `Workflow Version: v4.0`，并记录 Project Profile layer 版本与 Profile Hash；Watchdog/archive 会把任务哈希与项目锁文件比对。旧 `GD-YYYY-NNNN` 目录保持兼容（校验时提示 WARN）；v3.1 迁移见 [docs/MigrationV3.1ToV4.0.md](docs/MigrationV3.1ToV4.0.md)，v4.0 到 v4.1 迁移见 [docs/MigrationV4.0ToV4.1.md](docs/MigrationV4.0ToV4.1.md)。

## 目录

| 路径 | 作用 |
| --- | --- |
| `AGENTS.md` | v4.0 工作流宪法、角色、状态机、路由和红线 |
| `docs/DesignCharter.md` | 设计与需求总纲 |
| `docs/Usage.md` | 创建、装配、任务、验收和同步手册 |
| `docs/ProjectProfiles.md` | 声明式 Profile 规范 |
| `scripts/workflow-cli.py` | 统一 CLI（创建、装配、自检、同步、stage、validate 与 REPL） |
| `scripts/workflow_kit/` | 装配运行时、FeedDrop 与交接校验模块 |
| `profiles/` | 内置可组合 layer 及托管块/seed 资源 |
| `skills/` | 8 个正交角色技能 |
| `templates/` | Python 与 Unity starter 的业务骨架资源 |

## 验证

```bash
python -m unittest discover -s tests -v
```

结构校验不能替代编译、测试、Unity 审计和 CEO 验收。

## License

[MIT License](LICENSE)
