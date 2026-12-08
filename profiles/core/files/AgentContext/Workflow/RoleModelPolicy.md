# RoleModelPolicy — {{project_name}}

Workflow Version: v5.0

> 本文件为 `SEEDED` 项目治理配置，允许按团队实际订阅与算力环境自由定制，不会触发 `sync` 托管块冲突。业务施工期 Worker 严禁读取本文件。

## 角色模型路由（示例配置，按需替换）

| 角色 | 默认形态 | 推荐模型 | 思考档位 | 预算 / 成本策略 |
| --- | --- | --- | --- | --- |
| Secretary | Agent（按需唤醒） | 轻量快模型（如 DeepSeek Flash 级） | low / medium | 仅模糊澄清、按需 `stage --chat` 与知识库同步 |
| Planner (L1) | Agent 直读 / 按需 Chat | 强推理旗舰模型 | high | 默认 `CONTRACT_ONLY`，禁写全量业务实现代码 |
| Planner (L2) | Agent 直读 / 按需 Chat | 强推理旗舰模型 | xhigh | 架构/数学/并发内核；`LOCKED` 蓝图软上限 ≤ 200 行 |
| Worker | Agent + 本地工具链 | 高性价比强编码模型 | 按 Plan 指定 | 严守最小读取白名单；长任务优先错峰时段 |
| Watchdog (L2) | 独立只读会话/实例 | 中/强稳定模型 | medium / high | 免重跑 `verify` 常规测试；1–2 回合专注语义审计 |

## 错峰与成本护栏

- 常规明确 L1 任务默认走 `MACHINE_GATE`（`Planner` + `Worker` 仅 2 次 AI 会话 + 0-Token `workflow-cli.py verify`）。
- 仅 L2 / R2+ 或 CEO 显式 `--watchdog` 授权时唤醒独立 Watchdog。
- 模型名称、价格与错峰时段变更只更新本文件，不污染根目录 `AGENTS.md`。
