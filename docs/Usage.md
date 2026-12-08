# Agent Workflow Kit v4.0 使用指南

v4.0 的主变化是：项目创建、装配、上下文打包与交接门禁全部收口进 `scripts/workflow-cli.py`，用户不再手工复制模板或切分脚本。

## 1. 首次使用

从套件根目录运行：

```bash
python scripts/workflow-cli.py
```

无参数进入极简交互 REPL（支持 `/help` 分组帮助、`/project` 绑定目标目录、`Tab` 补全提示以及 `/wizard` 或无参 `/create` / `/attach` / `/sync` / `/reinstall` / `/backup` / `/remove` 极简问答），也可直接调用子命令。`Ctrl+C` 取消当前行，`/quit` 退出。

## 2. 装配模式与 Layer

项目由有序 layer 组合：

| Layer | 必需 | 适用 |
| --- | --- | --- |
| `core` | 是 | 工作流宪法、脚本、技能、任务模板和通用上下文 |
| `generic` | 常用 | 语言无关 README 与通用项目入口 |
| `python` | 按需 | 现有 Python 项目规则与门禁 |
| `python-starter` | 按需 | 新 Python 四层业务代码骨架 |
| `unity2d` | 按需 | 现有 Unity 项目规则、静态审计和受保护包配置 |
| `unity2d-starter` | 按需 | Unity Hub 空项目上的最小 asmdef、组合根和测试 |

`core` 自动加入。`python-starter` 依赖 `python`，`unity2d-starter` 依赖 `unity2d`。检测到多个技术栈时可以组合，例如在 Unity 仓库中维护 Python 工具：

```bash
python scripts/workflow-cli.py attach <repo> \
  --layers core,generic,python,unity2d --dry-run
```

## 3. 创建新项目

### 3.1 通用项目

```bash
python scripts/workflow-cli.py create ../my-project \
  --layers core,generic \
  --name "My Project" \
  --yes
```

只创建工作流和上下文骨架，不生成业务代码、依赖清单或特定语言配置。

### 3.2 Python starter

```bash
python scripts/workflow-cli.py create ../my-python \
  --layers core,generic,python,python-starter \
  --name "My Python Project" \
  --yes
```

完成后可由用户选择：

```bash
python scripts/workflow-cli.py create ../my-python \
  --layers core,generic,python,python-starter \
  --git-init \
  --install-python-deps \
  --yes
```

`--git-init` 只运行 `git init -b main`，不 commit。`--install-python-deps` 运行 `uv sync`，需要本机已有 `uv`。

### 3.3 Unity

v4.0 不直接生成完整 Unity 工程。先由 Unity Hub 创建空 2D 项目，再运行 `create` 装配 starter：

```bash
python scripts/workflow-cli.py create <unity-project> \
  --layers core,generic,unity2d,unity2d-starter \
  --yes
```

对于已有内容的 Unity 项目，使用 `attach` 且只选择 `unity2d`：

```bash
python scripts/workflow-cli.py attach <unity-project> \
  --layers core,generic,unity2d \
  --yes
```

第二种方式不注入 `GameBootstrap`、GameClock 或示例 gameplay 代码。Unity 工程必须存在：

```text
Assets/
ProjectSettings/ProjectVersion.txt
Packages/manifest.json
```

`unity2d` 会安装 `Assets/AgentWorkflow/Editor/` 下的独立静态审计工具，菜单入口为 `Tools > Agent Workflow > Workflow Audit`。

如希望为 Unity 二进制资产（纹理、音视频、字体、模型、DLL 等）启用 Git LFS，可在 `create`、`attach` 或向导中启用 `--git-lfs`：

```bash
python scripts/workflow-cli.py attach <unity-project> \
  --layers core,generic,unity2d --git-lfs --yes
```

启用后会在 `WorkflowProfile.toml` 记录 `git_lfs = true`、在 `.gitattributes` 维护托管块 `unity2d:git-lfs`，并在目标目录已存在 `.git` 且本机已安装 `git-lfs` 时自动执行 `git lfs install --local`；也可随时通过 `attach --no-git-lfs` 安全关闭并移除该托管块。

