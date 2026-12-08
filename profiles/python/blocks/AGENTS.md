## Python 工程与编码约束

- 构建与测试真值命令见 `AgentContext/Knowledge/BuildAndTest.md`；Ruff/mypy/pytest 必须排除 `AgentContext/`。
- 遵循项目 Ruff/mypy 规范；严禁删除或弱化既有断言、吞异常或顺手重构范围外代码。
- I/O、领域模型与组合根保持单向边界；新增依赖、修改 `pyproject.toml`、公共接口或序列化格式属 Protected Changes，须重新审批。
