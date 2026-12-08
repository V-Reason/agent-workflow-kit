# TASK BRIEF — 用户任务简报模板（附录 C）

> 使用：可运行 `python scripts/workflow-cli.py new-task .` 自动创建，或复制本文件到 `AgentContext/Tasks/tsk-NN/TaskBrief.md` 逐段填写；<> 为占位。

Task ID: tsk-NN
Workflow Version: v4.0
Project Profile: <从 AgentContext/WorkflowLock.toml 的 layer_versions 复制>
Profile Hash: <从 AgentContext/WorkflowLock.toml 复制 sha256:...>
Created At: <YYYY-MM-DDTHH:MM:SS+08:00>
Project / Engine / Tool Version: <项目名 / 真实工程或工具版本>

Task Level: L0-L3（初判）    Risk Level: R0-R3（初判）

1. 我想实现什么（Objective）
   <可观察行为描述的期望结果>

2. 为什么需要它（Background）
   <动机与上下文>

3. 当前行为与问题（Current Behavior / Problem）
   <现状描述；优先附命令、退出码、日志或 Diff 位置；仅视觉问题再附最小截图>

4. 期望行为（Expected Behavior）
   <期望的具体行为与边界>

5. 非目标（Non-goals）
   <明确不做的 1>；<明确不做的 2>

6. 已知约束（技术 / 性能 / 平台版本 / 必须保持不变的行为）
   <约束 1>；<约束 2>

7. 相关模块与文件（若已知，标注证据状态）
   - <路径>（VERIFIED / OBSERVED / INFERRED）

8. 已观察到的错误与机器证据
   <命令、退出码、日志或 Evidence 路径；视觉项写观察目的/场景/期望>

9. 验收方式（我如何判断完成）
   <可判定的通过条件，引用 BuildAndTest.md 登记过的命令>

10. 其他说明与不确定事项
    <补充>
