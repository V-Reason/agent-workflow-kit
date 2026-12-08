# AI ENGINEERING TASK SPECIFICATION — 工程任务书模板 v4.0

> 使用：复制到任务目录改名 Plan-v01.md；Planner 填写；状态只能是 DRAFT / NEED_INVESTIGATION，
> APPROVED 由用户审阅后亲自修改并写 ApprovalRecord.md。撰写纪律见 skills/task-brief-writer。

## 0. Metadata
Task ID: tsk-NN / Plan Version: v01 / Status: DRAFT
Workflow Version: v4.0
Project Profile: <layer_versions>
Profile Hash: <sha256:...>
Task Level: L1 / Risk Level: R1
Project: <项目名> / Engine or Tool Version: <真实版本> / Platform: <目标平台>
Branch / Base Commit: <分支 / commit；无 Git 写可恢复副本时间>
Planner: <模型> + chat 模式 + high 档位建议（L2 改 xhigh）
Worker: <模型> + agent 模式
Watchdog: <独立会话/实例 + 模型 + 档位>
Context Manifest: 00-ContextManifest.md + Base Commit <哈希或恢复时间>
Computer-Use Authorization: NONE
<!-- 如需授权：AUTHORIZED: TARGET=<窗口/应用>; ACTIONS=<动作白名单>; SCOPE=<目录/场景范围> -->
Core Code Blueprint: NONE
<!-- 若采用 Core Code Blueprint 模式改为 LOCKED，并在第 5 节末尾添加 ### 5.4 Core Code Blueprint -->
Execution Attempt Cap: A01-A03
Created At: <YYYY-MM-DD HH:MM 时区> / Approved By: <留空> / Approved At: <留空>

## 1. Objective
<可观察行为描述的目标与完成定义；禁止模糊词>

## 2. Non-goals
- <明确不做的事>

## 3. Current State
- VERIFIED：<已确认事实 + 证据位置>
- OBSERVED：<来自描述或现象>
- INFERRED：<推导 + 验证方式>
- UNKNOWN：<信息不足项 + 索取计划>

## 4. Constraints
- 硬约束：<引擎与包版本、规范、性能内存、线程异步、序列化兼容>
- 软偏好：<可协商项>

## 5. Proposed Design
<架构、职责、数据流、接口；备选方案与取舍理由；公共接口变更必须在此披露>

<!-- 可选：当 Metadata 声明 Core Code Blueprint: LOCKED 时，在此添加：
### 5.4 Core Code Blueprint
| Unit | Target Path | Locked Elements |
| --- | --- | --- |
| BP-01 | <写入边界内路径> | <核心契约 / 端口 / 算法内核要点> |

#### BP-01 <写入边界内路径>
```python
# 锁定核心基准代码
```
-->

## 6. File Scope
### Write Boundaries
- MODIFY `<目录/模式或精确路径>`
- CREATE `<目录/模式或精确路径，例如 tests/**>`
### Forbidden
- `<相邻高危路径，例如 pyproject.toml>`
### Read Policy
- REPO_READ_ONLY_EXCEPT_SENSITIVE
### Protected Changes
- 新增依赖、改配置、改公共接口、改序列化格式、删除/重命名必须停止并升版重审

> Worker 可非敏感全仓只读检索，并在 Preflight 自动生成 Discovered Inputs 与 Planned Writes。
> Planned Writes 是可审计清单，不是逐文件审批闸门；实际 Diff 必须落在上述边界内。

## 7. Execution Steps
| # | 前置条件 | 路径/位置 | 操作 | 预期结果 | 检查方式 |
| --- | --- | --- | --- | --- | --- |
| 1 | <前置> | <路径> | <操作> | <可检查结果> | <命令/观察点> |

## 8. Engineering Rules
- 生命周期 / 内存性能 / 异步线程 / 错误与资源处理规则；明确禁止的实现方式

## 9. Acceptance Criteria
| AC | Class | Executor | Criterion | Primary Evidence |
| --- | --- | --- | --- | --- |
| AC-01 | WORKER_AUTOMATABLE | WORKER | <可判定结果> | <TEST_RESULT+LOG / DIFF / HASH 等> |
| AC-02 | CEO_MANUAL_ACCEPTANCE | CEO | <必须由 CEO 判断的结果> | <OBSERVATION / SCREENSHOT / VIDEO> |

## 10. Test Plan
| AC | Command / Action | CWD | Expected |
| --- | --- | --- | --- |
| AC-01 | `<项目 BuildAndTest.md 登记的真实命令>` | . | exit 0，全部通过 |
| AC-02 | <CEO 手工检查动作> | <场景> | <期望结果> |

## 11. Risks
| 风险 | 影响 | 概率 | 缓解 |
| --- | --- | --- | --- |
| <风险> | <影响> | <高/中/低> | <缓解措施> |

## 12. Rollback
- 基线：<Base Commit / 副本时间>
- 撤销步骤：<每文件一句话命令>
- 不依赖覆盖用户未提交修改

## 13. Open Questions
- 阻塞：<必须在批准前解决>
- 非阻塞假设：<标注验证步骤>

## 14. Approval
- Decision: PENDING
- 批准后填写：Plan Version: v01 / Approved Write Boundaries / Explicitly Forbidden / Computer-Use Authorization / Conditions / Approved By / Approved At
