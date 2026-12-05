# AGENTS.md — <项目名> 项目级 Agent 规范（Python）

> 本文件只写本项目特有约束；通用规则以 `AGENTS.md` 的 v4.0 托管块、`AI_Context/WORKFLOW_LOCK.toml` 与 `.agents/skills/` 为准。

## 0. 授权门

- 动手写入必须有 CEO 批准的 PLAN 版本与 `APPROVAL_RECORD.md`。
- 写入必须落在批准 Write Boundaries；Forbidden、边界外、未批准删除/重命名立即停止。
- Worker 可非敏感全仓只读检索，并在 Preflight 自动列出 Discovered Inputs 与 Planned Writes；清单不是逐文件审批闸门。
- 未批准时只允许读仓、Preflight 和只读取材。
- L0 可由 CEO 用紧凑 mini 简报直派 Worker，仍须 Profile 身份、Diff 与验收记录。

## 1. 唯一正式入口

- 任务目录：`AI_Context/TASKS/GD-YYYY-NNNN/`
- 看板：`AI_Context/PROJECT_BOARD.md`
- 上下文：`00_CONTEXT_MANIFEST.md` + `FEED_DROP/`
- 项目装配与自检：`scripts/workflow-cli.py`
- 施工员：`worker-engine`
- 独立监察：`watchdog-inspector`

```bash
python scripts/workflow-cli.py stage AI_Context/TASKS/GD-2026-0001 --files src/app/example.py
python scripts/workflow-cli.py stage AI_Context/TASKS/GD-2026-0001 \
  --append --reason "<未解决未知项>" --files src/app/extra.py
python scripts/workflow-cli.py validate AI_Context/TASKS/GD-2026-0001 --for planner
python scripts/workflow-cli.py validate AI_Context/TASKS/GD-2026-0001 --for worker
python scripts/workflow-cli.py validate AI_Context/TASKS/GD-2026-0001 --for watchdog
python scripts/workflow-cli.py validate AI_Context/TASKS/GD-2026-0001 --for archive
```

## 2. 门禁命令

```bash
uv sync
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pytest
```

全部在项目根执行，退出码非 0 即失败。`AI_Context/` 被 Ruff、mypy、pytest 显式排除，暂存副本不参与质量门禁。

## 3. 分层红线

1. `src/app/domain/`：零 I/O、零框架、零外部依赖。
2. `src/app/application/`：只依赖 domain 与 Protocol 端口。
3. `src/app/infra/`：实现 application 端口，不被 application import。
4. `src/app/interfaces/`：组合根与输入输出转换。
5. 依赖方向：interfaces → application → domain；禁止循环。

## 4. 写入边界

| 操作 | 默认 | 必须 |
| --- | --- | --- |
| 读取源码 / 测试 / AI_Context | 允许 | 排除敏感文件；Preflight 记录 Discovered Inputs |
| 修改业务文件 | 禁止 | 命中批准 Write Boundaries 且不在 Forbidden |
| 新增依赖 / 改 pyproject | 禁止 | 专项批准与重审 |
| 删除 / 重命名 | 禁止 | 逐路径批准与回滚 |
| `.env` / 密钥 / 凭据 | 永不读取或提交 | 使用 `.env.example` 占位 |
| Git commit / merge / push | 禁止 | CEO 明确授权；禁止默认 push |
| Unity/GUI/Computer-Use | 不适用 | Python 任务默认禁用；确有原生 UI 时按 v4.0 专项授权 |

## 5. 技能装载

| 阶段 | 加载 |
| --- | --- |
| 运营、登记、备菜、回写 | `secretary-router`（Agent） |
| 规划与任务书 | `planner-orchestrator` + `task-brief-writer`；按需只读叠加 `software-architect` |
| 施工 | `worker-engine` 单装；不加载顾问 |
| L1/L2 验证 | `watchdog-inspector` 独立会话/实例 |

## 6. 归档

- 证据：`AI_Context/EVIDENCE/GD-YYYY-NNNN/`；优先命令、退出码、测试、Diff、Manifest、哈希和日志
- CEO 验收：`ACCEPTANCE.md`
- 验收后 24 小时内由 Secretary 依据 diff 起草 `CONTEXT_UPDATE_PROPOSAL.md`，CEO 审阅后合入。