## 4. 装配现有项目

### 4.1 自动检测

```bash
python scripts/workflow-cli.py attach <project> --dry-run --json
```

不带 `--layers` 时，装配器始终选择 `core,generic`，并按项目标记追加 `python` 和/或 `unity2d`。自动检测不会选择 starter layer。

### 4.2 显式选择

```bash
python scripts/workflow-cli.py attach <project> \
  --layers core,generic,python --name "Existing Project" --yes
```

项目名默认使用目录名。已经装配的 v4.0 项目可以重复 `attach` 相同 layers/name 作为幂等检查（自动继承既有 `WorkflowProfile.toml` 中的参数）；如需为已装配项目追加非 starter layer（例如从 `core,generic` 补装 `python`），可使用 `--add-layers`：

```bash
python scripts/workflow-cli.py attach <project> --add-layers python --yes
```

### 4.3 安全合并

| Ownership | 首次装配 | 同步 |
| --- | --- | --- |
| `KIT_OWNED` | 不存在才写；不同内容阻断 | lock 哈希未变才更新；废弃且未修改文件安全清理 |
| `MANAGED_BLOCK` | 保留标记外内容 | 只更新标记内块；废弃且未修改块安全剥离 |
| `SEEDED` | 只补缺失文件并记录初始哈希 | 默认永不覆盖；仅提示差异，或显式 `--update-seeded` 更新未修改文件 |
| `MERGED_CONFIG` | JSON 只补缺失键 | 再次检查缺失键 |

现有 `AGENTS.md`、`README.md`、`.gitignore`、`.gitattributes` 可保留用户内容并追加托管块。已有 `AgentContext/*.md` 会作为用户文档保留，不用 seed 覆盖。

Unity `Packages/manifest.json`、依赖、配置、公共接口等属于 Protected Changes。发现缺失包时默认阻断并写 `AgentContext/WorkflowConflicts.md`；CEO 审阅后可显式追加：

```text
--accept-protected
```

## 5. Git 工作区与副作用

装配器检测到项目 Git 工作区有未提交修改时默认停止。CEO 确认目标范围后可以：

```bash
python scripts/workflow-cli.py attach <project> \
  --layers core,generic,python \
  --allow-dirty \
  --dry-run
```

`--allow-dirty` 不降低写入安全规则；它只允许流程继续检查。目标文件仍受 ownership 和冲突规则保护。

默认情况下，AI 工作流相关文件（`AGENTS.md`、`AgentContext/`、`.agents/skills/`、`scripts/workflow-cli.py`、`scripts/workflow_kit/` 及 Unity 的 `Assets/AgentWorkflow/`）会被 Git 追踪；仅 `FeedDrop/`、`NeedFiles/` 等本地投喂副本会被 `.gitignore` 忽略。如需让 AI 工作流相关文件**不被 Git 追踪**（例如团队仓库暂不入库工作流底座），可在 `create` 或 `attach` 时传入 `--no-git-track-workflow`：

```bash
python scripts/workflow-cli.py attach <project> \
  --no-git-track-workflow --yes
```

该选择会写入 `AgentContext/WorkflowProfile.toml`（`git_track_workflow = false`），并在 `.gitignore` 中维护独立托管块 `core:git-ignore-workflow`；后续 `sync` 会自动保持该忽略规则，也可随时通过 `attach --git-track-workflow` 恢复追踪并安全移除对应托管块。

默认不执行：

- `git init`
- 依赖安装或网络请求
- Unity Editor、Test Runner 或游戏启动
- commit、merge、push、tag、remote 修改

## 6. Profile 与 Lock

装配后检查：

```bash
python -c "from pathlib import Path; print(Path('AgentContext/WorkflowProfile.toml').read_text(encoding='utf-8'))"
python -c "from pathlib import Path; print(Path('AgentContext/WorkflowLock.toml').read_text(encoding='utf-8'))"
```

`WorkflowProfile.toml`：

```toml
schema_version = 1
workflow_version = "v4.0"
name = "My Project"
layers = ["core", "generic", "python"]

[parameters]
project_slug = "my-project"
```

`WorkflowLock.toml` 由工具维护，包含：

