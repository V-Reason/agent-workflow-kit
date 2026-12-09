# BuildAndTest — {{project_name}}

> **职责边界**：构建、静态检查（lint/type）、测试与本地运行的可执行命令真值表，供 Worker 与 `workflow-cli.py verify` 直接调用。严禁登记未经验证的命令。

## 机器门禁命令

```bash
python scripts/workflow-cli.py project doctor .
```

## 环境与工具链基线（VERIFIED，可选）

> 登记已核实的 OS / GPU / 运行时 / 核心 CLI 版本后，Planner 与 Worker 必须直接采信，严禁在每次任务中重复运行 `nvidia-smi` / `--version` 探测。

| 项 | 已核实基线 | 备注 |
| --- | --- | --- |

## 证据原则

命令、退出码、测试日志、Diff 与可读取运行输出为默认主证据；视觉截图仅用于无法稳定文本断言的场景。
