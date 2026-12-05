# README_AI — {{project_name}}

本目录是 Agent Workflow Kit v4.0 的持久化事实源。

```bash
python scripts/workflow-cli.py status .
python scripts/workflow-cli.py doctor .
python scripts/workflow-cli.py stage AI_Context/TASKS/GD-YYYY-NNNN
python scripts/workflow-cli.py validate AI_Context/TASKS/GD-YYYY-NNNN --for planner
```

`FEED_DROP/` 与 `NEED_FILES/` 是 Git 忽略的本地投喂副本；`WORKFLOW_PROFILE.toml` 与 `WORKFLOW_LOCK.toml` 入库保存装配事实。