- kit 与 workflow 版本。
- ordered layer 和 `layer_versions`。
- Profile Hash。
- 每个托管文件的 owner、SHA-256、托管块 fragment hash 和来源 layer。

不要手工编辑 lock。Task Brief、Plan、Manifest 或 L0 mini 中的 Profile 身份必须与 lock 完全一致。

## 7. 状态、自检与升级

### 7.1 status

```bash
python scripts/workflow-cli.py status .
python scripts/workflow-cli.py status . --json
```

报告 clean、modified、missing、invalid 和“托管块外用户编辑”数量。该命令只读。

### 7.2 doctor

```bash
python scripts/workflow-cli.py doctor .
python scripts/workflow-cli.py doctor . --json
```

检查 profile/lock 一致性、托管文件哈希、必需上下文、task templates、`.agents/skills/` 数量和 Unity 标记。Python 项目未在工具配置中排除 `AgentContext/` 时给 WARN。

退出码：

- `0`：PASS 或只有 WARN。
- `1`：存在完整性错误或命令执行失败。
- `2`：用户输入、冲突、路径或受保护动作被阻断。

### 7.3 sync

先检查（从套件仓库运行时可省略 `--from`；追加 `--diff` 可预览文本差异）：

```bash
python scripts/workflow-cli.py sync <project> --check --diff
```

从已装配项目内执行时传入新套件路径，脚本会自动自举委托给新套件执行：

```bash
python scripts/workflow-cli.py sync . \
  --from <agent-workflow-kit-root> \
  --check
```

确认后应用：

```bash
python scripts/workflow-cli.py sync <project> \
  --from <agent-workflow-kit-root> \
  --apply
```

如上游修复了模板 Bug 且本地 `SEEDED` 文件从未被修改，可显式追加 `--update-seeded`：

```bash
python scripts/workflow-cli.py sync <project> \
  --from <agent-workflow-kit-root> \
  --apply --update-seeded
```

- `--check` 零写入。
- `KIT_OWNED` 当前 hash 与 lock 不一致时不覆盖；新 profile 移除且本地未改的 `KIT_OWNED` 文件安全清理。
- `MANAGED_BLOCK` 块内未变时可以更新，保留块外用户内容。
- 任一不可安全合并项会阻断整个 apply，并生成 `AgentContext/WorkflowConflicts.md`。
- `SEEDED` 默认不覆盖：本地未修改但上游有更新时仅提示可用 `--update-seeded`；本地已修改时永远跳过。

### 7.4 reinstall（清理重装 / 覆盖修复）

当项目托管文件存在本地改动冲突、损坏托管块，或需将早期 `AI_Context/` 布局清理重装为当前版工作流时：

```bash
python scripts/workflow-cli.py reinstall <project> --from <agent-workflow-kit-root> --dry-run
python scripts/workflow-cli.py reinstall <project> --from <agent-workflow-kit-root> --backup
```

- 默认保留已有 `WorkflowProfile.toml` / `WORKFLOW_PROFILE.toml` 中的 `name`、`layers`、变量及 Git 选项（也可显式传 `--layers` 覆盖）。
- 强制重写所有 `KIT_OWNED` 文件与 `MANAGED_BLOCK` 托管块（保留块外用户内容），并清除 `WorkflowConflicts.md` 及旧版 `AI_Context/` 中未修改模板与旧脚本（用户自定义改过的旧文档或任务会保留并提示）。
- 默认保留 `SEEDED` 上下文模板；即使显式加 `--with-seeded`，也仅重置核心 `SEEDED` 工作流文档，**绝不覆盖** `src/`、`tests/`、`Assets/Scripts/` 等 starter 业务源码。
- 交互模式下仅在检测到脏工作区或受保护变更时询问放行；确认后输出单行应用摘要，自动化调用可传 `--yes`，建议配合 `--backup` 先备份。

### 7.5 backup（备份工作流文件）

将当前项目中的 `AgentContext/`（及旧版 `AI_Context/`）、`AGENTS.md`、`.agents/skills/`、`scripts/workflow*`、`Assets/AgentWorkflow/` 与含 `AGENT_WORKFLOW_KIT:*` 托管块的宿主文件打包为 `.zip`（默认存放在项目上级目录，避免放进 `AgentContext/` 内）：

