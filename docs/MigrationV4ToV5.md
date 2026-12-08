# Migration Guide: v4.x -> v5.0.0

本指南面向已装配 Agent Workflow Kit `v4.0 / v4.1` 的存量项目，说明如何以零数据丢失、最低心智负担升级到 `v5.0.0` 四域正交架构。

## 1. v5.0 核心破坏性变化

1. **顶层四域物理分层（单一运行时布局）**：
   - `AgentContext/WorkflowProfile.toml`、`WorkflowLock.toml`、`Metrics.md`、`WorkflowConflicts.md` 迁入 `AgentContext/Workflow/`，并新增 `RoleModelPolicy.md`。
   - `Architecture.md`、`ModuleMap.md`、`BuildAndTest.md`、`Dependencies.md`、`DecisionLog.md`、`KnownIssues.md` 迁入 `AgentContext/Knowledge/`（严禁记录任务进度）。
   - 淘汰 `AgentReadme.md`、`ProjectOverview.md`（静态定位并入 `Knowledge/Architecture.md`）、`CodingStandards.md`（技术栈规范并入根 `AGENTS.md` 托管块）、`ContextUpdateProposal.md` 及强制 `00-ContextManifest.md`。
2. **7 个正交技能**：`task-brief-writer` 已并入 `planner-orchestrator`，升级时自动删除旧 `.agents/skills/task-brief-writer/`。
3. **契约版本**：新任务使用 `Workflow Version: v5.0`（40 行 `TaskBrief`、`0+6` 章 `Plan`、4 章 `ExecutionReport`、双层 `Acceptance`）。历史已归档的 `GD-*` / 旧 `tsk-*` 目录**原样保留为只读冻结档案**，无需重写。

## 2. 一键升级步骤（`reinstall --backup`）

建议在当前活跃任务归档且 Git 工作区干净后执行。在套件根目录运行：

```bash
# 1. 先预演检查变更清单
python scripts/workflow-cli.py reinstall <project_path> --backup --dry-run

# 2. 执行备份与四域重建（自动识别原 layers / project_name / git 选项）
python scripts/workflow-cli.py reinstall <project_path> --backup --yes

# 3. 验证 v5.0 结构完整性
python scripts/workflow-cli.py doctor <project_path>
```

`reinstall --backup` 会自动完成：
1. 将升级前的完整 `AgentContext/` 与托管宿主文件打成 zip 备份（默认存于项目上级目录）；
2. 原样保留历史任务目录 `AgentContext/Tasks/GD-*`、`AgentContext/Tasks/tsk-*` 及 `AgentContext/ProjectBoard.md`；
3. 自动清理未改动旧模板桩、旧根锁文件、废弃模板与 `.agents/skills/task-brief-writer/`；
4. 将**用户修改过的旧扁平静态文档**安全迁入只读暂存区 **`AgentContext/Workflow/LegacyV4/`**，使 `AgentContext/` 根目录立即呈现干净的四域结构。

## 3. 一次性静态知识回填（Secretary 接管）

若升级输出提示 `AgentContext/Workflow/LegacyV4/` 中有待回填的旧文档，直接唤醒 **Secretary** 执行一次性整理（无需解压 zip）：

> **推荐提示词**：  
> “请对照 `AgentContext/Workflow/LegacyV4/` 中的旧版文档，严格按 v5.0 知识域正交边界，将有效静态事实一次性回填至 `AgentContext/Knowledge/` 6 个文档（原 `ProjectOverview.md` 的静态目标与 Non-goals 归入 `Knowledge/Architecture.md`，原 `CodingStandards.md` 中的项目特有规范补充到根 `AGENTS.md` 托管块外，原 `Metrics.md` 历史汇总移入 `Workflow/Metrics.md` 的 Periodic Summary）。严禁将任何阶段/任务进度写入 `Knowledge/`。回填完成后停下，供我通过 `git diff` 审阅。”

审阅 `git diff AgentContext/Knowledge/ AGENTS.md` 确认无误后，删除临时目录 `AgentContext/Workflow/LegacyV4/`，再由 CEO 按需提交 Git。

## 4. 新工作流命令速查

```bash
# 常规 L1（仅 Planner + Worker 2 次 AI 会话 + 0-Token verify）
python scripts/workflow-cli.py new-task . --title "任务目标"
python scripts/workflow-cli.py validate AgentContext/Tasks/tsk-01 --for planner
python scripts/workflow-cli.py approve AgentContext/Tasks/tsk-01
python scripts/workflow-cli.py verify AgentContext/Tasks/tsk-01
python scripts/workflow-cli.py accept AgentContext/Tasks/tsk-01 --decision ACCEPT --note "通过"

# 按需导出网页端 Chat 投喂包
python scripts/workflow-cli.py stage AgentContext/Tasks/tsk-01 --chat --role planner --files src/foo.py
```
