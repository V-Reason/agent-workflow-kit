# Architecture — {{project_name}}

> **知识域铁律**：只记录系统“当前是什么样”的静态事实与长期边界，**严禁写入任务/阶段开发进度状态**（动态进度归 `AgentContext/ProjectBoard.md`）。  
> 可信度标记：`VERIFIED` / `OBSERVED` / `INFERRED` / `UNKNOWN` / `STALE`

## 系统定位与长期 Non-goals

| 项 | 当前值 | 证据 |
| --- | --- | --- |
| 项目名 | {{project_name}} | INFERRED |
| 目标平台 | <待填写> | UNKNOWN |
| 技术栈 | <待填写> | UNKNOWN |

- **系统目标**：<用可观察行为描述核心定位。>
- **长期 Non-goals**：<明确不解决的系统边界。>

## 分层与依赖不变量

<记录真实目录分层、依赖方向和禁止循环；禁写逐文件清单（归 `ModuleMap.md`）。>

## 唯一组合根

<记录服务装配与依赖注入的唯一入口。>

## 核心生命周期与数据流

<记录关键启动、运行、状态转换、销毁与主数据流。>