```bash
python scripts/workflow-cli.py backup <project> --dry-run
python scripts/workflow-cli.py backup <project>
python scripts/workflow-cli.py backup <project> --to ../backups/my-workflow.zip
```

### 7.6 remove（卸载工作流文件）

安全移除套件安装的 `KIT_OWNED` 文件，并剥离宿主文件（如 `README.md`、`.gitignore`、`.gitattributes`）中的 `AGENT_WORKFLOW_KIT:*` 托管块（保留用户自己的其余内容）：

```bash
python scripts/workflow-cli.py remove <project> --dry-run
python scripts/workflow-cli.py remove <project> --backup --keep-context
python scripts/workflow-cli.py remove <project> --backup --yes
```

- `--keep-context` 仅移除 `WorkflowProfile.toml` / `WorkflowLock.toml` 与工具链脚本/技能/编辑扩展，保留 `ProjectBoard.md`、`Tasks/` 及手写上下文文档。
- 绝不删除用户业务源码（`src/`、`tests/`、`Assets/Scripts/`、`Packages/manifest.json` 等）。
- 默认执行 Git 脏工作区检查并先展示删除清单等待确认（自动化可加 `--yes` 或 `--allow-dirty`）。

## 8. 自定义 Profile

```bash
python scripts/workflow-cli.py profile list
python scripts/workflow-cli.py profile init ./profiles/team-stack --id team-stack
python scripts/workflow-cli.py profile validate ./profiles/team-stack
```

从外部目录装配：

```bash
python scripts/workflow-cli.py create <project> \
  --layers core,generic,team-stack \
  --profile-root ./profiles \
  --dry-run
```

Profile 是纯声明式 TOML，不支持任意 hook。schema、action 类型、ownership 和合并示例见 [ProjectProfiles.md](ProjectProfiles.md)。

## 9. 创建任务

推荐使用 `new-task` 自动分配下一个 `tsk-NN` 编号并预填 Profile 身份：

```bash
python scripts/workflow-cli.py new-task . --title "实现某特性"
```

也可手工从 `AgentContext/Tasks/Templates/` 复制凭证到 `AgentContext/Tasks/tsk-NN/`（历史 `GD-YYYY-NNNN` 仍兼容并会给出 WARN）。

填写 `TaskBrief.md` 时，Profile 身份来自 lock（`new-task` 会自动写入）：

```text
Project Profile: core@4.1.0 + generic@4.1.0 + python@4.1.0
Profile Hash: sha256:...
```

Planner 的 `Plan-vNN.md` 必须记录相同值。若启用 **Core Code Blueprint** 模式，Planner 可在 Metadata 声明 `Core Code Blueprint: LOCKED`，并在第 5.4 节写出锁定核心代码单元。Secretary 更新 `AgentContext/ProjectBoard.md`。

## 10. 生成上下文

Agent Planner 默认直接只读仓库，Secretary 可生成固定基线：

```bash
python scripts/workflow-cli.py stage AgentContext/Tasks/tsk-01
```

Chat Planner 需要具体源文件时：

```bash
python scripts/workflow-cli.py stage AgentContext/Tasks/tsk-01 \
  --files src/app/domain/models.py
```

分轮补料：

```bash
python scripts/workflow-cli.py stage AgentContext/Tasks/tsk-01 \
  --append --reason "确认调用契约" \
  --files src/app/interfaces/cli.py
```

`stage` 子命令要求项目存在 v4.0 Profile/Lock，并在 Manifest 记录：

- Workflow Version
- Project Profile
- Profile Hash
- Base Commit / 非 Git 恢复时间
- Token、映射、SHA-256、排除项和 NeedFiles 轮次索引

`FeedDrop/` 与 `NeedFiles/` 被 Git 忽略，不应提交。

## 11. 交接门禁与 CEO 命令行签批

