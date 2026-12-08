## Unity 2D 工程与 C# 约束

- Agent 不直接写 `.prefab / .unity / .asset / .unitypackage / .xlsx`；此类操作交 CEO 手工清单。`.meta` 须与资产同进同出，GUID 不明即停。
- Runtime 与 Editor 代码物理隔离；物理位移在 `FixedUpdate`，高频路径以 Profiler 数据为准。
- `ProjectSettings/`、`Packages/manifest.json`、渲染管线与 asmdef references 属 Protected Changes，须重新审批。
- Unity Editor、Inspector 与 Test Runner 默认由 CEO 执行；静态审计入口：`Tools > Agent Workflow > Workflow Audit`。
