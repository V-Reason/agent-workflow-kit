# AgentReadme — {{project_name}}

本目录是 Agent Workflow Kit v4.0 的持久化事实源。

```bash
python scripts/workflow-cli.py status .
python scripts/workflow-cli.py doctor .
python scripts/workflow-cli.py stage AgentContext/Tasks/GD-YYYY-NNNN
python scripts/workflow-cli.py validate AgentContext/Tasks/GD-YYYY-NNNN --for planner
```

`FeedDrop/` 与 `NeedFiles/` 是 Git 忽略的本地投喂副本；`WorkflowProfile.toml` 与 `WorkflowLock.toml` 入库保存装配事实。
