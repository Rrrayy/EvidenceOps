# LangGraph 单 Agent 对照原型

## 目标和边界

本批增加可选的 LangGraph 执行引擎，用相同的模型 Provider、Prompt、Context Planner、ToolRuntime、Evidence 转换、报告生成、引用校验和 Run 持久化路径，与 AgentLoop 做同题对照。

LangGraph 只负责模型决策、工具执行和条件转移。DiagnosisService 仍创建 Run、处理取消与 SSE、校验报告、保存 Evidence/Report 并提交终态。默认引擎仍为 `agent_loop`。本原型不配置 checkpoint，断线不会触发图恢复，历史 Run 和事件游标继续由现有持久化契约负责。

## 图执行流程

```mermaid
flowchart TD
    A[输入和 Run 由 DiagnosisService 管理] --> B[模型决策节点]
    B -->|ToolCall| C[ToolRuntime 执行节点]
    C --> D[Evidence 绑定并追加对话历史]
    D --> B
    B -->|最终回答或失败| E[AgentEvidenceCollector 转换]
    E --> F[DiagnosisService 确定性校验和终态事务]
```

模型调用、上下文审计、Token 账本、工具参数校验、Evidence 身份和失败策略继续调用项目现有实现。图内最多执行与 AgentLoop 相同的模型轮数。

## 执行引擎选择

API 服务通过 `EVIDENCEOPS_EXECUTION_ENGINE` 选择 `agent_loop` 或 `langgraph`，默认 `agent_loop`。评测命令可独立选择：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m evidenceops.evaluation --mode mock --execution-engine agent_loop
.\.venv\Scripts\python.exe -X utf8 -m evidenceops.evaluation --mode mock --execution-engine langgraph
```

使用相同的 `--cases`、`--references`、`--pricing` 和语料数据库配置分别运行，人工评测结果中会记录 `execution_engine`。真实模型对照使用 `--mode real`，应固定模型、Prompt、题集、语料快照和运行配置。真实模型输出具有随机性，需要重复运行并人工审核 Claim。

## 当前验证结果

- 定向 Agent、取消、预算、SSE、评测及图测试：180 passed。
- 固定 Mock 题集：AgentLoop 和 LangGraph 各 20/20 规则通过，逐题规则状态一致。
- Mock 执行 P95：AgentLoop 5.87 ms，LangGraph 17.94 ms。此数字是当前机器上的单次评测批次，不能视为稳定性能结论。
- 两边 Mock 语义审核均有 14 项 pending、6 项 execution-only。
- 真实模型只完成了同题集前两道短题的对照，完整 20 题批次因单题模型等待时间过长未完成，不能据此宣称全题集真实模型等价。
- PostgreSQL 集成回归受到当前 `127.0.0.1:5433` 连接超时影响，不能视为本批 PostgreSQL 全绿。

## 已知限制

- 当前图状态只活在同步 `invoke` 生命周期，不支持进程崩溃后的恢复。
- ToolRuntime 的同步执行和线程池取消语义保持原状。
- 不支持从不确定的模型请求中间自动重放，因此不会因 SSE 重连重复提交图。
- 评测结果中的执行引擎作为批次元数据记录。执行引擎不会写入既有模型配置快照或修改 Evidence 身份。

## 复核路径

- `src/evidenceops/application/langgraph_agent.py` 定义图节点和分支。
- `src/evidenceops/application/agent_loop.py` 继续提供共享模型、上下文、工具及 Evidence 业务步骤。
- `src/evidenceops/application/agent_diagnosis_factory.py` 选择引擎并连接现有 Collector/Service。
- `src/evidenceops/evaluation/__main__.py` 提供同题集执行引擎选择。
- `tests/test_langgraph_agent.py` 验证旧循环与图的 Mock 结果一致及轮数上限。

## 真实短题对照记录

`eval_langgraph_agent_loop_real.json` 与 `eval_langgraph_langgraph_real.json` 保存了同一模型、同一 Prompt 和前两道固定题的结果。两种引擎均为 2/2 规则通过、0 执行错误，人工审核各有 1 项 pending 和 1 项 execution-only。该批次的 P95 分别约为 49.2 秒和 57.8 秒，样本量过小且包含模型网络等待，只作为连通性与契约对照记录。