```bash
python scripts/workflow-cli.py validate AgentContext/Tasks/tsk-01 --for planner
python scripts/workflow-cli.py approve AgentContext/Tasks/tsk-01
python scripts/workflow-cli.py validate AgentContext/Tasks/tsk-01 --for worker
python scripts/workflow-cli.py validate AgentContext/Tasks/tsk-01 --for watchdog
python scripts/workflow-cli.py accept AgentContext/Tasks/tsk-01 --decision ACCEPT --note "通过"
python scripts/workflow-cli.py validate AgentContext/Tasks/tsk-01 --for archive
```

- `approve`（CEO 专属）：预检 `--for planner` → 展示边界摘要并确认 → 将最新 `Plan-vNN.md` 标为 `APPROVED` 并生成 `ApprovalRecord.md` → 自动校验 `--for worker`（失败则原子回滚）。
- `accept`（CEO 专属）：在 Watchdog 生成 `Acceptance.md` 后写入唯一 `用户决定`、自动标记 `CEO_MANUAL_ACCEPTANCE` 项（支持 `--ac AC-02=FAIL` 显式覆盖 CEO 项）并追加签收段 → 自动校验 `--for archive`（失败则原子回滚）。
- 非交互环境调用 `approve` / `accept` 必须显式传 `--yes`；各 AI 角色严禁代为调用。

校验器会检查 Task Brief、Manifest、Plan 中的 Profile 身份与当前项目 lock 完全一致。v3.1 任务作为历史保留，但不能作为 v4.0 活跃交接通过。

Watchdog/archive 还会自动审计批准 Base Commit 到工作区的 Git Diff。非 Git 项目给 WARN，不能声称范围已机器验证。

## 12. L0 快速通道

可用 `new-task --l0` 生成 L0 mini 骨架，格式要求如下：

```markdown
Task ID: tsk-09 / Task Level: L0 / Workflow Version: v4.0 / Base Commit: <commit>
Project Profile: core@4.1.0 + generic@4.1.0
Profile Hash: sha256:...
目标与验收: WORKER_AUTOMATABLE / WORKER / TEST_RESULT / <命令> exit 0
文件边界: MODIFY `<path>`; FORBIDDEN `<path>`; Computer-Use Authorization: NONE
```

归档：

```bash
python scripts/workflow-cli.py validate AgentContext/Tasks/tsk-09 --l0 --for archive
```

## 13. Unity 与 Computer-Use

- `UNITY_GUI_REQUIRED` 默认由 CEO 执行。
- Worker 只有 Plan 和 ApprovalRecord 同时写明以下三段式授权时才可操作原生 UI：

```text
AUTHORIZED: TARGET=<窗口/应用>; ACTIONS=<动作白名单>; SCOPE=<目录/场景范围>
```

- 截图只用于无法稳定文本断言的视觉结果，并记录 Visual Purpose / Visual Scenario / Visual Expected。
- `WORKER_AUTOMATABLE` 的主证据必须是命令、退出码、测试、Diff、Manifest、哈希或日志。
- Unity Editor 编译和 Test Runner 未实际运行时，证据只能写 `NOT RUN`。

## 14. FAQ

**装配器会修改全局技能目录吗？**

不会。技能进入项目 `.agents/skills/`。

**为什么项目已经装配后 `attach --layers` 不换 layer？**

切换或移除技术栈会改变 Profile Hash 与任务契约。如需安全追加非 starter layer，请使用 `attach --add-layers`；若需替换或移除 layer，应手工调整 `WorkflowProfile.toml` 后在受控任务中执行 `sync`。

**sync 能更新我改过的 AGENTS.md 吗？**

只改标记外内容时可以更新托管块；块内被修改会阻断。先审阅 `WorkflowConflicts.md`，解决后再 apply。

**为什么 Unity manifest 会阻断？**

包清单、ProjectSettings、渲染管线、公共接口和配置属于 Protected Changes。工具只显示缺失项，不替 CEO 批准依赖。

**v3.1 任务还能归档吗？**

历史目录可保留。若继续执行，请使用 v4.0 新任务包；迁移见 [MigrationV3.1ToV4.0.md](MigrationV3.1ToV4.0.md)。

**装配器会 commit 吗？**

不会。Git 初始化以外的 commit、merge、push、tag 和 remote 修改都需要 CEO 明确授权。
