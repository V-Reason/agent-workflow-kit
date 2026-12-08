# Project Profile v5.0 规范

Project Profile 是纯声明式的项目装配单元。Profile 只声明文件来源、目标路径、变量、检测条件、必需路径与安全合并方式，禁止执行 profile 自带代码。

## 目录结构

```text
profiles/<layer-id>/
  profile.toml
  blocks/              # AGENTS.md / Knowledge/BuildAndTest.md / .gitignore 等托管块来源
  files/               # SEEDED 或 KIT_OWNED 文件资源
```

内置 profile 位于仓库 `profiles/`；团队自定义 profile 可通过 `--profile-root <dir>` 加载（可重复，后加载同 ID 覆盖前者）。

## 内置 Layer（v5.0.0）

| Layer | 依赖 | 说明 |
| --- | --- | --- |
| `core` | - | 安装脚本、7 个正交技能、精简任务模板、根 `AGENTS.md` 托管块，以及四域骨架（`ProjectBoard.md`、`Workflow/RoleModelPolicy.md`、`Workflow/Metrics.md`、`Knowledge/*` 6 文档） |
| `generic` | `core` | 写入 `README.md` 工作流入口托管块 |
| `python` | `generic` | 向根 `AGENTS.md` 注入 Python 编码与工程约束块、向 `AgentContext/Knowledge/BuildAndTest.md` 注入 Python 门禁块、向 `.gitignore` 注入 Python 忽略块 |
| `python-starter` | `python` | `create_only = true`；复制四层 Python 业务骨架（`tsk-NN` 示例） |
| `unity2d` | `generic` | 向根 `AGENTS.md` 注入 Unity 2D 与 C# 约束块、向 `AgentContext/Knowledge/BuildAndTest.md` 注入 Unity 门禁块、安装 `WorkflowAuditWindow.cs`（7 技能检查）并受保护合并 `Packages/manifest.json` |
| `unity2d-starter` | `unity2d` | `create_only = true`；在 Unity Hub 空工程上安装最小 asmdef、组合根与 EditMode 示例测试 |

## 最小自定义 Profile 示例

```toml
schema_version = 1
id = "team-stack"
version = "1.0.0"
display_name = "Team Stack"
description = "团队内部声明式装配"
requires = ["core"]
conflicts = []
required_paths = ["AGENTS.md", "AgentContext/Knowledge/BuildAndTest.md"]
recommended_gates = ["python scripts/workflow-cli.py doctor ."]

[detection]
all_paths = ["package.json"]
any_paths = []

[[actions]]
type = "managed_block"
source = "blocks/AGENTS.md"
target = "AGENTS.md"
block_id = "team-stack"

[[actions]]
type = "managed_block"
source = "blocks/BUILD_AND_TEST.md"
target = "AgentContext/Knowledge/BuildAndTest.md"
block_id = "team-stack"
```

## Ownership 语义

| Ownership | 行为 |
| --- | --- |
| `KIT_OWNED` | 套件完全托管（脚本、7 技能、`Tasks/Templates/`）；`sync` 遇用户改动会阻断并写入 `AgentContext/Workflow/WorkflowConflicts.md` |
| `MANAGED_BLOCK` | 仅更新 `BEGIN/END AGENT_WORKFLOW_KIT:<id>` 标记内片段，标记外用户自定义内容永不覆盖 |
| `SEEDED` | 首次写入后由项目自由定制（如 `ProjectBoard.md`、`Workflow/RoleModelPolicy.md`、`Workflow/Metrics.md`、`Knowledge/*`）；`sync` 默认跳过，仅未改动文件可通过 `--update-seeded` 更新 |
| `MERGED_CONFIG` | 安全只增不删的 JSON 合并（如 Unity `Packages/manifest.json`）；默认受保护，需显式 `--accept-protected` |

## 校验与脚手架命令

```bash
python scripts/workflow-cli.py profile list
python scripts/workflow-cli.py profile init ./profiles/team-stack --id team-stack
python scripts/workflow-cli.py profile validate ./profiles/team-stack
```

项目装配配置与哈希锁均统一存放在 `AgentContext/Workflow/WorkflowProfile.toml` 与 `AgentContext/Workflow/WorkflowLock.toml`。
